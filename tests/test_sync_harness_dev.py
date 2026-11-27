import io
import unittest
from unittest.mock import Mock, patch
from urllib.request import HTTPRedirectHandler

from scripts import sync_harness_dev as sync

OLD = sync.Pin("0.87.0-dev.9", "a" * 64)
NEW = sync.Pin("0.87.0-dev.10", "b" * 64)
NEXT = sync.Pin("0.87.0-dev.11", "c" * 64)


def manifest(pin=NEW):
    return {"version": pin.version}


def release(pin=NEW, **asset_overrides):
    asset = {
        "name": pin.filename,
        "state": "uploaded",
        "digest": f"sha256:{pin.sha256}",
        "browser_download_url": pin.url,
    }
    asset.update(asset_overrides)
    return {
        "tag_name": "dev",
        "draft": False,
        "prerelease": True,
        "name": f"The Harness Dev {NEXT.version}",
        "assets": [{"name": "latest.json"}, {"name": "The.Harness.Dev_aarch64.app.tar.gz"}, asset],
    }


def cask(pin=OLD):
    return (
        'cask "the-harness@dev" do\n'
        f'  version "{pin.version}"\n'
        f'  sha256 "{pin.sha256}"\n\n'
        f'{sync.URL_LINE}\n'
        '  app "The Harness Dev.app"\n'
        'end\n'
    )


class ReleaseFixtureTest(unittest.TestCase):
    def test_uses_manifest_not_title_or_update_archive(self):
        self.assertEqual(sync.release_pin(manifest(), release()), NEW)

    def test_bad_version_cannot_choose_a_download_path(self):
        for version in ("../evil", "0.87.0", "0.87.0-dev.01", None):
            with self.subTest(version=version), self.assertRaisesRegex(sync.SyncError, "Invalid dev version"):
                sync.release_pin({"version": version}, release())

    def test_missing_or_duplicate_asset(self):
        data = release()
        data["assets"].append(data["assets"][-1])
        with self.assertRaisesRegex(sync.SyncError, "found 2"):
            sync.release_pin(manifest(), data)
        with self.assertRaisesRegex(sync.SyncError, "found 0"):
            sync.release_pin(manifest(NEXT), release())

    def test_rejects_unready_digest_and_unexpected_url(self):
        for overrides, message in (
            ({"state": "starter"}, "no uploaded SHA-256"),
            ({"digest": None}, "no uploaded SHA-256"),
            ({"digest": "sha256:123"}, "Invalid SHA-256"),
            ({"browser_download_url": "https://other.invalid/dev.dmg"}, "Unexpected download URL"),
        ):
            with self.subTest(overrides=overrides), self.assertRaisesRegex(sync.SyncError, message):
                sync.release_pin(manifest(), release(**overrides))

    def test_wrong_release_channel(self):
        with self.assertRaisesRegex(sync.SyncError, "not the public dev prerelease"):
            sync.release_pin(manifest(), release() | {"draft": True})


class SyncTest(unittest.TestCase):
    def test_token_is_only_sent_to_fixed_release_api_and_not_on_redirects(self):
        with patch.dict(sync.os.environ, {"GH_TOKEN": "fixture-token"}), patch.object(sync, "urlopen") as urlopen:
            for url in (f"{sync.DOWNLOAD}/latest.json", NEW.url):
                sync.open_url(url)
                self.assertIsNone(urlopen.call_args.args[0].get_header("Authorization"))
            sync.open_url(sync.RELEASE)
            request = urlopen.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer fixture-token")
        redirect = HTTPRedirectHandler().redirect_request(request, None, 302, "Found", {}, NEW.url)
        self.assertIsNone(redirect.get_header("Authorization"))

    def test_verified_upgrade_and_second_read(self):
        read_pin = Mock(side_effect=[NEW, NEW])
        hash_download = Mock(return_value=NEW.sha256)
        self.assertEqual(sync.verify(OLD, read_pin, hash_download), NEW)
        self.assertEqual(read_pin.call_count, 2)
        hash_download.assert_called_once_with(NEW.url)

    def test_no_download_for_current_downgrade_or_same_version_replacement(self):
        download = Mock()
        self.assertIsNone(sync.verify(NEW, lambda: NEW, download))
        with self.assertRaisesRegex(sync.SyncError, "Refusing downgrade"):
            sync.verify(NEW, lambda: OLD, download)
        with self.assertRaisesRegex(sync.SyncError, "Same-version checksum changed"):
            sync.verify(NEW, lambda: sync.Pin(NEW.version, OLD.sha256), download)
        download.assert_not_called()

    def test_wrong_download_or_concurrent_release_never_produces_candidate(self):
        with self.assertRaisesRegex(sync.SyncError, "did not match"):
            sync.verify(OLD, lambda: NEW, lambda _: OLD.sha256)
        with self.assertRaisesRegex(sync.SyncError, "changed while verifying"):
            sync.verify(OLD, Mock(side_effect=[NEW, NEXT]), lambda _: NEW.sha256)

    def test_apply_changes_only_the_pin_and_is_idempotent(self):
        before = cask()
        after = sync.apply(before, NEW, lambda: NEW)
        self.assertEqual(after, cask(NEW))
        self.assertEqual(sync.apply(after, NEW, lambda: NEW), after)

    def test_apply_refuses_stale_candidate_and_ambiguous_cask(self):
        with self.assertRaisesRegex(sync.SyncError, "no longer current"):
            sync.apply(cask(), NEW, lambda: NEXT)
        with self.assertRaisesRegex(sync.SyncError, "Cask layout changed"):
            sync.apply(cask() + f'  version "{OLD.version}"\n', NEW, lambda: NEW)

    def test_download_hashes_bytes_and_retry_is_bounded(self):
        with patch.object(sync, "open_url", return_value=io.BytesIO(b"abc")) as open_url:
            self.assertEqual(sync.download_hash(NEW.url), "ba7816bf8f01cfea414140de5dae2223"
                             "b00361a396177a9cb410ff61f20015ad")
        open_url.assert_called_once_with(NEW.url)
        delay = Mock()
        operation = Mock(side_effect=[sync.SyncError("not ready"), NEW])
        self.assertEqual(sync.retry(operation, attempts=2, delay=delay), NEW)
        delay.assert_called_once_with(5)
        operation = Mock(side_effect=sync.SyncError("still not ready"))
        with self.assertRaisesRegex(sync.SyncError, "still not ready"):
            sync.retry(operation, attempts=2, delay=Mock())
        self.assertEqual(operation.call_count, 2)


if __name__ == "__main__":
    unittest.main()

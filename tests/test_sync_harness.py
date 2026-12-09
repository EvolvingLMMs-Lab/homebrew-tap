from datetime import datetime, timezone
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.request import HTTPRedirectHandler

from scripts import sync_harness as sync

STABLE_OLD = sync.Pin("0.88.0", "a" * 64)
STABLE_NEW = sync.Pin("0.89.0", "b" * 64)
STABLE_NEXT = sync.Pin("0.90.0", "c" * 64)

DEV_OLD = sync.Pin("0.87.0-dev.9", "a" * 64)
DEV_NEW = sync.Pin("0.87.0-dev.10", "b" * 64)
DEV_NEXT = sync.Pin("0.87.0-dev.11", "c" * 64)

NOW_ISO = "2026-12-09T12:00:00Z"
NOW_TS = datetime(2026, 12, 9, 12, 0, 0, tzinfo=timezone.utc).timestamp()


def manifest(pin):
    return {"version": pin.version}


def release(channel, pin, published_at="2026-12-09T11:50:00Z", include_assets=True, **asset_overrides):
    assets = [{"name": "the_harness-0.89.0-py3-none-any.whl"}]
    if include_assets:
        asset = {
            "name": channel.filename(pin.version),
            "state": "uploaded",
            "digest": f"sha256:{pin.sha256}",
            "browser_download_url": channel.dmg_url(pin.version),
        }
        asset.update(asset_overrides)
        assets.extend([
            {"name": "latest.json"},
            {"name": f"{channel.product_prefix}_aarch64.app.tar.gz"},
            asset,
        ])
    return {
        "tag_name": channel.tag_for(pin.version),
        "draft": False,
        "prerelease": channel.prerelease,
        "published_at": published_at,
        "name": f"The Harness {pin.version}",
        "assets": assets,
    }


def cask(channel, pin):
    app_name = "The Harness.app" if channel.name == "stable" else "The Harness Dev.app"
    return (
        f'cask "{channel.cask_token}" do\n'
        f'  version "{pin.version}"\n'
        f'  sha256 "{pin.sha256}"\n\n'
        f"{channel.url_line}\n"
        f'  app "{app_name}"\n'
        "end\n"
    )


class ReleaseFixtureTest(unittest.TestCase):
    def test_uses_manifest_not_title_or_update_archive(self):
        for channel, pin, next_pin in (
            (sync.STABLE, STABLE_NEW, STABLE_NEXT),
            (sync.DEV, DEV_NEW, DEV_NEXT),
        ):
            with self.subTest(channel=channel.name):
                data = release(channel, pin) | {"name": f"The Harness {next_pin.version}"}
                self.assertEqual(sync.release_pin(channel, manifest(pin), data), pin)

    def test_bad_version_cannot_choose_a_download_path(self):
        for version in ("../evil", "0.87.0-dev.1", "0.01.0", "v0.89.0", None):
            with self.subTest(channel="stable", version=version):
                with self.assertRaisesRegex(sync.SyncError, "Invalid stable version"):
                    sync.release_pin(sync.STABLE, {"version": version}, release(sync.STABLE, STABLE_NEW))
        for version in ("../evil", "0.87.0", "0.87.0-dev.01", None):
            with self.subTest(channel="dev", version=version):
                with self.assertRaisesRegex(sync.SyncError, "Invalid dev version"):
                    sync.release_pin(sync.DEV, {"version": version}, release(sync.DEV, DEV_NEW))

    def test_stable_rejects_tag_and_manifest_version_mismatch(self):
        with self.assertRaisesRegex(sync.SyncError, "not a public stable release matching manifest version"):
            sync.release_pin(
                sync.STABLE,
                manifest(STABLE_NEW),
                release(sync.STABLE, STABLE_NEXT),
            )

    def test_missing_or_duplicate_asset(self):
        for channel, pin, next_pin in (
            (sync.STABLE, STABLE_NEW, STABLE_NEXT),
            (sync.DEV, DEV_NEW, DEV_NEXT),
        ):
            with self.subTest(channel=channel.name):
                data = release(channel, pin)
                data["assets"].append(data["assets"][-1])
                with self.assertRaisesRegex(sync.SyncError, "found 2"):
                    sync.release_pin(channel, manifest(pin), data)
                missing = release(channel, next_pin, include_assets=False)
                missing["assets"].append({"name": "latest.json"})
                with self.assertRaisesRegex(sync.SyncError, "found 0"):
                    sync.release_pin(channel, manifest(next_pin), missing)

    def test_rejects_unready_digest_and_unexpected_url(self):
        for channel, pin in ((sync.STABLE, STABLE_NEW), (sync.DEV, DEV_NEW)):
            for overrides, message in (
                ({"state": "starter"}, "no uploaded SHA-256"),
                ({"digest": None}, "no uploaded SHA-256"),
                ({"digest": "sha256:123"}, "Invalid SHA-256"),
                ({"browser_download_url": "https://other.invalid/app.dmg"}, "Unexpected download URL"),
            ):
                with self.subTest(channel=channel.name, overrides=overrides):
                    with self.assertRaisesRegex(sync.SyncError, message):
                        sync.release_pin(channel, manifest(pin), release(channel, pin, **overrides))

    def test_wrong_release_channel(self):
        with self.assertRaisesRegex(sync.SyncError, "not a public stable release"):
            sync.release_pin(sync.STABLE, manifest(STABLE_NEW), release(sync.STABLE, STABLE_NEW) | {"draft": True})
        with self.assertRaisesRegex(sync.SyncError, "not a public stable release"):
            sync.release_pin(sync.STABLE, manifest(STABLE_NEW), release(sync.STABLE, STABLE_NEW) | {"prerelease": True})
        with self.assertRaisesRegex(sync.SyncError, "not the public dev prerelease"):
            sync.release_pin(sync.DEV, manifest(DEV_NEW), release(sync.DEV, DEV_NEW) | {"draft": True})
        with self.assertRaisesRegex(sync.SyncError, "not the public dev prerelease"):
            sync.release_pin(sync.DEV, manifest(DEV_NEW), release(sync.DEV, DEV_NEW) | {"prerelease": False})


class StableInstallerLagTest(unittest.TestCase):
    def test_defers_cleanly_while_recent_stable_release_awaits_desktop_assets(self):
        pending = release(sync.STABLE, STABLE_NEXT, published_at="2026-12-09T11:50:00Z", include_assets=False)
        fetch = Mock(return_value=pending)
        download = Mock()
        result = sync.verify(
            sync.STABLE,
            STABLE_NEW,
            read_pin=lambda: sync.upstream_pin(sync.STABLE, fetch_json=fetch, now=lambda: NOW_TS),
            hash_download=download,
        )
        self.assertIsNone(result)
        fetch.assert_called_once_with(sync.STABLE.release_api)
        download.assert_not_called()

    def test_fails_when_desktop_assets_remain_missing_past_lag_window(self):
        stale = release(sync.STABLE, STABLE_NEXT, published_at="2026-12-09T05:00:00Z", include_assets=False)
        with self.assertRaisesRegex(sync.SyncError, "Expected latest.json and The.Harness_0.90.0_aarch64.dmg"):
            sync.upstream_pin(sync.STABLE, fetch_json=lambda _: stale, now=lambda: NOW_TS)

    def test_fails_immediately_when_latest_json_exists_without_dmg(self):
        partial = release(sync.STABLE, STABLE_NEXT, published_at="2026-12-09T11:55:00Z", include_assets=False)
        partial["assets"].append({"name": "latest.json"})
        responses = {
            sync.STABLE.release_api: partial,
            sync.STABLE.manifest_url(STABLE_NEXT.version): manifest(STABLE_NEXT),
        }
        with self.assertRaisesRegex(sync.SyncError, "found 0"):
            sync.upstream_pin(sync.STABLE, fetch_json=responses.__getitem__, now=lambda: NOW_TS)

    def test_stable_upstream_pin_reads_versioned_manifest_and_validates(self):
        rel = release(sync.STABLE, STABLE_NEW)
        responses = {
            sync.STABLE.release_api: rel,
            sync.STABLE.manifest_url(STABLE_NEW.version): manifest(STABLE_NEW),
        }
        self.assertEqual(
            sync.upstream_pin(sync.STABLE, fetch_json=responses.__getitem__, now=lambda: NOW_TS),
            STABLE_NEW,
        )


class SyncTest(unittest.TestCase):
    def test_token_is_only_sent_to_fixed_release_apis_and_not_on_redirects(self):
        with patch.dict(sync.os.environ, {"GH_TOKEN": "fixture-token"}), patch.object(sync, "urlopen") as urlopen:
            for url in (
                sync.STABLE.manifest_url(STABLE_NEW.version),
                sync.STABLE.dmg_url(STABLE_NEW.version),
                sync.DEV.manifest_url(""),
                sync.DEV.dmg_url(DEV_NEW.version),
            ):
                sync.open_url(url)
                self.assertIsNone(urlopen.call_args.args[0].get_header("Authorization"))
            for api_url in (sync.STABLE.release_api, sync.DEV.release_api):
                sync.open_url(api_url)
                request = urlopen.call_args.args[0]
                self.assertEqual(request.get_header("Authorization"), "Bearer fixture-token")
                redirect = HTTPRedirectHandler().redirect_request(
                    request, None, 302, "Found", {}, sync.STABLE.dmg_url(STABLE_NEW.version)
                )
                self.assertIsNone(redirect.get_header("Authorization"))

    def test_verified_upgrade_and_second_read(self):
        for channel, old, new in (
            (sync.STABLE, STABLE_OLD, STABLE_NEW),
            (sync.DEV, DEV_OLD, DEV_NEW),
        ):
            with self.subTest(channel=channel.name):
                read_pin = Mock(side_effect=[new, new])
                hash_download = Mock(return_value=new.sha256)
                self.assertEqual(sync.verify(channel, old, read_pin, hash_download), new)
                self.assertEqual(read_pin.call_count, 2)
                hash_download.assert_called_once_with(channel.dmg_url(new.version))

    def test_no_download_for_current_downgrade_or_same_version_replacement(self):
        for channel, old, new in (
            (sync.STABLE, STABLE_OLD, STABLE_NEW),
            (sync.DEV, DEV_OLD, DEV_NEW),
        ):
            with self.subTest(channel=channel.name):
                download = Mock()
                self.assertIsNone(sync.verify(channel, new, lambda: new, download))
                with self.assertRaisesRegex(sync.SyncError, "Refusing downgrade"):
                    sync.verify(channel, new, lambda: old, download)
                with self.assertRaisesRegex(sync.SyncError, "Same-version checksum changed"):
                    sync.verify(channel, new, lambda: sync.Pin(new.version, old.sha256), download)
                download.assert_not_called()

    def test_wrong_download_or_concurrent_release_never_produces_candidate(self):
        for channel, old, new, next_pin in (
            (sync.STABLE, STABLE_OLD, STABLE_NEW, STABLE_NEXT),
            (sync.DEV, DEV_OLD, DEV_NEW, DEV_NEXT),
        ):
            with self.subTest(channel=channel.name):
                with self.assertRaisesRegex(sync.SyncError, "did not match"):
                    sync.verify(channel, old, lambda: new, lambda _: old.sha256)
                with self.assertRaisesRegex(sync.SyncError, "changed while verifying"):
                    sync.verify(channel, old, Mock(side_effect=[new, next_pin]), lambda _: new.sha256)

    def test_apply_changes_only_the_pin_and_is_idempotent(self):
        for channel, old, new in (
            (sync.STABLE, STABLE_OLD, STABLE_NEW),
            (sync.DEV, DEV_OLD, DEV_NEW),
        ):
            with self.subTest(channel=channel.name):
                before = cask(channel, old)
                after = sync.apply(channel, before, new, lambda: new)
                self.assertEqual(after, cask(channel, new))
                self.assertEqual(sync.apply(channel, after, new, lambda: new), after)

    def test_apply_refuses_stale_candidate_and_ambiguous_cask(self):
        for channel, old, new, next_pin in (
            (sync.STABLE, STABLE_OLD, STABLE_NEW, STABLE_NEXT),
            (sync.DEV, DEV_OLD, DEV_NEW, DEV_NEXT),
        ):
            with self.subTest(channel=channel.name):
                with self.assertRaisesRegex(sync.SyncError, "no longer current"):
                    sync.apply(channel, cask(channel, old), new, lambda: next_pin)
                with self.assertRaisesRegex(sync.SyncError, "Cask layout changed"):
                    sync.apply(channel, cask(channel, old) + f'  version "{old.version}"\n', new, lambda: new)
        with self.assertRaisesRegex(sync.SyncError, "Cask layout changed"):
            sync.cask_pin(sync.STABLE, cask(sync.DEV, DEV_OLD))

    def test_download_hashes_bytes_and_retry_is_bounded(self):
        url = sync.STABLE.dmg_url(STABLE_NEW.version)
        with patch.object(sync, "open_url", return_value=io.BytesIO(b"abc")) as open_url:
            self.assertEqual(
                sync.download_hash(url),
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            )
        open_url.assert_called_once_with(url)
        delay = Mock()
        operation = Mock(side_effect=[sync.SyncError("not ready"), STABLE_NEW])
        self.assertEqual(sync.retry(operation, attempts=2, delay=delay), STABLE_NEW)
        delay.assert_called_once_with(5)
        operation = Mock(side_effect=sync.SyncError("still not ready"))
        with self.assertRaisesRegex(sync.SyncError, "still not ready"):
            sync.retry(operation, attempts=2, delay=Mock())
        self.assertEqual(operation.call_count, 2)

    def test_script_is_self_contained_when_copied_alone_to_temp_dir(self):
        script_src = Path(__file__).resolve().parents[1] / "scripts" / "sync_harness.py"
        with tempfile.TemporaryDirectory() as tmp:
            copied = Path(tmp) / "sync_harness.py"
            shutil.copy2(script_src, copied)
            result = subprocess.run(
                [sys.executable, str(copied), "--help"],
                cwd=tmp,
                capture_output=True,
                text=True,
                check=True,
            )
        self.assertIn("--channel", result.stdout)
        self.assertIn("--apply", result.stdout)


if __name__ == "__main__":
    unittest.main()

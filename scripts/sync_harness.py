#!/usr/bin/env python3
"""Validate an upstream Harness release (stable or dev) and update only its Cask pin."""

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

UPSTREAM = "EvolvingLMMs-Lab/the-harness"
SHA256 = r"[0-9a-f]{64}"
MAX_INSTALLER_LAG_SECONDS = 6 * 3600
VERSION_LINE = re.compile(r'^  version "([^"\n]+)"$', re.M)
HASH_LINE = re.compile(r'^  sha256 "([^"\n]+)"$', re.M)


class SyncError(Exception):
    pass


@dataclass(frozen=True)
class Channel:
    name: str
    label: str
    cask_token: str
    cask_path: Path
    release_api: str
    version_regex: re.Pattern
    prerelease: bool
    product_prefix: str
    url_line: str

    def version_key(self, version):
        match = self.version_regex.fullmatch(version) if isinstance(version, str) else None
        if not match:
            raise SyncError(f"Invalid {self.name} version")
        return tuple(map(int, match.groups()))

    def tag_for(self, version):
        return f"v{version}" if self.name == "stable" else "dev"

    def download_base(self, version):
        return f"https://github.com/{UPSTREAM}/releases/download/{self.tag_for(version)}"

    def filename(self, version):
        return f"{self.product_prefix}_{version}_aarch64.dmg"

    def dmg_url(self, version):
        return f"{self.download_base(version)}/{self.filename(version)}"

    def manifest_url(self, version):
        return f"{self.download_base(version)}/latest.json"


STABLE = Channel(
    name="stable",
    label="Harness",
    cask_token="the-harness",
    cask_path=Path("Casks/the-harness.rb"),
    release_api=f"https://api.github.com/repos/{UPSTREAM}/releases/latest",
    version_regex=re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"),
    prerelease=False,
    product_prefix="The.Harness",
    url_line=f'  url "https://github.com/{UPSTREAM}/releases/download/v#{{version}}/The.Harness_#{{version}}_aarch64.dmg"',
)

DEV = Channel(
    name="dev",
    label="Harness Dev",
    cask_token="the-harness@dev",
    cask_path=Path("Casks/the-harness@dev.rb"),
    release_api=f"https://api.github.com/repos/{UPSTREAM}/releases/tags/dev",
    version_regex=re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-dev\.(0|[1-9][0-9]*)"),
    prerelease=True,
    product_prefix="The.Harness.Dev",
    url_line=f'  url "https://github.com/{UPSTREAM}/releases/download/dev/The.Harness.Dev_#{{version}}_aarch64.dmg"',
)

CHANNELS = {"stable": STABLE, "dev": DEV}
API_URLS = frozenset(channel.release_api for channel in CHANNELS.values())


@dataclass(frozen=True)
class Pin:
    version: str
    sha256: str

    def __post_init__(self):
        if not isinstance(self.version, str) or not self.version:
            raise SyncError("Invalid version")
        if not isinstance(self.sha256, str) or not re.fullmatch(SHA256, self.sha256):
            raise SyncError("Invalid SHA-256")


def make_pin(channel, version, sha256):
    channel.version_key(version)
    return Pin(version, sha256)


def _parse_published_at(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.timestamp()


def release_pin(channel, manifest, release):
    if not isinstance(manifest, dict) or not isinstance(release, dict):
        raise SyncError("Invalid upstream metadata")
    version = manifest.get("version")
    channel.version_key(version)
    expected_tag = channel.tag_for(version)
    if (
        release.get("tag_name") != expected_tag
        or release.get("draft") is not False
        or release.get("prerelease") is not channel.prerelease
    ):
        if channel.name == "stable":
            raise SyncError("Upstream release is not a public stable release matching manifest version")
        raise SyncError("Upstream release is not the public dev prerelease")
    filename = channel.filename(version)
    assets = release.get("assets")
    if not isinstance(assets, list) or not all(isinstance(item, dict) for item in assets):
        raise SyncError("Invalid upstream asset list")
    matches = [item for item in assets if item.get("name") == filename]
    if len(matches) != 1:
        raise SyncError(f"Expected one uploaded {filename}, found {len(matches)}")
    asset = matches[0]
    digest = asset.get("digest")
    if asset.get("state") != "uploaded" or not isinstance(digest, str) or not digest.startswith("sha256:"):
        raise SyncError(f"{filename} has no uploaded SHA-256 digest")
    pin = make_pin(channel, version, digest.removeprefix("sha256:"))
    if asset.get("browser_download_url") != channel.dmg_url(version):
        raise SyncError(f"Unexpected download URL for {filename}")
    return pin


def open_url(url):
    request = Request(url, headers={"User-Agent": "lmms-lab-homebrew-sync"})
    if url in API_URLS and (token := os.environ.get("GH_TOKEN")):
        # Authenticate only fixed API endpoints. Never forward credentials on redirects.
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    return urlopen(request, timeout=25)


def get_json(url):
    with open_url(url) as response:
        return json.load(response)


def upstream_pin(channel, fetch_json=None, now=time.time):
    fetch = get_json if fetch_json is None else fetch_json
    release = fetch(channel.release_api)
    if not isinstance(release, dict):
        raise SyncError("Invalid upstream metadata")
    if release.get("draft") is not False or release.get("prerelease") is not channel.prerelease:
        if channel.name == "stable":
            raise SyncError("Upstream release is not a public stable release")
        raise SyncError("Upstream release is not the public dev prerelease")
    assets = release.get("assets")
    if not isinstance(assets, list) or not all(isinstance(item, dict) for item in assets):
        raise SyncError("Invalid upstream asset list")
    if channel.name == "stable":
        tag_name = release.get("tag_name")
        if not isinstance(tag_name, str) or not tag_name.startswith("v"):
            raise SyncError("Invalid stable release tag")
        tag_version = tag_name.removeprefix("v")
        channel.version_key(tag_version)
        asset_names = {item.get("name") for item in assets}
        if "latest.json" not in asset_names and channel.filename(tag_version) not in asset_names:
            published_ts = _parse_published_at(release.get("published_at"))
            if published_ts is not None and -60 <= now() - published_ts < MAX_INSTALLER_LAG_SECONDS:
                print(
                    f"Upstream release {tag_name} is awaiting desktop installer assets; deferring sync",
                    file=sys.stderr,
                )
                return None
            raise SyncError(f"Expected latest.json and {channel.filename(tag_version)} on {tag_name}")
        manifest = fetch(channel.manifest_url(tag_version))
    else:
        if release.get("tag_name") != "dev":
            raise SyncError("Upstream release is not the public dev prerelease")
        manifest = fetch(channel.manifest_url(""))
    return release_pin(channel, manifest, release)


def download_hash(url):
    with open_url(url) as response:
        return hashlib.file_digest(response, "sha256").hexdigest()


def cask_pin(channel, text):
    lines = text.splitlines()
    versions, digests = VERSION_LINE.findall(text), HASH_LINE.findall(text)
    if (
        not lines
        or len(versions) != 1
        or len(digests) != 1
        or lines.count(channel.url_line) != 1
        or lines[0] != f'cask "{channel.cask_token}" do'
    ):
        raise SyncError(
            f"Cask layout changed; expected one version, one SHA-256 and the fixed {channel.name} URL"
        )
    return make_pin(channel, versions[0], digests[0])


def needs_update(channel, current, upstream):
    if current == upstream:
        return False
    if current.version == upstream.version:
        raise SyncError(f"Same-version checksum changed for {current.version}; manual review required")
    if channel.version_key(upstream.version) < channel.version_key(current.version):
        raise SyncError(f"Refusing downgrade from {current.version} to {upstream.version}")
    return True


def verify(channel, current, read_pin=None, hash_download=None):
    reader = (lambda: upstream_pin(channel)) if read_pin is None else read_pin
    hasher = download_hash if hash_download is None else hash_download
    pin = reader()
    if pin is None or not needs_update(channel, current, pin):
        return None
    if hasher(channel.dmg_url(pin.version)) != pin.sha256:
        raise SyncError(f"Downloaded SHA-256 did not match metadata for {channel.filename(pin.version)}")
    if reader() != pin:
        raise SyncError("Upstream changed while verifying the DMG")
    return pin


def revised_cask(channel, text, candidate):
    if not needs_update(channel, cask_pin(channel, text), candidate):
        return text
    text = VERSION_LINE.sub(f'  version "{candidate.version}"', text)
    return HASH_LINE.sub(f'  sha256 "{candidate.sha256}"', text)


def apply(channel, text, candidate, read_pin=None):
    reader = (lambda: upstream_pin(channel)) if read_pin is None else read_pin
    if reader() != candidate:
        raise SyncError("Verified candidate is no longer current; run verification again")
    return revised_cask(channel, text, candidate)


def retry(operation, attempts=3, delay=time.sleep):
    for attempt in range(attempts):
        try:
            return operation()
        except (SyncError, URLError, TimeoutError, OSError, ValueError) as error:
            if attempt + 1 == attempts:
                raise
            print(f"Attempt {attempt + 1} failed: {error}", file=sys.stderr)
            delay(5 * (attempt + 1))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--channel",
        choices=tuple(CHANNELS),
        default="stable",
        help="Release channel to sync (default: stable)",
    )
    parser.add_argument("--cask", type=Path, help="Override target Cask file path")
    parser.add_argument("--apply", metavar="CANDIDATE_JSON", help="Apply the pin verified by the read-only job")
    args = parser.parse_args(argv)
    channel = CHANNELS[args.channel]
    cask_path = channel.cask_path if args.cask is None else args.cask
    try:
        text = cask_path.read_bytes().decode("utf-8")
        if args.apply is None:
            current = cask_pin(channel, text)
            candidate = retry(lambda: verify(channel, current))
            print(json.dumps(asdict(candidate) if candidate else {}, separators=(",", ":")))
        else:
            payload = json.loads(args.apply)
            if not isinstance(payload, dict) or set(payload) != {"version", "sha256"}:
                raise SyncError("Expected a verified candidate with version and sha256")
            candidate = make_pin(channel, payload["version"], payload["sha256"])
            result = retry(lambda: apply(channel, text, candidate))
            if result != text:
                cask_path.write_bytes(result.encode("utf-8"))
    except (SyncError, URLError, TimeoutError, OSError, ValueError) as error:
        print(f"{channel.label} sync: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

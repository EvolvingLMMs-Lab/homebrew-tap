#!/usr/bin/env python3
"""Validate the rolling Harness Dev release and update only its Cask pin."""

import argparse
import hashlib
import json
import os
import re
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

UPSTREAM = "EvolvingLMMs-Lab/the-harness"
DOWNLOAD = f"https://github.com/{UPSTREAM}/releases/download/dev"
RELEASE = f"https://api.github.com/repos/{UPSTREAM}/releases/tags/dev"
CASK = Path("Casks/the-harness@dev.rb")
VERSION = r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-dev\.(0|[1-9][0-9]*)"
SHA256 = r"[0-9a-f]{64}"
VERSION_LINE = re.compile(r'^  version "([^"\n]+)"$', re.M)
HASH_LINE = re.compile(r'^  sha256 "([^"\n]+)"$', re.M)
URL_LINE = f'  url "{DOWNLOAD}/The.Harness.Dev_#{{version}}_aarch64.dmg"'


class SyncError(Exception):
    pass


@dataclass(frozen=True)
class Pin:
    version: str
    sha256: str

    def __post_init__(self):
        version_key(self.version)
        if not isinstance(self.sha256, str) or not re.fullmatch(SHA256, self.sha256):
            raise SyncError("Invalid SHA-256")

    @property
    def filename(self):
        return f"The.Harness.Dev_{self.version}_aarch64.dmg"

    @property
    def url(self):
        return f"{DOWNLOAD}/{self.filename}"


def version_key(version):
    match = re.fullmatch(VERSION, version) if isinstance(version, str) else None
    if not match:
        raise SyncError("Invalid dev version")
    return tuple(map(int, match.groups()))


def release_pin(manifest, release):
    if not isinstance(manifest, dict) or not isinstance(release, dict):
        raise SyncError("Invalid upstream metadata")
    version = manifest.get("version")
    version_key(version)
    if (release.get("tag_name") != "dev" or release.get("draft") is not False
            or release.get("prerelease") is not True):
        raise SyncError("Upstream release is not the public dev prerelease")
    filename = f"The.Harness.Dev_{version}_aarch64.dmg"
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
    pin = Pin(version, digest.removeprefix("sha256:"))
    if asset.get("browser_download_url") != pin.url:
        raise SyncError(f"Unexpected download URL for {filename}")
    return pin


def open_url(url):
    request = Request(url, headers={"User-Agent": "lmms-lab-homebrew-dev-sync"})
    if url == RELEASE and (token := os.environ.get("GH_TOKEN")):
        # Authenticate only the fixed API endpoint. Never forward credentials on redirects.
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    return urlopen(request, timeout=25)


def get_json(url):
    with open_url(url) as response:
        return json.load(response)


def upstream_pin():
    return release_pin(get_json(f"{DOWNLOAD}/latest.json"), get_json(RELEASE))


def download_hash(url):
    with open_url(url) as response:
        return hashlib.file_digest(response, "sha256").hexdigest()


def cask_pin(text):
    versions, digests = VERSION_LINE.findall(text), HASH_LINE.findall(text)
    if (len(versions) != 1 or len(digests) != 1 or text.splitlines().count(URL_LINE) != 1
            or text.splitlines()[0] != 'cask "the-harness@dev" do'):
        raise SyncError("Cask layout changed; expected one version, one SHA-256 and the fixed dev URL")
    return Pin(versions[0], digests[0])


def needs_update(current, upstream):
    if current == upstream:
        return False
    if current.version == upstream.version:
        raise SyncError(f"Same-version checksum changed for {current.version}; manual review required")
    if version_key(upstream.version) < version_key(current.version):
        raise SyncError(f"Refusing downgrade from {current.version} to {upstream.version}")
    return True


def verify(current, read_pin=upstream_pin, hash_download=download_hash):
    pin = read_pin()
    if not needs_update(current, pin):
        return None
    if hash_download(pin.url) != pin.sha256:
        raise SyncError(f"Downloaded SHA-256 did not match metadata for {pin.filename}")
    if read_pin() != pin:
        raise SyncError("Upstream changed while verifying the DMG")
    return pin


def revised_cask(text, candidate):
    if not needs_update(cask_pin(text), candidate):
        return text
    text = VERSION_LINE.sub(f'  version "{candidate.version}"', text)
    return HASH_LINE.sub(f'  sha256 "{candidate.sha256}"', text)


def apply(text, candidate, read_pin=upstream_pin):
    if read_pin() != candidate:
        raise SyncError("Verified candidate is no longer current; run verification again")
    return revised_cask(text, candidate)


def retry(operation, attempts=3, delay=time.sleep):
    for attempt in range(attempts):
        try:
            return operation()
        except (SyncError, URLError, TimeoutError, OSError, ValueError) as error:
            if attempt + 1 == attempts:
                raise
            print(f"Attempt {attempt + 1} failed: {error}", file=sys.stderr)
            delay(5 * (attempt + 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", metavar="CANDIDATE_JSON", help="Apply the pin verified by the read-only job")
    args = parser.parse_args()
    try:
        text = CASK.read_bytes().decode("utf-8")
        if args.apply is None:
            current = cask_pin(text)
            candidate = retry(lambda: verify(current))
            print(json.dumps(asdict(candidate) if candidate else {}, separators=(",", ":")))
        else:
            payload = json.loads(args.apply)
            if not isinstance(payload, dict) or set(payload) != {"version", "sha256"}:
                raise SyncError("Expected a verified candidate with version and sha256")
            candidate = Pin(**payload)
            result = retry(lambda: apply(text, candidate))
            if result != text:
                CASK.write_bytes(result.encode("utf-8"))
    except (SyncError, URLError, TimeoutError, OSError, ValueError) as error:
        print(f"Harness Dev sync: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

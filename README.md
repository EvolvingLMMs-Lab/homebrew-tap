# Homebrew Tap for LMMs-Lab

Official Homebrew tap for LMMs-Lab applications.

## Installation

```bash
brew tap EvolvingLMMs-Lab/tap
brew install --cask lmms-lab-writer
```

## Available Casks

| Cask             | Description                                       |
| ---------------- | ------------------------------------------------- |
| `lmms-lab-writer` | AI-native LaTeX editor for researchers             |
| `the-harness@dev` | Development builds of The Harness (Apple Silicon) |

### The Harness Dev

```bash
brew tap EvolvingLMMs-Lab/tap
# Homebrew 7 requires trust for third-party casks.
brew trust --cask EvolvingLMMs-Lab/tap/the-harness@dev
brew install --cask EvolvingLMMs-Lab/tap/the-harness@dev
```

The dev app installs alongside the stable app and uses `~/.harness-dev` for its data.
The upstream dev build is not notarized and macOS may block it from launching.

## Updating

```bash
brew update
brew upgrade --cask lmms-lab-writer
```

### Maintaining The Harness Dev

[The sync workflow](.github/workflows/sync-harness-dev.yml) checks the upstream rolling `dev` release every ten minutes.
It uses the version in `latest.json`, verifies the versioned ARM64 DMG against GitHub's SHA-256 digest, and commits only
changes to the Cask's version and checksum. If the upstream asset is missing, the digest changes for the same version,
or the release changes during verification, the workflow leaves the Cask as-is. Check the Actions log for the reason.
The upstream release removes old DMGs, so installation can briefly return 404 before the tap catches up.

Run the workflow manually with `dry_run` enabled to verify without writing, or run the read-only checks locally with
Python 3.11 or later.

```bash
python3 -m unittest discover -s tests -v
python3 scripts/sync_harness_dev.py
```

## Uninstalling

```bash
brew uninstall --cask lmms-lab-writer
```

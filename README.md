# Homebrew Tap for LMMs-Lab

Official Homebrew tap for LMMs-Lab applications.

## Installation

```bash
brew tap EvolvingLMMs-Lab/tap
brew install --cask lmms-lab-writer
```

## Available Casks

| Cask              | Description                                       |
| ----------------- | ------------------------------------------------- |
| `lmms-lab-writer` | AI-native LaTeX editor for researchers            |
| `the-harness`     | Multimodal agent runtime (Apple Silicon)          |
| `the-harness@dev` | Development builds of The Harness (Apple Silicon) |

### The Harness

```bash
brew tap EvolvingLMMs-Lab/tap
# Homebrew 7 requires trust for third-party casks.
brew trust --cask EvolvingLMMs-Lab/tap/the-harness
brew install --cask EvolvingLMMs-Lab/tap/the-harness
```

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

### Maintaining The Harness Casks

- [The stable sync workflow](.github/workflows/sync-harness.yml) checks the upstream `releases/latest` release every ten minutes and updates `Casks/the-harness.rb`. If a newly tagged release is still waiting for desktop installer assets from `installers.yml`, it defers cleanly until the DMG and `latest.json` are uploaded.
- [The dev sync workflow](.github/workflows/sync-harness-dev.yml) checks the upstream rolling `dev` prerelease every ten minutes and updates `Casks/the-harness@dev.rb`.

Both workflows use the version in `latest.json`, verify the versioned ARM64 DMG against GitHub's SHA-256 digest, download and hash the DMG, and commit only changes to the Cask's version and checksum. If an upstream asset is missing past the build window, the digest changes for the same version, or the release changes during verification, the workflow leaves the Cask as-is. Check the Actions log for the reason.
The upstream `dev` release removes old DMGs, so dev installation can briefly return 404 before the tap catches up.

Run either workflow manually with `dry_run` enabled to verify without writing, or run the read-only checks locally with Python 3.11 or later.

```bash
python3 -m unittest discover -s tests -v
python3 scripts/sync_harness.py --channel stable
python3 scripts/sync_harness.py --channel dev
```

## Uninstalling

```bash
brew uninstall --cask lmms-lab-writer
```

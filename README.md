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

## Uninstalling

```bash
brew uninstall --cask lmms-lab-writer
```

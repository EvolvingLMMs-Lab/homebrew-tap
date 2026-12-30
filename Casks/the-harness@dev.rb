cask "the-harness@dev" do
  version "0.93.0-dev.735"
  sha256 "2441ac4e1b189a61472db147d7415aa287097b55c8e67f263af92c6aaf5213d4"

  url "https://github.com/EvolvingLMMs-Lab/the-harness/releases/download/dev/The.Harness.Dev_#{version}_aarch64.dmg"
  name "The Harness Dev"
  desc "Development builds of the multimodal agent runtime"
  homepage "https://harness.lmms-lab.com/"

  livecheck do
    url "https://github.com/EvolvingLMMs-Lab/the-harness/releases/download/dev/latest.json"
    regex(/\A\d+(?:\.\d+){2}-dev\.\d+\z/i)
    strategy :json do |json, regex|
      json["version"] if json["version"]&.match?(regex)
    end
  end

  auto_updates true
  depends_on :macos
  depends_on arch: :arm64

  app "The Harness Dev.app"

  zap :not_required

  caveats "This upstream development build is not notarized and may be blocked by macOS."
end

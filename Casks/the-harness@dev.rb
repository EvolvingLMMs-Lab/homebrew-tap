cask "the-harness@dev" do
  version "0.90.0-dev.439"
  sha256 "c38fd7b6e34f510811691589d287c4f4438ecb2f0738b1c95b6d867881c66ab6"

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

cask "the-harness" do
  version "0.93.0"
  sha256 "2f22cddb377e7602ed54da9784b0f95fa0d97fcbea141d15449a2669bb67cf23"

  url "https://github.com/EvolvingLMMs-Lab/the-harness/releases/download/v#{version}/The.Harness_#{version}_aarch64.dmg"
  name "The Harness"
  desc "Multimodal agent runtime"
  homepage "https://harness.lmms-lab.com/"

  livecheck do
    url "https://github.com/EvolvingLMMs-Lab/the-harness/releases/latest/download/latest.json"
    regex(/\A\d+(?:\.\d+){2}\z/)
    strategy :json do |json, regex|
      json["version"] if json["version"]&.match?(regex)
    end
  end

  auto_updates true
  depends_on arch: :arm64
  depends_on :macos

  app "The Harness.app"

  zap :not_required
end

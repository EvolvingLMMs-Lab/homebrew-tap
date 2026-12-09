cask "the-harness" do
  version "0.89.0"
  sha256 "770d311291882639e9de76e114c58c2f61ad25f14768c5e25462e4d4ae021166"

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

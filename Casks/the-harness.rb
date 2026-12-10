cask "the-harness" do
  version "0.90.0"
  sha256 "691a00538218ee60296b57a97e4c28b51624217b584144e4fc17e482a97ea1a6"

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

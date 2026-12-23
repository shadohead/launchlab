// What Details shows for a finished spin, for scoring (score.py). Builds against
// this firmware and, to compare, against a release's frozen source.
//
// Input, any number of times: launch_rpm stop_ms count, then per reading
// "ms rpm recovered confidence rejected". Output per spin: the kind of curve,
// readings on it, revolutions, stamina, rate, first band, bands, their seconds.
#include "fixed_riccati.h"
#include "analysis_details.h"
#include <iostream>

int main() {
  static Decay::Session spin;
  static Decay::Workspace work;
  unsigned count;
  while (std::cin >> spin.launcherRpm >> spin.stopMs >> count) {
    if (count > Decay::MAX_SAMPLES) return 1;
    spin.hasStop = true;
    spin.count = count;
    for (unsigned i = 0; i < count; ++i) {
      auto &s = spin.samples[i] = {};
      unsigned recovered, confidence, rejected;
      if (!(std::cin >> s.ms >> s.rpm >> recovered >> confidence >> rejected)) return 1;
      s.recovered = recovered;
      s.pitchConfidence = uint8_t(confidence);
      s.rejected = rejected;
    }
    Decay::Curve curve;
    const auto fit = Decay::fitStoppedModels(spin, work, curve);
    const auto d = AnalysisDetails::summarize(curve, spin.launcherRpm, spin.stopMs / 1000.f);
    std::cout << (fit.best < 0 ? "none" : fit.endpointEstimate ? "estimate" : fit.fixedRiccati ? "law" : "free") << ' '
              << fit.sampleCount << ' ' << d.revolutions << ' ' << d.battleStaminaSeconds << ' ' << d.decayRate << ' '
              << d.firstBand << ' ' << d.count;
    for (unsigned i = 0; i < d.count; ++i) std::cout << ' ' << d.seconds[i];
    std::cout << '\n';
  }
}

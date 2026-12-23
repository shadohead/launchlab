#include "fixed_riccati.h"
#include "decay_record.h"
#include "analysis_details.h"
#include <cassert>
#include <iostream>

static float lawRpm(float launch, float rate, float t) {
  return 1000 * SpinLaw::speed(SpinLaw::clock(launch / 1000) - rate * t);
}
// The heard spin. A room's hum on every other reading and a stretch at half
// speed bent 0.22.2's curve or lost it; a curve ends as the Bey topples; and a
// spin stopped by hand ends at the speed it had.
static void testHeardSpin() {
  static Decay::Session input;
  static Decay::Workspace work;
  Decay::Curve curve;
  const float topple = SpinLaw::clock(8.6f) / 1.05f;
  for (float stop : {topple, .4f * topple}) {
    input = {};
    input.hasStop = true;
    input.launcherRpm = 9000;
    input.stopMs = uint32_t(stop * 1000);
    unsigned real = 0;
    for (unsigned i = 0; i < 1500; ++i) {
      const float t = .9f + i * .1f, rpm = lawRpm(8600, 1.05f, t);
      if (rpm < 1800 || t >= stop) break;
      const bool hum = t > 5 && i % 2, half = i > 100 && i < 130;
      input.samples[input.count++] = {uint32_t(std::lround(t * 1000)), hum ? 3600 : half ? rpm / 2 : rpm};
      real += std::fabs(input.samples[input.count - 1].rpm - rpm) <= 100;
    }
    const auto fit = Decay::fitStoppedModels(input, work, curve);
    assert(fit.best == int(Decay::Model::Riccati) && fit.fixedRiccati && !fit.endpointEstimate);
    assert(fit.sampleCount >= real && fit.sampleCount <= real + 12); // Hum as it crosses the curve.
    assert(curve.rpm[0] == 9000 && curve.rpm[Decay::CURVE_POINTS - 1] == fit.endRpm);
    for (unsigned i = 1; i < Decay::CURVE_POINTS; ++i) {
      assert(curve.rpm[i] <= curve.rpm[i - 1]);
      const float t = curve.seconds(i);
      if (t > 1.5f) assert(std::fabs(curve.rpm[i] - lawRpm(8600, 1.05f, t)) < 40);
    }
    const auto details = AnalysisDetails::summarize(curve, 9000, input.stopMs / 1000.f);
    if (stop == topple) {
      const float below = SpinLaw::clock(1) / 1.05f;
      assert(fit.endRpm == 578 && std::fabs(details.battleStaminaSeconds - (topple - below)) < .5f);
      assert(details.count == 9 && std::fabs(details.seconds[8] - below) < .5f);
      assert(std::fabs(details.decayRate - (9000 - 578) / topple) < .1f);
    } else {
      assert(std::fabs(fit.endRpm - lawRpm(8600, 1.05f, stop)) < 40 && fit.endRpm > 1800);
      assert(!std::isfinite(details.battleStaminaSeconds) && details.complete);
    }
  }
  // No numbers from no speed.
  for (float launch : {float(NAN), float(INFINITY), 0.f, -1.f})
    assert(!AnalysisDetails::summarize(curve, launch, 60).complete && !AnalysisDetails::summarize(curve, launch, 60).count);
  assert(!AnalysisDetails::summarize(curve, 9000, NAN).complete);
}

int main() {
  testHeardSpin();
  static Decay::Session input;
  static Decay::Workspace work;
  input.hasStop = true;
  input.launcherRpm = 7300;
  input.stopMs = 82000;
  Decay::Curve curve;
  for (unsigned count : {0u, 1u, 2u, 9u, 30u}) {
    input.count = count;
    for (unsigned i = 0; i < count; ++i) input.samples[i] = {1000 + 100 * i, 4000};
    const auto fit = Decay::fitStoppedModels(input, work, curve);
    assert(fit.best == int(Decay::Model::Riccati) && fit.endpointEstimate && fit.fixedRiccati);
    assert(fit.sourceCount == count && fit.sampleCount == 0 && work.count == 0);
    assert(!fit.validationPossible && !fit.models[fit.best].all.valid);
    assert(curve.rpm[0] == 7300 && curve.end == 82 && curve.rpm[Decay::CURVE_POINTS - 1] == 578);
    // This is the nonlinear shared drag shape, not the sparse fitter's line.
    assert(curve.rpm[Decay::CURVE_POINTS / 2] < 3650);
    const auto details = AnalysisDetails::summarize(curve, input.launcherRpm, 82);
    assert(details.complete && details.revolutions > 0 && details.count == 7);
    assert(details.battleStaminaSeconds > 0 && details.battleStaminaSeconds < 82);
  }
  for (float rpm : {1.f, 500.f, 7300.f, 65535.f}) for (uint32_t ms : {1u, 100u, 10000u, 300000u}) {
    Decay::Results fit, restored;
    assert(Decay::FixedRiccati::estimate(rpm, 0, ms, 2, fit, curve));
    assert(fit.endRpm == (rpm > 578 ? 578 : 0) && curve.rpm[Decay::CURVE_POINTS - 1] == fit.endRpm);
    for (unsigned i = 0; i < Decay::CURVE_POINTS; ++i) {
      assert(std::isfinite(curve.rpm[i]) && curve.rpm[i] >= 0 && curve.rpm[i] <= rpm);
      if (i) assert(curve.rpm[i] <= curve.rpm[i - 1]);
    }
    Decay::Record::Image record;
    Decay::Record::encode(fit, fit.best, record);
    unsigned slot;
    assert(Decay::Record::decode(record, restored, slot) && restored.endpointEstimate);
    Decay::Curve rebuilt;
    Decay::makeRiccatiCurve(restored, rebuilt);
    for (unsigned i = 0; i < Decay::CURVE_POINTS; ++i) assert(rebuilt.rpm[i] == curve.rpm[i]);
    fit.models[fit.best].params.a *= 2;
    Decay::Record::encode(fit, fit.best, record);
    assert(!Decay::Record::decode(record, restored, slot));
  }
  input.count = 0;
  input.hasStop = false;
  assert(!Decay::fitStoppedModels(input, work, curve).endpointEstimate);
  input.hasStop = true;
  const auto cancelled = Decay::fitStoppedModels(input, work, curve, [](void *) { return false; });
  assert(cancelled.cancelled && !cancelled.endpointEstimate);
  input.stopMs = 0;
  assert(!Decay::fitStoppedModels(input, work, curve).endpointEstimate);
  Decay::Results fit;
  for (float rpm : {0.f, -1.f, NAN, INFINITY})
    assert(!Decay::FixedRiccati::estimate(rpm, 0, 82000, 0, fit, curve));
  std::cout << "PASS: stopped endpoint estimates, monotonic curves, details and export round-trips\n";
}

// The forecast of 0.21.0 to 0.22.2, kept to score new ones against and to replay
// old records (firmware/tools/spin_forecast/rc5). It must keep its answers.
#include "../tools/spin_forecast/rc5/stamina_finish.h"
#include "../tools/spin_forecast/rc5/audio_finish.h"
#include <cassert>
#include <iostream>

static void testEarlyReference() {
  StaminaFinish::EarlyReference ref;
  assert(ref.adjust(9999, 150, true) == 150);
  assert(ref.adjust(10000, 100, true) == 100);
  ref.adjust(10999, 170, true);  // A second redraw cannot vote twice.
  ref.adjust(11000, 140, false);
  ref.adjust(12000, 110, true);
  auto sparse = ref;
  assert(sparse.adjust(16000, 80, true) == 80);
  assert(ref.adjust(15999, 106, true) == 106);
  assert(ref.adjust(16000, 96, false) == 101);  // Median 106, spread exactly ten.
  assert(ref.adjust(17000, 108, true) == 108);
  assert(ref.adjust(18000, 60, false) == 72);

  ref = {};
  assert(ref.adjust(16000, 80, true) == 80);
  ref = {};
  for (unsigned i = 0; i < 6; ++i)
    assert(ref.adjust(10000 + i * 1000, 105 - i, true) == 105 - i);
  assert(ref.adjust(16000, 100, true) == 101.25);  // Even median is 102.5.

  ref = {};
  for (unsigned i = 0; i < 5; ++i) ref.adjust(10000 + i * 1000, 99, true);
  ref.adjust(15999, 110, true);
  assert(ref.adjust(16000, 80, true) == 80);  // The last early estimate breaks agreement.
}

static void testPaceWindows() {
  using namespace StaminaFinish;
  Scratch scratch{};
  auto sampleWindow = [&](bool falling) -> Paces {
    PaceSampler sampler(3);
    for (unsigned i = 0; i < 3; ++i) {
      const float rpm = falling ? 5000 - 1000 * i : 3000 + 1000 * i;
      sampler.add(scratch.live, i, 2000 + 3000 * i, rpm);
    }
    return scratch.live.measurements(sampler.size(), scratch.clock);
  };
  const auto falling = sampleWindow(true);
  for (const auto &p : falling) {
    assert(p.secondsPerUnit > 0);
    assert(std::abs(p.timeAt3k - 8.f) < .001f);
  }
  // Revising a trace in place can remove or restore a measurable decline.
  for (const auto &p : sampleWindow(false)) assert(!std::isfinite(p.secondsPerUnit));
  assert(sampleWindow(true)[0].secondsPerUnit == falling[0].secondsPerUnit);
  for (const auto &p : scratch.live.measurements(0, scratch.clock))
    assert(!std::isfinite(p.secondsPerUnit));

  auto model = WEIGHTS;
  for (auto &r : model.pace) {
    r.beta = {};
    r.beta[0] = 140.;
  }
  auto finish = [&](unsigned ms, const Paces &live, const Paces &opening) {
    return blendFinish({ms, 7000, 0, 0}, 100., live, opening, model);
  };
  assert(finish(10999, falling, falling) == 100.);
  assert(std::abs(finish(11000, falling, falling) - 104.) < .001);
  assert(std::abs(finish(14999, falling, falling) - 116.) < .001);
  assert(std::abs(finish(15000, falling, falling) - 120.) < .001);
  assert(std::abs(finish(20000, Paces{}, falling) - 120.) < .001);
  assert(finish(20000, Paces{}, Paces{}) == 100.);
}

static void testAppendOnlyForecast() {
  AudioFinish::RpmHistory history;
  AcousticClock::Scratch scratch;
  StaminaFinish::Counts counts;StaminaFinish::Publications published;
  StaminaFinish::Scratch a,b;StaminaFinish::EarlyReference earlyA,earlyB;
  unsigned calls=0;
  auto get=[&](unsigned i){
    ++calls;return StaminaFinish::Observation{200+i*100,float(i%7?7000-i:0),i%11==0,i%13==0};
  };
  for(unsigned ms:{10000u,10199u,10200u,16000u,31000u,150000u,295000u}) {
    for(unsigned slots:{ms/100-10,ms/100+3}) { // a late delivery, then windows still in flight
      StaminaFinish::LiveFit fit{ms,7500,0,0};
      calls=0;
      const double whole=StaminaFinish::predict(fit,published,slots,get,a,earlyA);
      const unsigned fullCalls=calls;calls=0;
      assert(whole==StaminaFinish::predict(fit,published,slots,get,b,earlyB,StaminaFinish::WEIGHTS,&counts));
      if(ms>=150000 && slots==ms/100+3)assert(calls+slots-36<fullCalls);
      calls=0;
      const auto cached=AudioFinish::rpmFeatures(ms,7500,slots,get,scratch,history);
      if(ms>=150000 && slots==ms/100+3)assert(calls<slots+32);
      const auto full=AudioFinish::rpmFeatures(ms,7500,slots,get,scratch);
      assert(cached.launch==full.launch && cached.logCount==full.logCount && cached.ratio==full.ratio);
      assert(cached.log10==full.log10 && cached.openingRatio==full.openingRatio && cached.neighbor==full.neighbor);
      assert(cached.live.timeAt3k==full.live.timeAt3k && cached.live.secondsPerUnit==full.live.secondsPerUnit);
      assert(cached.opening.timeAt3k==full.opening.timeAt3k && cached.opening.secondsPerUnit==full.opening.secondsPerUnit);
    }
  }
}

int main() {
  testEarlyReference();
  testPaceWindows();
  testAppendOnlyForecast();
  std::cout << "PASS: the previous forecast is unchanged\n";
}

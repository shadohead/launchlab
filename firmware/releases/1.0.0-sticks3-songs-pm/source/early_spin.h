#pragma once
#include <algorithm>
#include <cmath>

namespace EarlySpin {
constexpr unsigned FIRST_MS = 10000, REFIT_MS = 2000;

// Which forecast an archive holds. Never reuse a number: 5-7 are the release
// candidates', 8 is 0.21.0 to 0.22.2's, 9 the spin law (spin_forecast.h).
enum class Source : unsigned { None=0, FixedRiccati=5, EarlyMic=6, Population=7, Stamina=8, SpinLaw=9 };
struct Forecast {
  unsigned atMs = 0, rawCount = 0;
  float seconds = NAN;          // The likeliest finish: the graph's marker.
  float lo = NAN, hi = NAN;     // Four in five spins like this end in between.
  explicit operator bool() const { return std::isfinite(seconds); }
};
struct Estimate {
  Source source = Source::None;
  float seconds = NAN;
};
inline bool refitDue(unsigned ms, unsigned rawCount, unsigned previousMs, unsigned previousCount) {
  return ms >= FIRST_MS && rawCount >= 10 && rawCount != previousCount && ms >= previousMs + REFIT_MS;
}
}

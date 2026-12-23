#pragma once
#include "spin_law.h"
#include <algorithm>

// When will this spin end? Method, evidence and limits:
// docs/FIRMWARE_ANALYSIS_FORECAST.md. No std::vector, no allocation: a few
// float operations per reading, so the loop can run it.
namespace SpinForecast {
// Spread of finishes the law missed by, on spins with this many readings: four
// in five ended within MISS of it (83 heard by a Stick's own microphone).
constexpr float MISS = .12f, WIDEST = .25f;
constexpr unsigned NEEDED = 20;
// The first readings come from a spin a little slower than the launch.
constexpr float SETTLED = .94f, SETTLED_SPREAD = .05f;
constexpr float RATE = 1.15f, RATE_SPREAD = .6f, SLOWEST = .2f;
constexpr float READING_SPREAD = .012f, CLOCK_SPREAD = .15f, GATE = 4;

struct Finish {
  float seconds = NAN, lo = NAN, hi = NAN;
};

// A least-squares line through the law's clock, one reading at a time, with the
// launch as its first evidence. A reading far off the line is no evidence of
// this spin: half the speed, a hum in the room, the next launch.
class Line {
  float left_ = NAN, rate_ = RATE;       // Clock seconds to the topple, and how fast they pass.
  float p00_ = 0, p01_ = 0, p11_ = 0;    // Their covariance.
  float at_ = 0, first_ = 0, last_ = 0;
  unsigned used_ = 0;

public:
  Line() = default;
  explicit Line(float launchRpm) {
    const float x = SETTLED * launchRpm / 1000;
    if (!(x > SpinLaw::TOPPLE) || !std::isfinite(x)) return;
    left_ = SpinLaw::clock(x);
    const float spread = SETTLED_SPREAD * launchRpm / 1000 / SpinLaw::drag(x);
    p00_ = spread * spread;
    p11_ = RATE_SPREAD * RATE_SPREAD;
  }
  bool started() const { return std::isfinite(left_); }
  unsigned used() const { return used_; }
  float first() const { return first_; }
  float last() const { return last_; }
  float rate() const { return rate_; }
  float leftAt(float seconds) const { return left_ - rate_ * (seconds - at_); }
  // Thousands of RPM on the line, before, between or after its readings.
  float speedAt(float seconds) const { return SpinLaw::speed(leftAt(seconds)); }

  bool add(float seconds, float rpm) {
    const float x = rpm / 1000, dt = seconds - at_;
    if (!started() || !(x > SpinLaw::TOPPLE) || !std::isfinite(x) || !(dt >= 0)) return false;
    const float ahead = left_ - rate_ * dt;
    const float p00 = p00_ - 2 * dt * p01_ + dt * dt * p11_, p01 = p01_ - dt * p11_;
    const float noise = READING_SPREAD * x / SpinLaw::drag(x);
    const float total = p00 + noise * noise + CLOCK_SPREAD * CLOCK_SPREAD;
    const float miss = SpinLaw::clock(x) - ahead;
    if (miss * miss > GATE * GATE * total) return false;
    const float g0 = p00 / total, g1 = p01 / total;
    left_ = ahead + g0 * miss;
    rate_ += g1 * miss;
    p00_ = std::max(0.f, p00 - g0 * p00);
    p01_ = p01 - g0 * p01;
    p11_ = std::max(0.f, p11_ - g1 * p01);
    at_ = last_ = seconds;
    if (!used_++) first_ = seconds;
    return true;
  }

  // Nothing until enough was heard, and nothing when what was heard leaves the
  // finish open: a blank is honest, a wide guess is not.
  Finish finish() const {
    if (used_ < NEEDED || !(rate_ > SLOWEST)) return {};
    const float toGo = left_ / rate_, seconds = at_ + toGo;
    const float variance = (p00_ - 2 * toGo * p01_ + toGo * toGo * p11_) / (rate_ * rate_);
    // 1.28 standard deviations hold four in five, as MISS does.
    const float line = 1.28f * std::sqrt(std::max(0.f, variance)) / seconds;
    const float miss = std::sqrt(MISS * MISS + line * line);
    if (!(seconds > 0) || !(miss <= WIDEST)) return {};
    return {seconds, seconds * (1 - miss), seconds * (1 + miss)};
  }
};

// Follows a trace that only grows. `get(i)` gives {ms, rpm}, rpm 0 where
// nothing usable was heard.
struct Reading {
  unsigned ms = 0;
  float rpm = 0;
};
class Follower {
  Line line_;
  unsigned next_ = 0;

public:
  Follower() = default;
  explicit Follower(float launchRpm) : line_(launchRpm) {}
  template <class Get> void follow(unsigned count, Get get) {
    for (; next_ < count; ++next_) {
      const Reading r = get(next_);
      if (r.rpm > 0) line_.add(r.ms / 1000.f, r.rpm);
    }
  }
  const Line &line() const { return line_; }
};
} // namespace SpinForecast

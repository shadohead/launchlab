#include "spin_forecast.h"
#include <cassert>
#include <iostream>
#include <vector>

using SpinForecast::Line;

// The law integrated the long way, in double precision.
static std::vector<double> integrate(double x, double rate, double step, unsigned steps) {
  auto slope = [&](double v) { return -rate * (.0036 + .0038 * v + .00589 * v * v); };
  std::vector<double> out{x};
  for (unsigned i = 0; i < steps; ++i) {
    const double a = slope(x), b = slope(x + step * a / 2), c = slope(x + step * b / 2), d = slope(x + step * c);
    out.push_back(x += step * (a + 2 * b + 2 * c + d) / 6);
  }
  return out;
}

static void testLaw() {
  for (double rate : {.5, 1.15, 3.}) {
    const auto spin = integrate(9.5, rate, .01, 40000);
    const float left = SpinLaw::clock(9.5f);
    for (unsigned i = 0; i < spin.size() && spin[i] > SpinLaw::TOPPLE; i += 100) {
      assert(std::fabs(SpinLaw::speed(left - float(rate * i * .01)) - spin[i]) < .002);
      assert(std::fabs(SpinLaw::clock(float(spin[i])) - (left - rate * i * .01)) < .02);
    }
  }
  assert(SpinLaw::clock(SpinLaw::TOPPLE) == 0 && std::fabs(SpinLaw::speed(0) - SpinLaw::TOPPLE) < 1e-6f);
}

static float rpmAt(float launch, float rate, float t) {
  return 1000 * SpinLaw::speed(SpinLaw::clock(launch / 1000) - rate * t);
}

// Every rate and launch a Bey can have, from the first twenty readings on.
static void testFinish() {
  for (float launch : {4000.f, 7000.f, 9500.f, 15000.f, 30000.f})
    for (float rate : {.7f, 1.1f, 2.f, 4.f}) {
      const float finish = SpinLaw::clock(launch / 1000) / rate;
      Line line(launch / SpinForecast::SETTLED);
      unsigned shown = 0;
      for (unsigned i = 0; i < 3000; ++i) {
        const float t = .7f + i * .1f, rpm = rpmAt(launch, rate, t);
        if (!(rpm > 1800)) break;
        assert(line.add(t, std::round(rpm / 10) * 10));
        const auto f = line.finish();
        assert(line.used() >= SpinForecast::NEEDED || !std::isfinite(f.seconds));
        if (!std::isfinite(f.seconds)) continue;
        ++shown;
        assert(f.lo < f.seconds && f.seconds < f.hi && f.lo <= .8801f * f.seconds && f.hi >= 1.1199f * f.seconds);
        assert(f.hi <= (1.0001f + SpinForecast::WIDEST) * f.seconds);
        assert(f.lo < finish && finish < f.hi);
        if (t > 10) assert(std::fabs(f.seconds - finish) < .015f * finish + .1f);
      }
      assert(shown > 5);
    }
}

// The recursion in single precision against the same least squares solved at
// once in double: no drift over five minutes of readings.
static void testAgainstBatch() {
  constexpr double SPREADS = 1;
  const float launch = 9000, rate = .45f; // Slow enough to be heard for the whole five minutes.
  Line line(launch);
  const double x0 = SpinForecast::SETTLED * launch / 1000;
  const double u0 = SpinLaw::clock(float(x0));
  const double spread = SpinForecast::SETTLED_SPREAD * launch / 1000 / SpinLaw::drag(float(x0));
  double a00 = SPREADS / (spread * spread), a01 = 0, a11 = 1. / (SpinForecast::RATE_SPREAD * SpinForecast::RATE_SPREAD);
  double b0 = u0 * a00, b1 = SpinForecast::RATE * a11;
  float t = 0;
  for (unsigned i = 0; i < 2990; ++i) {
    t = .7f + i * .1f;
    const float rpm = std::round(rpmAt(8600, rate, t) * (1 + .01f * std::sin(i * 2.4f)));
    if (rpm < 900) break;
    assert(line.add(t, rpm));
    const double x = rpm / 1000, noise = SpinForecast::READING_SPREAD * x / SpinLaw::drag(float(x));
    const double w = 1 / (noise * noise + SpinForecast::CLOCK_SPREAD * SpinForecast::CLOCK_SPREAD);
    const double u = SpinLaw::clock(float(x));
    a00 += w; a01 -= w * t; a11 += w * t * t; b0 += w * u; b1 -= w * t * u;
  }
  assert(line.used() > 1500);
  const double det = a00 * a11 - a01 * a01, left = (b0 * a11 - b1 * a01) / det, k = (a00 * b1 - a01 * b0) / det;
  assert(std::fabs(line.rate() - k) < 2e-4 && std::fabs(line.leftAt(t) - (left - k * t)) < .02);
  assert(std::fabs(line.finish().seconds - left / k) < .1);
}

// What else a microphone hears: a room's hum, half and double the speed, and
// clicks. None of it may move the finish.
static void testDistractions() {
  const float finish = SpinLaw::clock(8.5f) / 1.1f;
  for (int kind = 0; kind < 4; ++kind) {
    Line clean(9000), line(9000);
    for (unsigned i = 0; i < 900; ++i) {
      const float t = .7f + i * .1f, rpm = rpmAt(8500, 1.1f, t);
      if (i % 3 == 0) { clean.add(t, rpm); line.add(t, rpm); continue; }
      if (t < 3) continue;
      const float other = kind == 0 ? 3600 : kind == 1 ? rpm / 2 : kind == 2 ? rpm * 2 : 2000 + 977 * i % 9000;
      if (std::fabs(other - rpm) > .15f * rpm) line.add(t, other);
    }
    assert(std::fabs(clean.finish().seconds - finish) < .01f * finish);
    assert(std::fabs(line.finish().seconds - finish) < .02f * finish);
  }
}

static void testNothingToSay() {
  for (float launch : {0.f, -1.f, 300.f, float(NAN), float(INFINITY)}) {
    Line line(launch);
    for (unsigned i = 0; i < 100; ++i) assert(!line.add(1 + i * .1f, 5000));
    assert(!std::isfinite(line.finish().seconds) && !line.used());
  }
  assert(!std::isfinite(Line().finish().seconds));
  Line line(8000);
  for (float rpm : {0.f, -5.f, 500.f, float(NAN), float(INFINITY)}) assert(!line.add(1, rpm));
  assert(!line.add(NAN, 7000) && !line.add(-1, 7000) && !line.used());
  assert(line.add(2, 7000) && !line.add(1, 7000)); // Never back in time.
  // A Bey that does not slow down is no spin to forecast.
  Line flat(8000);
  for (unsigned i = 0; i < 600; ++i) flat.add(1 + i * .1f, 7520);
  assert(!std::isfinite(flat.finish().seconds));
}

static void testFollower() {
  std::vector<SpinForecast::Reading> heard;
  for (unsigned i = 0; i < 400; ++i)
    heard.push_back({700 + i * 100, i % 5 ? rpmAt(8500, 1.1f, .7f + i * .1f) : 0});
  unsigned reads = 0;
  auto get = [&](unsigned i) { ++reads; return heard[i]; };
  SpinForecast::Follower whole(9000), steps(9000);
  whole.follow(400, get);
  assert(reads == 400);
  for (unsigned n = 0; n <= 400; n += 7) steps.follow(n, get);
  steps.follow(400, get);
  steps.follow(400, get);
  assert(reads == 800); // Each reading once, however often it is asked.
  assert(steps.line().finish().seconds == whole.line().finish().seconds && whole.line().used() == 320);
}

int main() {
  testLaw();
  testFinish();
  testAgainstBatch();
  testDistractions();
  testNothingToSay();
  testFollower();
  std::cout << "PASS: spin law, finish and its range, single precision, distractions, silence\n";
}

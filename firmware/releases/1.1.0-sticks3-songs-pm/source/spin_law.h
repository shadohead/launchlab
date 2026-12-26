#pragma once
#include <cmath>

// How an untouched spin slows down. Speeds in thousands of RPM, times in seconds.
//
//   dx/dt = -k (A + B x + C x^2)
//
// A is the constant drag of the tip, B x its viscous part and C x^2 the air's.
// A Bey keeps the shape; only the rate k is its own, and the launch's. The
// spin ends where the gyroscope no longer holds it up, near TOPPLE, not at 0.
// Integrating the law gives a clock that runs evenly: `clock` seconds are left
// from x to TOPPLE at k = 1, and clock/k at any other rate.
namespace SpinLaw {
constexpr float A = .00360f, B = .00380f, C = .00589f, TOPPLE = .578f;
constexpr float Q = .008389041f; // sqrt(4 A C - B^2)
static_assert(Q * Q > .9999f * (4 * A * C - B * B) && Q * Q < 1.0001f * (4 * A * C - B * B));
inline float angle(float x) { return std::atan((2 * C * x + B) / Q); }
inline float drag(float x) { return A + B * x + C * x * x; }
inline float clock(float x) { return 2 / Q * (angle(x) - angle(TOPPLE)); }
// The speed with `left` clock seconds to go; negative past the topple.
inline float speed(float left) {
  const float at = left * Q / 2 + angle(TOPPLE);
  return at >= 1.5707f ? INFINITY : at <= angle(0) ? 0.f : (Q * std::tan(at) - B) / (2 * C);
}
} // namespace SpinLaw

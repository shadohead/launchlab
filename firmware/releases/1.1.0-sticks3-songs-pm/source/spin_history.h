#pragma once
#include "calibration_archive.h"

// Analysis's past spins, read back from the archive of raw traces
// (calibration_archive.h, the newest 32 since 0.21.0) for the Spins list and
// the Compare page (spin_history_ui.h). Nothing here is saved: every figure is
// worked out again from the stored readings, so a spin recorded by an older
// firmware compares with a new one on equal terms. The numbers behind the
// choices below are in docs/FIRMWARE_SPIN_HISTORY.md.
namespace SpinHistory {
constexpr unsigned KEEP = Calibration::Archive::KEEP;
constexpr unsigned POINTS = 96;            // a spin's curve, one median RPM per equal slice of its time
constexpr float LEVEL_RPM = 5000;          // every comparison starts where both Beys pass this speed
constexpr uint32_t LIMIT_MS = 5 * 60 * 1000;
enum class End : uint8_t { Timeout, Manual, Interrupted };  // the packet's own values
enum class State : uint8_t { Waiting, Ready, Unreadable };

struct Spin {
  uint32_t sequence = 0, durationMs = 0;
  float launchRpm = 0;
  float levelAt = NAN;                     // seconds from the launch to LEVEL_RPM, as heard
  End end = End::Timeout;
  State state = State::Waiting;
  uint16_t rpm[POINTS] = {};               // 0: nothing heard in that slice
  float seconds() const { return durationMs * .001f; }
  float at(unsigned point) const { return (float(point) + .5f) * seconds() / POINTS; }
  // "After 5K" on the pages: how long the Bey kept spinning after it had slowed to LEVEL_RPM, so
  // a harder launch earns nothing. Only a spin that was watched to its end has one.
  float hold() const { return state == State::Ready && end == End::Manual ? seconds() - levelAt : NAN; }
  bool comparable() const { return hold() > 0; }
};

// How a Bey slows, whatever the combination: the same curve run faster or
// slower. `clock` is that curve's own time, in seconds after LEVEL_RPM, and
// `speed` the RPM at such a time. A copy of the forecast's shape, not a use of
// it: a better forecast must not move the figure of a spin already compared.
namespace Shape {
constexpr float A = .0036f, B = .0038f, C = .00589f;  // kRPM/s, per kRPM
inline float q() { return std::sqrt(4 * A * C - B * B); }
inline float angle(float rpm) { return std::atan((2 * C * rpm * .001f + B) / q()); }
inline float clock(float rpm) { return 2 * (angle(LEVEL_RPM) - angle(rpm)) / q(); }
inline float speed(float clock) {
  const float u = angle(LEVEL_RPM) - clock * q() / 2;
  return u > angle(0) ? std::max(0.f, (q() * std::tan(std::min(u, 1.57f)) - B) / (2 * C) * 1000) : 0;
}
} // namespace Shape

// The moment a spin passed LEVEL_RPM, from its readings around that speed. In
// the shape's clock they lie on a line, whose slope is how fast this Bey runs
// the curve. The line is the one most seconds agree with, so what else the
// microphone heard - a harmonic, or a room's steady hum for minutes - is
// outvoted, or never on a line a Bey could follow.
class LevelCrossing {
public:
  static constexpr float FIT_HIGH = 6500, FIT_LOW = 3700, MARGIN = 100;
  static constexpr float SLOWEST = 2, FASTEST = .5f;  // seconds per second of the shape; filmed Beys 0.78 to 1.23
  static constexpr float AGREE_S = 1, APART_S = 3, STRAY = .12f;
  static constexpr unsigned SLICE_MS = 1000, SLICES = 64, MIN_SLICES = 5;
  void reset() { held_ = used_ = 0; at_ = pace_ = NAN; }
  // Readings in time order; a slice of a second counts once, by its median.
  void add(uint32_t ms, float rpm) {
    if (rpm < FIT_LOW || rpm > FIT_HIGH) return;
    if (held_ && ms / SLICE_MS != second_) close();
    second_ = ms / SLICE_MS;
    if (held_ < HELD) { ms_[held_] = ms; rpm_[held_++] = rpm; }
  }
  // Seconds from the launch, or NAN: never beyond what was heard, so there are
  // readings on both sides of the level.
  float find(float launchRpm) {
    close();
    for (unsigned i = 0; i < used_; ++i) clock_[i] = Shape::clock(value_[i]);
    unsigned most = 0;
    float at = 0, pace = 0;
    for (unsigned j = 1; j < used_; ++j)
      for (unsigned i = 0; i < j; ++i) {
        const float apart = time_[j] - time_[i], ran = clock_[j] - clock_[i];
        if (apart < APART_S || ran * SLOWEST < apart || ran * FASTEST > apart) continue;
        const float tryPace = apart / ran, tryAt = time_[i] - clock_[i] * tryPace;
        unsigned agree = 0;
        for (unsigned k = 0; k < used_; ++k) agree += std::fabs(time_[k] - clock_[k] * tryPace - tryAt) < AGREE_S;
        if (agree > most) { most = agree; at = tryAt; pace = tryPace; }
      }
    if (most < MIN_SLICES) return NAN;
    // Least squares over those that agree.
    float n = 0, sx = 0, sy = 0, sxx = 0, sxy = 0, high = 0, low = FIT_HIGH;
    for (unsigned k = 0; k < used_; ++k) {
      const float x = clock_[k], y = time_[k] - at;
      if (std::fabs(y - x * pace) >= AGREE_S) continue;
      ++n; sx += x; sy += y; sxx += x * x; sxy += x * y;
      high = std::max(high, value_[k]); low = std::min(low, value_[k]);
    }
    const float slope = (n * sxy - sx * sy) / (n * sxx - sx * sx), found = at + (sy - slope * sx) / n;
    if (high < LEVEL_RPM + MARGIN || low > LEVEL_RPM - MARGIN || !(slope >= FASTEST && slope <= SLOWEST)) return NAN;
    // The launch was measured by light: the level cannot come much sooner or
    // later than that allows, as it would if the microphone followed half the speed.
    const float expected = -Shape::clock(launchRpm);
    if (found < expected * FASTEST - 2 || found > expected * SLOWEST + 2) return NAN;
    pace_ = slope;
    return at_ = found;
  }
  // Whether the Bey can have had this speed then. Everything, while its own curve is unknown.
  bool possible(float seconds, float rpm) const {
    if (!(pace_ > 0)) return true;
    const float expected = Shape::speed((seconds - at_) / pace_);
    return std::fabs(rpm - expected) <= STRAY * expected;
  }
  static float middle(float *values, unsigned n) {
    std::nth_element(values, values + n / 2, values + n);
    const float upper = values[n / 2];
    return n % 2 ? upper : (upper + *std::max_element(values, values + n / 2)) / 2;
  }
private:
  static constexpr unsigned HELD = 16;
  void close() {
    if (held_ && used_ < SLICES) {
      value_[used_] = middle(rpm_, held_);
      time_[used_++] = .0005f * float(ms_[(held_ - 1) / 2] + ms_[held_ / 2]);
    }
    held_ = 0;
  }
  uint32_t ms_[HELD] = {}, second_ = 0;
  float rpm_[HELD] = {}, value_[SLICES] = {}, time_[SLICES] = {}, clock_[SLICES] = {};
  float at_ = NAN, pace_ = NAN;
  unsigned held_ = 0, used_ = 0;
};
} // namespace SpinHistory

#pragma once
#include <cstdio>
#include "analysis_ui.h"
#include "controls_ui.h"
#include "motion_ui.h"
#include "palette.h"
#include "spin_history_view.h"

namespace SpinHistoryUI {
using SpinHistory::Browser;
using SpinHistory::End;
using SpinHistory::Sides;
using SpinHistory::Spin;
using SpinHistory::State;
using SpinHistory::Store;
using SpinHistory::Verdict;

inline void text(lgfx::LGFXBase &g, const Palette::Colors &c, int x, int y, const char *value, uint16_t ink,
                 int font, decltype(top_right) datum = top_right) {
  g.setTextDatum(datum);
  g.setTextColor(ink, c.background);
  g.drawString(value, x, y, font);
}
inline void footers(lgfx::LGFXBase &g, const Palette::Colors &c, const char *hold, const char *taps) {
  text(g, c, g.width() / 2, 219, hold, c.muted, 1, top_center);
  text(g, c, g.width() / 2, 231, taps, c.muted, 1, top_center);
  g.setTextDatum(top_center);
}

// The list: newest first, a row per spin, then what each column is measured in
// at the top. The time after 5K is the figure to compare, so it alone has the
// accent. (Not "Hold", its name in the code: here that is what B does.)
constexpr int NUMBER_X = 6, TIME_X = 54, LAUNCH_X = 93, HOLD_X = 130, HEAD_Y = 31, ROW_Y = 45, PITCH = 23;
inline void list(lgfx::LGFXBase &g, const Palette::Colors &c, const Store &store, const Browser &browser) {
  char value[24];
  ControlsUI::heading(g, "Spins");
  const int middle = g.width() / 2;
  if (!store.listed()) {
    text(g, c, middle, 84, "Reading spins", c.muted, 2, top_center);
    footers(g, c, "", "Hold B Back");
    return;
  }
  if (!store.count()) {
    text(g, c, middle, 84, store.readable() ? "No spins yet" : "Spins unreadable", c.text, 2, top_center);
    text(g, c, middle, 110, "Launch in Analysis,", c.muted, 1, top_center);
    text(g, c, middle, 122, "tap B when it stops", c.muted, 1, top_center);
    footers(g, c, "", "Hold B Back");
    return;
  }
  const unsigned first = browser.row() / Browser::ROWS * Browser::ROWS;
  const unsigned pages = (store.count() + Browser::ROWS - 1) / Browser::ROWS;
  if (pages > 1) {
    std::snprintf(value, sizeof(value), "%u/%u", first / Browser::ROWS + 1, pages);
    text(g, c, g.width() - 4, 13, value, c.muted, 1);
  }
  text(g, c, TIME_X, HEAD_Y, "Spin", c.muted, 1);
  text(g, c, LAUNCH_X, HEAD_Y, "Launch", c.muted, 1);
  text(g, c, HOLD_X, HEAD_Y, "<5K", c.muted, 1);  // Compare has room for "After 5K"
  for (unsigned i = first; i < std::min(store.count(), first + Browser::ROWS); ++i) {
    const Spin &s = store.spin(i);
    const int y = ROW_Y + int(i - first) * PITCH;
    if (i == browser.row()) g.drawRoundRect(2, y - 2, g.width() - 4, PITCH - 2, 4, c.accent);
    std::snprintf(value, sizeof(value), "%lu", (unsigned long)s.sequence);
    text(g, c, NUMBER_X, y + 5, value, c.muted, 1, top_left);
    if (s.state != State::Ready) {
      text(g, c, HOLD_X, y + 5, s.state == State::Waiting ? "Reading" : "Unreadable", c.muted, 1);
      continue;
    }
    const bool ended = s.end == End::Manual;
    AnalysisUI::clock(value, sizeof(value), uint64_t(s.durationMs / 1000));
    text(g, c, TIME_X, y, value, ended ? c.text : c.muted, 2);
    MotionUI::thousands(value, sizeof(value), s.launchRpm);
    text(g, c, LAUNCH_X, y, value, ended ? c.text : c.muted, 2);
    // A spin nobody saw end says so in place of that time.
    if (!ended) text(g, c, HOLD_X, y + 5, s.end == End::Timeout ? "Limit" : "Cut", c.muted, 1);
    else if (s.comparable()) {
      std::snprintf(value, sizeof(value), "%.0fs", s.hold());
      text(g, c, HOLD_X, y, value, c.accent, 2);
    } else text(g, c, HOLD_X, y, "-", c.muted, 2);
  }
  const Spin &chosen = store.spin(browser.row());
  const bool opens = chosen.state == State::Ready && chosen.end == End::Manual;
  footers(g, c, "Hold B Back", opens ? "A Compare  B Next" : "B Next");
}

// Both sides on one graph, each spin's own heard readings, moved so that all of
// them pass LEVEL_RPM on the same line: right of it only the Bey decides, and
// the ticks on the axis are where each stopped. The microphone loses a Bey long
// before that; dots carry its line on to the stop, along the shape every Bey
// slows by.
constexpr float STOP_RPM = 550;  // 15 filmed spins fell over at 410 to 690
constexpr int GRAPH_LEFT = 26, GRAPH_TOP = 146, GRAPH_BOTTOM = 199;
inline void graph(lgfx::LGFXBase &g, const Palette::Colors &c, const Store &store, const Sides &sides) {
  const int left = GRAPH_LEFT, right = g.width() - 5;
  auto each = [&](auto &&use) {
    for (unsigned i = 0; i < sides.each; ++i) use(store.spin(sides.right[i]), c.text);
    for (unsigned i = 0; i < sides.each; ++i) use(store.spin(sides.left[i]), c.accent);
  };
  bool level = true;
  each([&](const Spin &s, uint16_t) { level = level && s.comparable(); });
  float before = 0, after = 0, peak = 0;
  each([&](const Spin &s, uint16_t) {
    const float at = level ? s.levelAt : 0;
    before = std::max(before, at);
    after = std::max(after, s.seconds() - at);
    peak = std::max(peak, s.launchRpm);
    for (uint16_t rpm : s.rpm) peak = std::max(peak, float(rpm));
  });
  const float top = MicTrace::topRpm(peak), span = std::max(MicTrace::MIN_SPAN_S, before + after);
  auto x = [&](float t) { return left + int(std::lround((t + before) / span * float(right - left))); };
  auto y = [&](float rpm) {
    return GRAPH_BOTTOM - int(std::lround(std::clamp(rpm / top, 0.f, 1.f) * float(GRAPH_BOTTOM - GRAPH_TOP)));
  };
  char value[16];
  for (unsigned i = 1; i <= 3; ++i) {
    const float rpm = top * float(i) / 3;
    for (int dx = left; dx <= right; dx += 4) g.drawFastHLine(dx, y(rpm), 2, c.faint);
    MotionUI::thousands(value, sizeof(value), rpm);
    text(g, c, left - 3, y(rpm) - 3, value, c.muted, 1);
  }
  g.drawFastHLine(left, GRAPH_BOTTOM, right - left + 1, c.muted);
  text(g, c, left - 3, GRAPH_BOTTOM - 3, "0", c.muted, 1);
  if (level)
    for (int dy = GRAPH_TOP; dy < GRAPH_BOTTOM; dy += 4) g.fillRect(x(0), dy, 1, 2, c.muted);
  each([&](const Spin &s, uint16_t ink) {
    const float at = level ? s.levelAt : 0, slice = s.seconds() / SpinHistory::POINTS;
    int px = 0, py = 0;
    float previous = -100, last = 0;
    for (unsigned i = 0; i < SpinHistory::POINTS; ++i) {
      if (!s.rpm[i]) continue;
      const float t = s.at(i);
      const int qx = x(t - at), qy = y(s.rpm[i]);
      // Up to 5 s nothing was heard the line goes on; longer, it breaks.
      if (t - previous <= std::max(5.f, 1.5f * slice)) g.drawLine(px, py, qx, qy, ink);
      else g.drawPixel(qx, qy, ink);
      px = qx; py = qy; previous = t; last = s.rpm[i];
    }
    if (s.end != End::Manual) return;
    if (last > STOP_RPM) {
      const float from = SpinHistory::Shape::clock(last), run = SpinHistory::Shape::clock(STOP_RPM) - from;
      const int stop = x(s.seconds() - at);
      for (int dx = px + 3; dx < stop; dx += 3)
        g.drawPixel(dx, y(SpinHistory::Shape::speed(from + run * float(dx - px) / float(stop - px))), ink);
    }
    g.fillRect(std::min(right - 1, x(s.seconds() - at) - 1), GRAPH_BOTTOM - 5, 2, 5, ink);
  });
  if (level) {
    MotionUI::thousands(value, sizeof(value), SpinHistory::LEVEL_RPM);
    text(g, c, std::max(left + 8, x(0)), GRAPH_BOTTOM + 4, value, c.muted, 1, top_center);
  } else text(g, c, left, GRAPH_BOTTOM + 4, "0s", c.muted, 1, top_left);
  std::snprintf(value, sizeof(value), level ? "+%.0fs" : "%.0fs", level ? after : span);
  text(g, c, right, GRAPH_BOTTOM + 4, value, c.muted, 1);
}

inline void compare(lgfx::LGFXBase &g, const Palette::Colors &c, const Store &store, const Browser &browser) {
  const auto sides = browser.sides(store);
  const auto verdict = judge(store, sides);
  using Kind = Verdict::Kind;
  const int middle = g.width() / 2;
  char value[32];
  ControlsUI::heading(g, "Compare");
  if (verdict.kind == Kind::Loading || verdict.kind == Kind::Alone) {
    const bool loading = verdict.kind == Kind::Loading;
    const bool only = store.count() <= 1;  // or the older ones were cut short, or there are none
    text(g, c, middle, 84, loading ? "Reading spins" : only ? "One spin so far" : "No older spin", loading ? c.muted : c.text, 2, top_center);
    if (!loading) {
      text(g, c, middle, 110, only ? "Spin another, then" : "that can be compared", c.muted, 1, top_center);
      text(g, c, middle, 122, only ? "compare the two" : "with this one", c.muted, 1, top_center);
    }
    footers(g, c, "", "Hold B Back");
    return;
  }
  // The answer first, and nothing called longer that chance could explain.
  const bool called = verdict.kind == Kind::Left || verdict.kind == Kind::Right;
  if (called) std::snprintf(value, sizeof(value), "+%.0f%%", verdict.percent);
  else std::snprintf(value, sizeof(value), "%s", verdict.kind == Kind::Close ? "Too close" : "No result");
  auto slowest = [&](const uint8_t *side) {
    float rpm = store.spin(side[0]).launchRpm;
    for (unsigned i = 1; i < sides.each; ++i) rpm = std::min(rpm, store.spin(side[i]).launchRpm);
    return rpm;
  };
  text(g, c, middle, 28, value, verdict.kind == Kind::Left ? c.accent : c.text, 4, top_center);
  auto name = [&](char *out, unsigned size, const uint8_t *side) {
    const unsigned long newest = store.spin(side[0]).sequence, oldest = store.spin(side[sides.each - 1]).sequence;
    if (sides.each == 1) std::snprintf(out, size, "#%lu", newest);
    else std::snprintf(out, size, "%lu-%lu", oldest, newest);
  };
  if (called) std::snprintf(value, sizeof(value), "%s held longer", verdict.kind == Kind::Left ? "Newer" : "Older");
  else if (verdict.kind == Kind::Unmeasured) std::snprintf(value, sizeof(value), "%s",
                                                              std::min(slowest(sides.left), slowest(sides.right)) < SpinHistory::LEVEL_RPM + 250 ? "Launch was under 5K" : "5K not heard");
  else if (verdict.needed) std::snprintf(value, sizeof(value), "Try %u spins each", verdict.needed);
  else std::snprintf(value, sizeof(value), "Spins vary this much");
  text(g, c, middle, 55, value, c.muted, 1, top_center);
  // The figures, newer spins in the accent as on the graph.
  constexpr int LEFT_X = 85, RIGHT_X = 131;
  if (sides.each > 1) {
    std::snprintf(value, sizeof(value), "%u each", sides.each);
    text(g, c, 4, 70, value, c.muted, 1, top_left);
  }
  name(value, sizeof(value), sides.left);
  text(g, c, LEFT_X, 70, value, c.accent, 1);
  name(value, sizeof(value), sides.right);
  text(g, c, RIGHT_X, 70, value, c.text, 1);
  auto mean = [&](const uint8_t *side, auto &&figure) {
    float sum = 0;
    for (unsigned i = 0; i < sides.each; ++i) sum += figure(store.spin(side[i])) / float(sides.each);
    return sum;
  };
  auto row = [&](int y, const char *label, auto &&figure, auto &&format, int font = 2) {
    text(g, c, 4, font == 1 ? y + 5 : y, label, c.muted, font, top_left);
    format(mean(sides.left, figure));
    text(g, c, LEFT_X, y, value, c.accent, 2);
    format(mean(sides.right, figure));
    text(g, c, RIGHT_X, y, value, c.text, 2);
  };
  auto seconds = [&](float v) { if (v > 0) std::snprintf(value, sizeof(value), "%.0fs", v); else std::snprintf(value, sizeof(value), "-"); };
  row(80, "After 5K", [](const Spin &s) { return s.hold(); }, seconds, 1);
  row(97, "Spin", [](const Spin &s) { return s.seconds(); }, seconds);
  row(114, "Launch", [](const Spin &s) { return s.launchRpm; }, [&](float v) { MotionUI::thousands(value, sizeof(value), v); });
  graph(g, c, store, sides);
  footers(g, c, "Hold B Back", "A More  B Older");
}

inline void draw(lgfx::LGFXBase &g, const Palette::Colors &c, const Store *store, const Browser &browser) {
  if (!store) {
    ControlsUI::heading(g, browser.view() == Browser::View::List ? "Spins" : "Compare");
    text(g, c, g.width() / 2, 84, "Not enough memory", c.warning, 2, top_center);
    footers(g, c, "", "Hold B Back");
  } else if (browser.view() == Browser::View::List) list(g, c, *store, browser);
  else compare(g, c, *store, browser);
}
} // namespace SpinHistoryUI

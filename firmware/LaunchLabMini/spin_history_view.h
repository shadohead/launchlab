#pragma once
#include "spin_history_store.h"

namespace SpinHistory {
// What the Compare page sets against each other: the last `each` spins from a
// chosen one, and the `each` before them. A player testing two parts spins one
// a few times, then the other, so blocks of the same length are the two parts
// without anything to label.
struct Sides {
  static constexpr unsigned MOST = 5;
  uint8_t left[MOST] = {}, right[MOST] = {};  // indices into the store, newest first
  unsigned each = 0;                          // spins on each side; 0 when there is nothing to compare
  bool loading = false;                       // older spins are still being read
};
struct Verdict {
  enum class Kind : uint8_t { Loading, Alone, Unmeasured, Close, Left, Right };
  Kind kind = Kind::Loading;
  float percent = NAN;            // how much longer the longer side held
  unsigned needed = 0;            // Close: spins each that could tell this difference, 0 when MOST could not
};

// How much one Bey's hold() differs from spin to spin, as a fraction of it: the
// spread within each of four Beys over 15 filmed launches, 11 degrees of
// freedom (docs/FIRMWARE_SPIN_HISTORY.md, "How big a difference counts").
constexpr float REPEAT_SPREAD = .065f, REPEAT_FREEDOM = 11;
// The smallest difference that counts with `each` spins a side, in log hold():
// a two-sided 5% t test on the filmed spread, pooled with these spins' own
// (`squares`, about each side's mean), so a wobblier part needs a bigger one.
// One spin each says nothing of its own spread, and at 5% two of the filmed
// Beys' 24 pairs beat themselves: there the test is at 1%.
inline float spread(unsigned each, float squares) {
  return std::sqrt((REPEAT_FREEDOM * REPEAT_SPREAD * REPEAT_SPREAD + squares) / (REPEAT_FREEDOM + 2 * float(each - 1)));
}
inline float smallest(unsigned each, float spread) {
  const float freedom = REPEAT_FREEDOM + 2 * float(each - 1);
  const float t = each == 1 ? 3.106f : 1.96f + 2.372f / freedom + 2.823f / (freedom * freedom);  // Student's, within 0.001
  return t * spread * std::sqrt(2.f / float(each));
}

inline Sides choose(const Store &store, unsigned from, unsigned each, unsigned step) {
  Sides out;
  if (from >= store.count()) return out;
  each = std::clamp(each, 1u, Sides::MOST);
  unsigned found = 0;
  for (unsigned i = from; i < store.count(); ++i) {
    // The chosen spin is always on the left, even without a time after 5K to compare.
    if (store.waiting(i)) { out.loading = true; return out; }
    if (i != from && !store.spin(i).comparable()) continue;
    if (found < each) out.left[found] = uint8_t(i);
    else if (found >= step * each) out.right[found - step * each] = uint8_t(i);
    if (++found == (step + 1) * each) { out.each = each; return out; }
  }
  return out;
}

inline Verdict judge(const Store &store, const Sides &sides) {
  Verdict v;
  if (sides.loading || !store.listed()) return v;
  v.kind = Verdict::Kind::Alone;
  if (!sides.each) return v;
  float mean[2] = {}, squares = 0;
  for (unsigned side = 0; side < 2; ++side) {
    const auto *spins = side ? sides.right : sides.left;
    for (unsigned i = 0; i < sides.each; ++i) mean[side] += std::log(store.spin(spins[i]).hold()) / float(sides.each);
    for (unsigned i = 0; i < sides.each; ++i) {
      const float off = std::log(store.spin(spins[i]).hold()) - mean[side];
      squares += off * off;
    }
  }
  const float difference = mean[0] - mean[1], varies = spread(sides.each, squares);
  v.kind = Verdict::Kind::Unmeasured;
  if (!std::isfinite(difference)) return v;
  v.percent = 100 * std::expm1(std::fabs(difference));
  if (std::fabs(difference) >= smallest(sides.each, varies)) {
    v.kind = difference > 0 ? Verdict::Kind::Left : Verdict::Kind::Right;
    return v;
  }
  v.kind = Verdict::Kind::Close;
  // As many more as would tell, should they differ as these do.
  for (unsigned n = sides.each + 1; n <= Sides::MOST && !v.needed; ++n)
    if (std::fabs(difference) >= smallest(n, varies)) v.needed = n;
  return v;
}

// The two pages over Analysis's own (the page stays Page::Analysis, so the mic
// keeps listening and the next launch is recorded from here too): the Spins
// list, and Compare. A, B and a held B, like every page.
class Browser {
public:
  enum class View : uint8_t { Closed, List, Compare };
  View view() const { return view_; }
  bool open() const { return view_ != View::Closed; }
  void close() { *this = Browser{}; }
  void openList() { *this = Browser{}; view_ = View::List; }
  // From a finished spin: against the one before it, in one press.
  void openCompare() { *this = Browser{}; view_ = View::Compare; }
  unsigned row() const { return row_; }
  unsigned each() const { return each_; }
  Sides sides(const Store &store) const { return choose(store, row_, each_, step_); }
  // Which spin to read next: the page's own first.
  unsigned reading() const { return view_ == View::Compare ? row_ : row_ / ROWS * ROWS; }

  void tapA(const Store &store) {
    if (view_ == View::List) {
      if (row_ < store.count() && store.spin(row_).state == State::Ready && store.spin(row_).end == End::Manual) {
        view_ = View::Compare;
        fromList_ = true;
        each_ = step_ = 1;
      }
    } else if (view_ == View::Compare) {
      // More spins on each side, while there are enough; then one each again.
      each_ = each_ < Sides::MOST ? each_ + 1 : 1;
      step_ = 1;
      settle(store);
    }
  }
  void tapB(const Store &store) {
    if (view_ == View::List) {
      if (store.count()) row_ = uint8_t((row_ + 1) % store.count());
    } else if (view_ == View::Compare) {
      ++step_;  // the block before; past the oldest, the nearest again
      settle(store);
    }
  }
  void holdB() {
    if (view_ == View::Compare && fromList_) { view_ = View::List; fromList_ = false; }
    else close();
  }
  // After spins were read or listed again: a choice there are too few spins
  // for goes back to the nearest one there is.
  void settle(const Store &store) {
    if (row_ >= store.count()) row_ = 0;
    while ((each_ > 1 || step_ > 1)) {
      const auto s = sides(store);
      if (s.loading || s.each) return;
      if (step_ > 1) step_ = 1; else each_ = 1;
    }
  }
  static constexpr unsigned ROWS = 7;

private:
  View view_ = View::Closed;
  bool fromList_ = false;
  uint8_t row_ = 0, each_ = 1, step_ = 1;
};
} // namespace SpinHistory

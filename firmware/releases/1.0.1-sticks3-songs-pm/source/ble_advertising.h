#pragma once
#include <cstdint>

// How often the stick advertises itself while Bluetooth is on and no phone is
// connected. Every advertisement is three transmissions with a listen after
// each, all day, for a phone that is mostly not looking. For FAST_MS after a
// use of the stick, and on the pages where someone is waiting for a phone to
// find it, it goes out every 30-60 ms as before; past that every 211.25 ms,
// which phones still find within a second or two with their app open. A
// battle's frames keep their own pace (battle_radio.h).
namespace BleAdvertising {
struct Interval {uint16_t min,max;};  // 0.625 ms units
static constexpr Interval FAST{48,96},SLOW{338,338};
static constexpr uint32_t FAST_MS=30000;
constexpr bool slow(uint32_t sinceUse,bool searching){return !searching && sinceUse>=FAST_MS;}

class Pace {
public:
  // `running`: the stick's own advertisement is on the air; it is restarted
  // for the new interval, or else takes it at its next start. `may`: not in a
  // pull and not in a battle's window. True when the interval changed.
  template<class Advertising> bool tick(Advertising &ad,bool wantSlow,bool running,bool may) {
    if(wantSlow==slow_ || !may)return false;
    slow_=wantSlow;
    const auto &interval=slow_?SLOW:FAST;
    ad.setMinInterval(interval.min);ad.setMaxInterval(interval.max);
    if(running){ad.stop();ad.start();}
    return true;
  }
  bool slow()const{return slow_;}
private:
  bool slow_=false;
};
}

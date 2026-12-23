#pragma once
#include <cstdint>

// An empty battery switches the unit off by itself, saved, as the side key does.
//
// Through 0.22.2 nothing did: a unit ran until its 3.3 V rail gave way (3,146 mV
// in the last minute of its log, 2026-11-12), in the middle of whatever it was
// doing, and PM1 only cuts the cell at 2.5 V. OFF_MV leaves the cell and the
// last save some room. On that rundown it is at most 4 minutes of play (13 mV a
// minute over the last 25, faster at the end); the percentage reads 0 from
// 3,300 mV. READINGS in a row, one every 5 s, so one sag under a sound is not
// it; the notice then shows for one more reading, so a charger plugged in
// while it is up keeps the unit on.
struct EmptyBattery {
  static constexpr uint16_t OFF_MV=3200,CLEAR_MV=3250;
  static constexpr unsigned READINGS=3;
  enum class Step:uint8_t {None,Warn,Off,Cleared};
  // Each battery reading. onBattery: read, not charging, no computer attached.
  Step sample(uint16_t mv,bool onBattery) {
    if(!onBattery || mv>(warned()?CLEAR_MV:OFF_MV)) {
      const bool was=warned();low_=0;return was?Step::Cleared:Step::None;
    }
    if(low_<=READINGS)++low_;
    return low_<READINGS?Step::None:low_==READINGS?Step::Warn:Step::Off;
  }
  bool warned()const{return low_>=READINGS;}
private:
  uint8_t low_=0;
};

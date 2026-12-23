#pragma once
#include <cstdint>

// A press belongs to the screen it went down on, and to no other until it is
// up: its tap, its hold and what it holds down alike (Controls::Gesture). This
// is what names the screens: it is told what each frame on the panel showed.
//
// Some screens turn up by themselves: a phone's pairing number, a battle card.
// A press that was on its way to what was there before is not an answer to
// them, so one that has just turned up takes none for READ_MS, which is less
// than anyone needs to read it. The player's own steps wait for nothing but
// their frame. Host-testable.
class PressAim {
public:
  static constexpr uint32_t READ_MS=700;
  // A screen's name: what turned up by itself, if anything, above the lowest
  // byte, and the step on it (or the page) in that byte. 0 is none. A battle
  // card's is Session::card().
  static constexpr uint32_t page(unsigned page,unsigned step=0){return (page+1)<<2|step;}
  static constexpr uint32_t pairing(uint32_t number){return 0x80000000u|number<<8;}
  // A frame is on the panel, showing `screen`.
  void drawn(uint32_t screen,uint32_t now) {
    const uint32_t came=screen>>8;
    if(came && came!=newest_){newest_=came;newestAt_=now;}
    shown_=screen;
  }
  // The screen a press going down now is for.
  uint32_t under(uint32_t now)const{return shown_>>8 && now-newestAt_<READ_MS?0:shown_;}
private:
  uint32_t shown_=0,newest_=0,newestAt_=0;
};

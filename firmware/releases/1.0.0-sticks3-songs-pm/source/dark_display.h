#pragma once
#include <cstdint>

// Op 15: the phone reads the numbers, so the stick's screen can stay dark. The
// panel sleeps while measurement continues. A press lights it for a while,
// and ending the link lights it again.
struct DarkDisplay {
  static constexpr uint32_t WAKE_MS=10000;
  bool requested=false,woken=false,panelAsleep=false,waking=false;
  uint32_t wokenAt=0;
  void set(bool dark){requested=dark;woken=false;}
  // True when this press found the panel asleep: nobody saw what it would do,
  // so it only wakes the screen. The panel and not dark(), since a wipe or a
  // pairing number stays lit whatever the phone asked.
  bool press(uint32_t now) {
    if(requested){woken=true;wokenAt=now;}
    return panelAsleep;
  }
  // Each fresh button read. True while such a press lasts, to the pass that
  // sees every button up again, where its click comes.
  bool wakes(bool pressed,bool down,uint32_t now) {
    if(pressed && press(now))waking=true;
    const bool was=waking;
    if(!down)waking=false;
    return was;
  }
  bool dark(uint32_t now)const{return requested && (!woken || now-wokenAt>=WAKE_MS);}
  // The window ends once, so the 32-bit clock cannot wrap into it again.
  void tick(uint32_t now){if(woken && now-wokenAt>=WAKE_MS)woken=false;}
};

#pragma once
#include <cstdint>

// How long the splash screen stays (docs/FIRMWARE_SPLASH.md). It goes up while
// the stick is still starting and holds nothing back: measuring starts behind
// it as it would without it. It goes after SHOW_MS, at the first press, or as
// soon as the screen is needed (a pull, a pairing number, an empty battery).
// Host-testable.
class SplashShow {
public:
  static constexpr uint32_t SHOW_MS=1500;
  void start(uint32_t now){shown_=true;dismissed_=false;at_=now;}
  bool shown()const{return shown_;}
  // Each fresh button read. True while a press that found the splash up lasts,
  // to the pass that sees every button up again, where its click comes: it
  // puts the splash away and does nothing else.
  bool takes(bool pressed,bool down) {
    if(pressed && shown_)dismissed_=taken_=true;
    const bool was=taken_;
    if(!down)taken_=false;
    return was;
  }
  // Each pass. True on the one that ends it: the page behind it is drawn next.
  bool ends(uint32_t now,bool needed) {
    if(!shown_ || (!dismissed_ && !needed && now-at_<SHOW_MS))return false;
    shown_=dismissed_=false;return true;
  }
private:
  bool shown_=false,dismissed_=false,taken_=false;
  uint32_t at_=0;
};

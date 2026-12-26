#pragma once
#include <Preferences.h>
#include "splash_image.h"

// Which splash screen this LaunchLab starts with, one byte. The picture
// itself is in flash (splash_store.h).
class SplashSetting {
public:
  static constexpr const char *KEY="splash";
  // False (and Off) for a stored value this firmware does not know, which is kept.
  static bool load(Preferences &prefs,Splash::Mode &mode) {
    mode=Splash::Mode::Off;
    if(!prefs.isKey(KEY))return true;
    const uint8_t stored=prefs.getUChar(KEY,0xff);
    if(!Splash::valid(stored))return false;
    mode=Splash::Mode(stored);return true;
  }
  static bool save(Preferences &prefs,Splash::Mode mode) {
    if(prefs.putUChar(KEY,uint8_t(mode))!=1)return false;
    Splash::Mode readback;
    return load(prefs,readback) && readback==mode;
  }
};

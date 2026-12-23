#pragma once
#include <Preferences.h>
#include "bey_compass.h"

// Local display preference. Like other settings, writes run at an idle checkpoint.
namespace CompassSetting {
static constexpr const char *KEY="bey_compass";
inline bool load(Preferences &prefs,BeyCompass::Mode &mode) {
  mode=BeyCompass::Mode::Right;
  if(!prefs.isKey(KEY))return true;
  const uint8_t value=prefs.getUChar(KEY,0xff);
  if(!BeyCompass::valid(value))return false;
  mode=BeyCompass::Mode(value);
  return true;
}
inline bool save(Preferences &prefs,BeyCompass::Mode mode) {
  const uint8_t value=uint8_t(mode);
  return BeyCompass::valid(value) && prefs.putUChar(KEY,value)==1 && prefs.getUChar(KEY,0xff)==value;
}
}

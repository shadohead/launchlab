#pragma once
#include "level_indicator.h"

namespace BeyCompass {
enum class Mode:uint8_t {Right,Left,Off};
constexpr bool valid(uint8_t value){return value<=uint8_t(Mode::Off);}
inline bool visible(const StickS3Level::Reading &r,Mode mode) {
  return mode!=Mode::Off && r.valid() && r.degrees>2 && r.right*r.right+r.down*r.down>0;
}
// The arrow leaves at 2 degrees and returns above 2.5: a hand holds a flat
// launch right at that edge, where its tremor made the arrow blink.
inline bool shown(const StickS3Level::Reading &r,Mode mode,bool was) {
  return visible(r,mode) && (was || r.degrees>2.5f);
}
struct Direction {float x,y;};
// The IMU projects world UP onto the launcher. The bubble points uphill.
// The wheel rule is relative to the opposite, lowered edge. Screen Y grows
// down, so a right-spin quarter turn maps (x,y) to (y,-x).
inline Direction travel(const StickS3Level::Reading &r,Mode mode) {
  if(!visible(r,mode))return {0,0};
  const float length=std::hypot(r.right,r.down);
  const float lowX=-r.right/length,lowY=-r.down/length;
  return mode==Mode::Right?Direction{lowY,-lowX}:Direction{-lowY,lowX};
}
// Near level the dot can move less than a pixel while the bearing changes
// considerably. Redraw at a turn of about 2 degrees, or across the dead zone.
inline bool changed(const StickS3Level::Reading &now,const StickS3Level::Reading &drawn,Mode mode,bool drawnArrow) {
  if(shown(now,mode,drawnArrow)!=drawnArrow)return true;
  if(!drawnArrow)return false;
  const float dot=now.right*drawn.right+now.down*drawn.down;
  return dot<=0 || std::fabs(now.right*drawn.down-now.down*drawn.right)>0.035f*dot;
}
}

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <random>
#include "../LaunchLabMini/bey_compass.h"
#include "../LaunchLabMini/mount_orientation.h"

// The Bey Compass from the IMU's own axes to the arrow, against the wheel rule
// as docs/FIRMWARE_TRAINING.md states it: a right-spin Bey tilted right goes
// away from you, tilted left it comes back, tilted toward you it goes right,
// tilted away it curves left; left spin mirrors it.
using Mode=BeyCompass::Mode;using Mount=MountOrientation::Mode;
struct Way {const char *name;float right,away;};   // In the player's own directions.
constexpr float RAD=0.01745329252f;

// What gravity reads on the unit for a launcher whose `lowRight`/`lowAway`
// edge is lowered. Launcher axes: x right, y away from the player, z up.
// The unit's axes come from how it is clipped on, not from mapVector: on Top
// its screen faces up; on Sidecar it stands on edge, screen to the left and
// the B side up. The player holds it with the screen upright: Flip on shows
// native portrait, so the unit's top points away from them; off (the mounted
// default) turns the picture around, so its top points back at them.
static void sample(Mount mount,bool flip,float lowRight,float lowAway,float degrees,float *unit) {
  const float s=std::sin(degrees*RAD),up[3]={-lowRight*s,-lowAway*s,std::cos(degrees*RAD)};
  const float turn=flip?1.0f:-1.0f;
  const float right=turn*up[0],top=turn*up[1];
  if(mount==Mount::Sidecar){unit[0]=up[2];unit[1]=top;unit[2]=-right;}
  else {unit[0]=right;unit[1]=top;unit[2]=up[2];}
}
static StickS3Level::Reading read(Mount mount,bool flip,const float *unit,StickS3Level &level,uint32_t now) {
  float mapped[3];MountOrientation::mapVector(mount,unit,mapped);
  level.feed(mapped[0],mapped[1],mapped[2],now);
  return StickS3Level::forDisplay(level.reading(now),flip);
}

int main() {
  unsigned checked=0;
  for(Mount mount:{Mount::Top,Mount::Sidecar})for(bool flip:{false,true}) {
    float unit[3];StickS3Level probe;
    sample(mount,flip,1,0,15,unit);
    // The bubble sits at the raised edge.
    const auto rightLow=read(mount,flip,unit,probe,1000);
    assert(rightLow.valid() && std::fabs(rightLow.degrees-15)<.01f && rightLow.right<0 && std::fabs(rightLow.down)<1e-5f);
    const struct {const char *tilt;float lowRight,lowAway;Way rightSpin;} rule[]={
      {"tilted right",1,0,{"away",0,1}},{"tilted left",-1,0,{"back",0,-1}},
      {"tilted toward you",0,-1,{"right",1,0}},{"tilted away",0,1,{"left",-1,0}}};
    for(const auto &r:rule)for(float degrees:{3.0f,8.0f,20.0f,45.0f,70.0f,89.0f})for(Mode spin:{Mode::Right,Mode::Left}) {
      StickS3Level level;sample(mount,flip,r.lowRight,r.lowAway,degrees,unit);
      const auto way=BeyCompass::travel(read(mount,flip,unit,level,1000),spin);
      const float mirror=spin==Mode::Right?1:-1;
      // Screen x grows right and y grows toward the player.
      assert(std::fabs(way.x-mirror*r.rightSpin.right)<1e-4f && std::fabs(way.y+mirror*r.rightSpin.away)<1e-4f);
      ++checked;
    }
  }
  // Through vertical and past it the arrow neither jumps nor disappears: only
  // the launcher's lean decides it, not how the angle folds back at 90 degrees.
  for(Mount mount:{Mount::Top,Mount::Sidecar})for(float bearing=0;bearing<360;bearing+=30) {
    BeyCompass::Direction last{0,0};
    for(float degrees=60;degrees<=120;degrees+=.5f) {
      float unit[3];StickS3Level level;sample(mount,true,std::cos(bearing*RAD),std::sin(bearing*RAD),degrees,unit);
      const auto way=BeyCompass::travel(read(mount,true,unit,level,1000),Mode::Right);
      assert(std::fabs(std::hypot(way.x,way.y)-1)<1e-4f);
      if(degrees>60)assert(way.x*last.x+way.y*last.y>.9999f);
      last=way;
    }
  }
  // Exactly level or unread there is no arrow, whatever was drawn before.
  assert(!BeyCompass::shown({StickS3Level::State::Valid,0,0,0},Mode::Right,true));
  assert(!BeyCompass::shown({StickS3Level::State::Moving,20,.5f,0},Mode::Right,true));
  assert(!BeyCompass::shown({StickS3Level::State::Unavailable,20,.5f,0},Mode::Left,true));
  assert(!BeyCompass::shown({StickS3Level::State::Valid,20,.5f,0},Mode::Off,true));
  // Held flat with a hand's tremor, at every tilt around the edge: the arrow
  // must not blink. It still leaves at 2 degrees, and is always there past 2.5.
  std::mt19937 random(5);std::normal_distribution<float> gauss;
  unsigned worst=0;
  for(float held=1.5f;held<=3.0f;held+=.05f) {
    float tremor=0;bool arrow=false;unsigned changes=0;
    for(unsigned frame=0;frame<600;++frame) {   // A minute of level frames.
      tremor=.8f*tremor+.6f*.15f*gauss(random);
      const StickS3Level::Reading r{StickS3Level::State::Valid,std::max(0.0f,held+tremor),.08f,0};
      const bool now=BeyCompass::shown(r,Mode::Right,arrow);
      if(r.degrees<=2)assert(!now);
      if(r.degrees>2.5f)assert(now);
      changes+=now!=arrow;arrow=now;
    }
    worst=std::max(worst,changes);
  }
  assert(worst<20);
  std::cout<<"PASS: "<<checked<<" wheel rule cases from the IMU's axes, both mountings and flips; steady through vertical; at most "
           <<worst<<" arrow changes in a minute of tremor\n";
}

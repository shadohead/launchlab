// Training's two saved records read across an update from 1.0.0 and a rollback
// to it, with 1.0.0's frozen source compiled beside this firmware's. 1.0.0 kept
// a drill's power as a percentage of the player's own full pull, this one in
// steps of 500 rpm: each must read the other's as the drill's own and lose
// nothing else, and the stars and 1.0.0's power base must come through both ways.
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <iostream>
// Needs clang: see test_effect_store_compat.
#if defined(__GNUC__) && !defined(__clang__)
#error "test_training_compat needs clang (GCC merges byte-identical #pragma once headers)"
#endif
#include "../LaunchLabMini/training_setup.h"
namespace Released100 {
#include "../releases/1.0.0-sticks3-songs-pm/source/training_setup.h"
}
namespace Now=Training;
namespace Then=Released100::Training;

namespace {
constexpr unsigned SLOTS=Now::Setup::SLOTS,BYTES=Now::Setup::IMAGE_BYTES;
static_assert(Then::Setup::IMAGE_BYTES==BYTES && Then::Setup::VERSION==Now::Setup::VERSION && Then::DRILL_COUNT==Now::DRILL_COUNT);

// Written by one release and read by the other: every field but the power is
// what the player set, and each power is the drill's own (off stays off).
template<class From,class To> To crossed(const From &from) {
  uint8_t image[BYTES];from.encode(image);
  To to;assert(To::decode(image,sizeof(image),to));
  assert(to.last==from.last && to.launches==from.launches);
  for(unsigned i=0;i<SLOTS;++i) {
    assert(to.tilt[i]==from.tilt[i] && to.match[i]==from.match[i]);
    assert(to.power[i]==(from.power[i]==From::OFF?To::OFF:To::OWN_TARGET));
  }
  return to;
}
// Every power a player can choose on every drill, beside a moved tilt, a moved match and sets of three.
template<class From,class To,class Moved> unsigned every_power(const Moved &moved) {
  unsigned walked=0;
  for(unsigned i=0;i<Now::DRILL_COUNT;++i) {
    From s=moved;const auto start=s.power[i];
    do {crossed<From,To>(s);++walked;moved.step(s,i);} while(s.power[i]!=start);
  }
  return walked;
}
struct NowMoved:Now::Setup {
  NowMoved(){open(Now::drill(4));stepLaunches(true);stepTilt(Now::drill(1),false);stepMatch(Now::drill(3),false);stepPower(Now::drill(2),false);}
  void step(Now::Setup &s,unsigned i)const{s.stepPower(Now::drill(i),false);}
};
struct ThenMoved:Then::Setup {
  ThenMoved(){open(Then::drill(4));stepLaunches(true);stepTilt(Then::drill(1),false,true);stepMatch(Then::drill(3),false);stepPower(Then::drill(2),false);}
  void step(Then::Setup &s,unsigned i)const{s.stepPower(Then::drill(i),false);}
};

void the_setup_crosses_both_ways() {
  const NowMoved now;const ThenMoved then;
  assert(now.power[2] && now.tilt[1] && now.match[3] && now.launches==3 && now.last==4);
  assert(then.power[2] && then.tilt[1] && then.match[3] && then.launches==3 && then.last==4);
  const unsigned back=every_power<Now::Setup,Then::Setup>(now),on=every_power<Then::Setup,Now::Setup>(then);
  assert(back>200 && on>80);
  // What each then plays: the drill as that release has it, at the player's tilt.
  const Then::Setup old=crossed<Now::Setup,Then::Setup>(now);
  assert(old.target(Then::drill(2)).power==Then::drill(2).target.power && old.target(Then::drill(1)).tilt.max==now.target(Now::drill(1)).tilt.max);
  const Now::Setup updated=crossed<Then::Setup,Now::Setup>(then);
  assert(updated.target(Now::drill(2)).power==Now::drill(2).target.power && updated.target(Now::drill(1)).tilt.max==then.target(Then::drill(1)).tilt.max);
  std::cout<<back<<" setups of this firmware read by 1.0.0, "<<on<<" of 1.0.0's read by this one\n";
}

void the_stars_and_the_power_base_cross_both_ways() {
  Then::Progress old;assert(old.setBase(9123));old.finish(0,3);old.finish(1,1);
  uint8_t image[Then::Progress::IMAGE_BYTES];static_assert(sizeof(image)==Now::Progress::IMAGE_BYTES);
  old.encode(image);
  Now::Progress now;assert(Now::Progress::decode(image,sizeof(image),now));
  assert(now.stars(0)==3 && now.stars(1)==1 && now.sets[0]==1 && now.sets[1]==1);
  now.finish(1,2);now.finish(5,1);now.encode(image);
  Then::Progress back;assert(Then::Progress::decode(image,sizeof(image),back));
  assert(back.base==9123 && back.stars(0)==3 && back.stars(1)==2 && back.sets[1]==2 && back.stars(5)==1);
  // A stick that never ran 1.0.0 has no base: 1.0.0 takes its best launch, as on any new stick.
  now=Now::Progress{};now.finish(0,3);now.encode(image);
  assert(Then::Progress::decode(image,sizeof(image),back) && !back.base && back.stars(0)==3);
}
}

int main() {
  the_setup_crosses_both_ways();
  the_stars_and_the_power_base_cross_both_ways();
  std::cout<<"PASS: Training's setup and stars survive an update from 1.0.0 and a rollback to it, read with 1.0.0's own code\n";
}

#pragma once
#include "training_drills.h"

// How the player has Training set up: the drill opened last (Training opens
// on it), the launches a set, and each drill's targets where they were moved
// from its own. A record of its own beside Progress, so firmware 0.22, which
// does not know it, keeps the stars as they are.
namespace Training {
struct Setup {
  static constexpr uint8_t VERSION=1,OWN_TARGET=0,OFF=255;  // OWN_TARGET: the drill's own
  static constexpr unsigned SLOTS=Progress::SLOTS,IMAGE_BYTES=3+3*SLOTS,RPM_STEP=500;
  uint8_t last=0,launches=SET;
  // By drill id: the most tilt in degrees, the least power in steps of
  // RPM_STEP, and the most a launch may be off the first in percent.
  // 1.0.0 kept the power here in percent of the player's own (30 to 100). No
  // step is one of those (POWERS), so each release reads the other's power as
  // the drill's own and everything else as it is, both ways.
  uint8_t tilt[SLOTS]={},power[SLOTS]={},match[SLOTS]={};
  void open(const Drill &d){choose(LAST_AT,last,d.id);}

  // The drill as the player plays it. A target with both ends (Soft launch's
  // power) moves whole; a tilted launch keeps the least tilt that makes it one.
  Target target(const Drill &d)const {
    Target t=d.target;
    const uint8_t limit=tilt[d.id];const unsigned least=power[d.id]*RPM_STEP;
    if(limit==OFF)t.tilt=Band{};
    else if(limit)t.tilt.max=limit;
    if(power[d.id]==OFF)t.power=Band{};
    else if(least){if(t.power.max)t.power.max=uint16_t(least+(t.power.max-t.power.min));t.power.min=uint16_t(least);}
    if(match[d.id])t.match=match[d.id];
    return t;
  }
  bool moved(const Drill &d)const{return tilt[d.id] || power[d.id] || match[d.id];}
  // Whether a finished set earns the drill's stars: its own targets, a full set.
  bool ranked(const Drill &d)const{return !(d.flags&OWN) && !moved(d) && launches>=SET;}
  // Something on the drill's Targets page is not as it came.
  bool changed(const Drill &d)const{return moved(d) || launches!=SET;}
  void reset(const Drill &d) {
    choose(TILT_AT+d.id,tilt[d.id],OWN_TARGET);choose(POWER_AT+d.id,power[d.id],OWN_TARGET);
    choose(MATCH_AT+d.id,match[d.id],OWN_TARGET);choose(LAUNCHES_AT,launches,SET);
  }

  // The next choice of a target, or with `back` the one before it. My drill's
  // tilt or power may be off, but never both: a launch is always marked on something.
  void stepTilt(const Drill &d,bool back) {
    const Band &own=d.target.tilt;
    if(!own.scored())return;
    const bool off=(d.flags&OWN) && power[d.id]!=OFF;
    choose(TILT_AT+d.id,tilt[d.id],stored(step(TILTS,tilt[d.id]?tilt[d.id]:uint8_t(own.max),back,[&](uint8_t v){return v==OFF?off:tiltFits(own,v);}),own.max));
  }
  void stepPower(const Drill &d,bool back) {
    const Band &own=d.target.power;
    if(!own.scored())return;
    const bool off=(d.flags&OWN) && tilt[d.id]!=OFF;
    const uint8_t least=uint8_t(own.min/RPM_STEP);
    choose(POWER_AT+d.id,power[d.id],stored(step(POWERS,power[d.id]?power[d.id]:least,back,[&](uint8_t v){return v==OFF?off:powerFits(own,v);}),least));
  }
  void stepMatch(const Drill &d,bool back) {
    if(!d.target.match)return;
    choose(MATCH_AT+d.id,match[d.id],stored(step(MATCHES,match[d.id]?match[d.id]:d.target.match,back,[](uint8_t){return true;}),d.target.match));
  }
  void stepLaunches(bool back){choose(LAUNCHES_AT,launches,step(SETS,launches,back,[](uint8_t){return true;}));}

  bool chosen()const{return chosen_;}  // since it was made, on this setup
  // The choices made since on a setup of its own go over the one kept from
  // before: also one that is what the drills come with, like Full power as the
  // last drill or a target put back.
  void join(const Setup &kept) {
    uint8_t mine[IMAGE_BYTES],image[IMAGE_BYTES];encode(mine);kept.encode(image);
    for(unsigned i=0;i<IMAGE_BYTES;++i)if(chosen_>>i&1)image[i]=mine[i];
    decode(image,sizeof(image),*this);
  }
  void encode(uint8_t *image)const {
    image[0]=VERSION;image[1]=last;image[2]=launches;
    std::memcpy(image+3,tilt,SLOTS);std::memcpy(image+3+SLOTS,power,SLOTS);std::memcpy(image+3+2*SLOTS,match,SLOTS);
  }
  // False for a record of another version or length. A choice this firmware
  // does not offer reads as the drill's own; a drill it does not have (a later
  // release's) keeps its choices, so going back and forward loses nothing.
  static bool decode(const uint8_t *image,size_t length,Setup &out) {
    if(length!=IMAGE_BYTES || image[0]!=VERSION)return false;
    Setup s;s.last=image[1];s.launches=image[2];
    std::memcpy(s.tilt,image+3,SLOTS);std::memcpy(s.power,image+3+SLOTS,SLOTS);std::memcpy(s.match,image+3+2*SLOTS,SLOTS);
    if(s.last>=SLOTS)s.last=0;
    if(!among(SETS,s.launches))s.launches=SET;
    for(const Drill &d:DRILLS) {
      uint8_t &t=s.tilt[d.id],&p=s.power[d.id],&m=s.match[d.id];
      const bool own=d.flags&OWN;
      if(t && !(d.target.tilt.scored() && among(TILTS,t) && (t==OFF?own:tiltFits(d.target.tilt,t))))t=OWN_TARGET;
      if(p && !(d.target.power.scored() && among(POWERS,p) && (p==OFF?own && t!=OFF:powerFits(d.target.power,p))))p=OWN_TARGET;
      if(m && !(d.target.match && among(MATCHES,m)))m=OWN_TARGET;
    }
    out=s;return true;
  }
  bool operator==(const Setup &o)const {
    return last==o.last && launches==o.launches && !std::memcmp(tilt,o.tilt,SLOTS) && !std::memcmp(power,o.power,SLOTS) && !std::memcmp(match,o.match,SLOTS);
  }
private:
  // What the player chose on this setup (join): a bit for each byte of its image.
  uint64_t chosen_=0;
  static_assert(IMAGE_BYTES<=64,"A bit for each byte");
  static constexpr unsigned LAST_AT=1,LAUNCHES_AT=2,TILT_AT=3,POWER_AT=TILT_AT+SLOTS,MATCH_AT=POWER_AT+SLOTS;
  void choose(unsigned at,uint8_t &field,uint8_t value){field=value;chosen_|=uint64_t(1)<<at;}
  // What A walks through, in order.
  static constexpr uint8_t TILTS[]={3,5,8,10,12,15,18,20,25,30,35,40,45,50,60,OFF},
    POWERS[]={4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,OFF},  // 2,000 to 14,000 rpm
    MATCHES[]={3,5,7,10,15},SETS[]={3,SET,MAX_REPS};
  static constexpr unsigned MOST_RPM=28*RPM_STEP;
  static_assert(MOST_RPM<30*RPM_STEP,"30 and up were 1.0.0's percentages");
  // Room above the least tilt, and not so far from the drill's own limit that it is another launch.
  static constexpr bool tiltFits(const Band &own,uint8_t v){return v>own.min+1 && v<=std::max(30,own.max+15);}
  // Every step, a band with two ends as far as its upper one is still a step.
  static constexpr bool powerFits(const Band &own,uint8_t v){return v*RPM_STEP+(own.max?own.max-own.min:0)<=MOST_RPM;}
  static uint8_t stored(uint8_t value,unsigned own){return value==own?OWN_TARGET:value;}
  template<size_t N> static bool among(const uint8_t (&options)[N],uint8_t value) {
    for(uint8_t v:options)if(v==value)return true;
    return false;
  }
  template<size_t N,class Fits> static uint8_t step(const uint8_t (&options)[N],uint8_t now,bool back,Fits fits) {
    size_t at=0;while(at+1<N && options[at]!=now)++at;
    for(size_t i=1;i<=N;++i){const uint8_t v=options[(at+(back?N-i:i))%N];if(fits(v))return v;}
    return now;
  }
};
}

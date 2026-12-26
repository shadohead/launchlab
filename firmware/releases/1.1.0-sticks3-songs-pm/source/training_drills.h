#pragma once
#include "training.h"

// Training's drills. What each launch is, how it is done and why comes from
// competitive Beyblade X players' own guides and the official rules and
// videos: docs/FIRMWARE_TRAINING.md holds that text, each source and where
// they disagree. Here is only a cue to read while holding the launcher, one
// line of the launch page (21 letters, test_training_ui.cpp). Directions are
// for a right-spin Bey seen from the players' side of the Xtreme Stadium:
// "far" is the X-line's side, "left" the B side.
// No competitive source gives a launch in degrees: players say level, slight
// and steep. The bands below are the stick's reading of those words (level:
// under 8 degrees at release; slight: 6 to 18; steep: 20 to 45), to be tuned
// from hand tests, never facts about the launch. Nor does any source give an
// RPM: they say firm, hard and full. The figures below are one set for every
// player (1.0.1), read from 311 saved launches of one player: half reached
// 6,500 rpm, a quarter 9,000. A player can move every target
// (training_setup.h).
// A drill's id is its slot in the saved records: never reuse one.
namespace Training {
static constexpr Band LEVEL{0,8},SLIGHT{6,18},STEEP{20,45};
// In the order they are taught, which is the order of the list.
inline constexpr Drill DRILLS[]={
  {0,"Full power","Level, full force",{{0,10},{8000,0},0,0},FASTEST},
  {1,"Flat launch","Dead level, at centre",{LEVEL,{6000,0},0,0},0},
  {2,"Soft launch","Same pull, softer",{{0,10},{4000,6000},0,0},0},
  {3,"Same again","Repeat your first",{{0,0},{0,0},0,7},0},
  {4,"Tilt launch","Pull along the tilt",{SLIGHT,{5000,0},0,0},0},
  {5,"X dash","Flat on the far rail",{LEVEL,{7500,0},0,0},0},
  {6,"Wind-up","Edge of centre ring",{{0,10},{6000,0},0,0},0},
  {7,"Tungsten","From left, tip ahead",{STEEP,{6000,0},0,0},0},
  {8,"Drop stall","Low, far left corner",{SLIGHT,{6000,0},0,0},0},
  {9,"Reverse X dash","Beside the rail, hard",{SLIGHT,{6500,0},0,0},0},
  {10,"My drill","Your own targets",{{0,10},{7000,0},0,0},OWN},
};
static constexpr unsigned DRILL_COUNT=sizeof(DRILLS)/sizeof(DRILLS[0]);
// Bit i: drill i starts a group of the list: the basics, the attack
// launches, the stalls, then the player's own.
static constexpr unsigned DRILL_GROUPS=(1u<<5)|(1u<<8)|(1u<<10);
// Every drill has a slot of its own in the saved records.
constexpr bool slotsDistinct() {
  for(unsigned i=0;i<DRILL_COUNT;++i) {
    if(DRILLS[i].id>=Progress::SLOTS)return false;
    for(unsigned j=0;j<i;++j)if(DRILLS[j].id==DRILLS[i].id)return false;
  }
  return true;
}
static_assert(slotsDistinct(),"each drill's id is its own slot in Training's saved records");
constexpr const Drill &drill(unsigned index){return DRILLS[index<DRILL_COUNT?index:0];}
// A drill's place in the list by its id; the first for an id this firmware has not.
constexpr unsigned drillIndex(unsigned id) {
  for(unsigned i=0;i<DRILL_COUNT;++i)if(DRILLS[i].id==id)return i;
  return 0;
}
// The one a finished set leads on to: the next standard drill, round to the first.
constexpr unsigned nextDrill(unsigned index) {
  do index=(index+1)%DRILL_COUNT;while(DRILLS[index].flags&OWN);
  return index;
}
}

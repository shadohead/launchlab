#pragma once
#include "training.h"

// Training's drills and playlists. What each launch is and how it is done
// comes from competitive Beyblade X players' own guides and the official
// rules and videos (docs/FIRMWARE_TRAINING.md lists each source and where
// they disagree); the text here is that, cut to the screen. Directions are
// for a right-spin Bey seen from the players' side of the Xtreme Stadium:
// "far" is the X-line's side, "left" the B side.
// No competitive source gives a launch in degrees: players say level, slight
// and steep. The bands below are the stick's reading of those words (level:
// under 8 degrees at release; slight: 6 to 18; steep: 20 to 45), to be tuned
// from hand tests, never facts about the launch.
// A drill's id is its slot in the saved record: never reuse one.
namespace Training {
static constexpr Band LEVEL{0,8},SLIGHT{6,18},STEEP{20,45};
inline constexpr Drill DRILLS[]={
  {0,"Full power",
    "Your hardest launch, kept level. Its fastest RPM becomes your power base: the other drills mark power as a share of it.",
    {"Crouch low, launcher level over the centre.","Holding hand still. One fast, straight pull.","Redo this drill as you get stronger."},
    "It drops straight down and stays in.",{{0,10},{90,0},0,0},5,SETS_BASE},
  {1,"Flat launch",
    "The launcher dead level, aimed at the centre. The base of every launch and the fastest way onto the X-line. Too hard and an attack type rides the rail out.",
    {"Hold level over the centre, 20 cm up or less.","Pull straight back. The holding hand does not move.","Stay level until the string is out."},
    "It lands flat, in the centre.",{LEVEL,{70,0},0,0},5,0},
  {2,"Soft launch",
    "Power control: the same launch with less pull. A slower Bey moves less, so it stays off the rail. For when you have the stamina, or against opposite spin.",
    {"Set up exactly as for a flat launch.","Pull smoothly, at about three quarters.","Too soft loses the spin finish: stay over half."},
    "It settles in the centre and stays off the rail.",{{0,10},{50,80},0,0},5,0},
  {3,"Same again",
    "A launch you can repeat is one you can adjust. Top players change one small thing at a time. Make five launches that match your first.",
    {"Pick a strength you can hold: about three quarters.","Same grip, same stance, same pull each time.","Each launch within 7% of the first."},
    "The Bey takes the same path each time.",{{0,0},{0,0},0,7},5,0},
  {4,"Tilt launch",
    "Tilt steers the Bey. Tilt right and it rolls away from you; left, it comes back; toward you, it goes right; away, it curves left. Left-spin is the mirror.",
    {"Tilt the launcher a little: slight is enough.","Hold the tilt still and pull straight along it.","Too steep scrapes and bleeds spin."},
    "It goes where the tilt says.",{SLIGHT,{60,0},0,0},5,0},
  {5,"X dash",
    "An instant Xtreme Dash: the Bey meets the X-line as it lands and crosses at full power. The answer to a Bey climbing to a corner. Miss and you may ride out.",
    {"Hold dead level, so the Bey lands flat on the rail.","Aim at the far left, so it lands on the rail going its own way.","Pull at full power."},
    "It dashes at once and stays in.",{LEVEL,{85,0},0,0},5,0},
  {6,"Wind-up",
    "A late X dash. Launched almost flat onto the edge of the centre ring, the Bey circles wider until it reaches the rail. Best on Rush and Low Rush, against stamina.",
    {"Hold almost level: the slightest tilt.","Aim at the outer edge of the centre ring, not its middle.","Use a firm pull you can repeat."},
    "It spirals out, then dashes.",{{0,10},{70,0},0,0},5,0},
  {7,"Tungsten",
    "Named after the player Tungsten Rat. From the left, the launcher tilts steeply forward: the Bey loops the far left corner and comes straight down into the centre.",
    {"Stand on the left. Tilt the launcher steeply forward.","Point it slightly toward the far left corner.","Taper, Rush and Flat bite best."},
    "It loops the corner and strikes at once.",{STEEP,{70,0},0,0},5,0},
  {8,"Drop stall",
    "The Bey climbs to the flat far left corner, waits there out of reach while the opponent settles, then drops onto it. Also called a drop launch.",
    {"From the left, launcher low, near your edge.","Tilt very slightly toward the far left corner.","Pull at about 80%. Too soft will not stall."},
    "It sits in the corner, then drops.",{SLIGHT,{70,0},0,0},5,0},
  {9,"Reverse X dash",
    "The Bey lands beside the rail and creeps along it the wrong way, lingers in the far left corner, then drops in. It dodges the opening hits.",
    {"From the right, tilt slightly away from the rail.","Land beside the rail, as close as you can.","Pull hard, forearm rigid."},
    "It crawls along the rail, then drops in.",{SLIGHT,{75,0},0,0},5,0},
};
static constexpr unsigned DRILL_COUNT=sizeof(DRILLS)/sizeof(DRILLS[0]);
// Every drill has a slot of its own in the saved record.
constexpr bool slotsDistinct() {
  for(unsigned i=0;i<DRILL_COUNT;++i) {
    if(DRILLS[i].id>=Progress::SLOTS)return false;
    for(unsigned j=0;j<i;++j)if(DRILLS[j].id==DRILLS[i].id)return false;
  }
  return true;
}
static_assert(slotsDistinct(),"each drill's id is its own slot in Training's saved record");
// A playlist's drills, by their place in DRILLS, in the order they are taught.
struct Playlist {const char *name;uint8_t count;uint8_t drills[6];};
inline constexpr Playlist LISTS[]={
  {"Basics",5,{0,1,2,3,4}},
  {"Attack",3,{5,6,7}},
  {"Stall",2,{8,9}},
};
static constexpr unsigned PLAYLISTS=sizeof(LISTS)/sizeof(LISTS[0]);
constexpr const Drill &drill(unsigned index){return DRILLS[index<DRILL_COUNT?index:0];}
constexpr const Playlist &playlist(unsigned index){return LISTS[index<PLAYLISTS?index:0];}
}

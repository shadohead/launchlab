// Training (training.h, training_drills.h, training_setup.h, controls.h): how
// a launch is marked, how a set runs and is scored, what is kept, the drill
// table's own rules, the targets a player can choose, and the pages' buttons.
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <set>
#include <string>
#include <vector>
#include "controls.h"
#include "min_rpm.h"
#include "training_cue.h"
#include "training_launch.h"

using namespace Training;
using Phase=Run::Phase;using Verdict=Run::Verdict;

static constexpr Drill FLAT{14,"Level","",{{0,6},{5600,0},0,0},0};
static constexpr Drill SOFT{15,"Soft","",{{0,8},{4000,6000},0,0},0};
static constexpr Drill TILTED{13,"Tilted","",{{15,30},{0,0},0,0},0};
static constexpr Drill SAME{12,"Same","",{{0,0},{0,0},0,5},0};
static constexpr Drill STEADY{11,"Steady","",{{0,0},{0,0},10,0},0};
// A drill played as it is, in a set of `reps`.
static void open(Run &run,const Drill &d,unsigned reps=SET,float floor=0){run.setFloor(floor);run.open(d,d.target,reps,true);}

static void bands_and_stars() {
  static_assert(!Band{}.scored() && Band{0,6}.scored() && Band{70,0}.scored());
  static_assert(Band{}.mark(50)==Mark::Unscored);
  // Level: up to and including the limit.
  static_assert(Band{0,6}.mark(0)==Mark::Hit && Band{0,6}.mark(6)==Mark::Hit && Band{0,6}.mark(6.1f)==Mark::High);
  // No upper limit; a band; under a limit.
  static_assert(Band{5600,0}.mark(5599)==Mark::Low && Band{5600,0}.mark(5600)==Mark::Hit && Band{5600,0}.mark(65000)==Mark::Hit);
  static_assert(Band{15,30}.mark(14)==Mark::Low && Band{15,30}.mark(22)==Mark::Hit && Band{15,30}.mark(31)==Mark::High);
  // Every launch a hit, all but one, three in five; fewer is no star.
  static_assert(stars(5,5)==3 && stars(4,5)==2 && stars(3,5)==1 && stars(2,5)==0 && stars(0,5)==0);
  static_assert(stars(3,3)==3 && stars(2,3)==2 && stars(1,3)==0 && stars(0,0)==0 && stars(0,1)==0 && stars(1,1)==3);
  static_assert(stars(8,8)==3 && stars(7,8)==2 && stars(5,8)==1 && stars(4,8)==0);
}

static void a_set_is_marked_launch_by_launch() {
  Run run;assert(!run.active() && !run.reps() && run.launch({6000,true,2,3},0)==Verdict::Ignored);
  // Opened, it is armed: the next launch counts.
  open(run,FLAT);
  assert(run.active() && run.phase()==Phase::Ready && run.reps()==5 && run.ranked() && !run.count() && !run.finished() && !run.tick(99999));
  // A hit: level and hard enough.
  assert(run.launch({6000,true,5.9f,20},1000)==Verdict::Counted && run.phase()==Phase::Result);
  assert(run.count()==1 && run.last().hit() && run.last().tiltMark==Mark::Hit && run.last().powerMark==Mark::Hit && run.last().rpm==6000);
  assert(run.last().turnMark==Mark::Unscored && run.last().matchMark==Mark::Unscored && !*advice(run.last()));
  // The result gives way by itself, or to A, or to the next launch.
  assert(!run.tick(1000+Run::RESULT_MS-1) && run.phase()==Phase::Result);
  assert(run.tick(1000+Run::RESULT_MS) && run.phase()==Phase::Ready && !run.tick(99999));
  // Tilted too far: a miss, and the tilt is what to change first.
  assert(run.launch({5000,true,13,0},20000)==Verdict::Counted && !run.last().hit() && run.last().tiltMark==Mark::High);
  assert(run.last().powerMark==Mark::Low && !strcmp(advice(run.last()),"Tilt less"));
  // The next launch may come while the result is up.
  assert(run.launch({5500,true,3,0},20500)==Verdict::Counted && run.count()==3 && run.last().powerMark==Mark::Low);
  assert(!strcmp(advice(run.last()),"Pull harder"));
  run.advance();assert(run.phase()==Phase::Ready);
  // A pull whose tilt was not captured does not count either way.
  assert(run.launch({7000,false,0,0},30000)==Verdict::Unmeasured && run.count()==3 && run.notice()==Run::Notice::NoTilt && run.phase()==Phase::Ready);
  assert(run.launch({7000,true,1,0},31000)==Verdict::Counted && run.notice()==Run::Notice::None && run.count()==4 && !run.finished());
  assert(run.stars()==0);  // not until the set is whole
  assert(run.launch({7000,true,1,0},32000)==Verdict::Counted && run.finished() && run.phase()==Phase::Result);
  assert(run.hits()==3 && run.stars()==1 && run.bestRpm()==7000 && std::fabs(run.meanRpm()-6100)<0.01f);
  float tilt=0;assert(run.meanTilt(tilt) && std::fabs(tilt-(6.0f+13+3+1+1)/5)<0.001f);
  // The last result gives way to the summary, to A or by itself; the run
  // takes no more launches (Controls::State opens the next set for one).
  run.advance();assert(run.phase()==Phase::Summary && run.settled());
  assert(run.launch({7000,true,1,0},40000)==Verdict::Ignored && run.count()==5);
  // By itself, it takes no press for a moment: one meant for the result it replaced.
  open(run,FLAT);
  for(unsigned i=0;i<5;++i)run.launch({7000,true,1,0},50000);
  assert(run.finished() && run.stars()==3 && !run.tick(50000+Run::RESULT_MS-1) && run.phase()==Phase::Result && run.settled());
  const uint32_t up=50000+Run::RESULT_MS;
  assert(run.tick(up) && run.phase()==Phase::Summary && !run.settled());
  assert(!run.tick(up+Run::SETTLE_MS-1) && !run.settled() && !run.tick(up+Run::SETTLE_MS) && run.settled() && run.phase()==Phase::Summary);
  // Hours later it is still the summary.
  assert(!run.tick(up+7200000) && run.phase()==Phase::Summary);
  run.close();assert(!run.active() && run.reps()==0 && run.phase()==Phase::Ready);
  // Sets of other lengths, held to what a run can hold.
  open(run,FLAT,3);assert(run.reps()==3);open(run,FLAT,8);assert(run.reps()==8);
  open(run,FLAT,99);assert(run.reps()==MAX_REPS);open(run,FLAT,0);assert(run.reps()==1);
  // A set that is not ranked has hits and no stars.
  run.open(FLAT,FLAT.target,3,false);for(unsigned i=0;i<3;++i)run.launch({7000,true,1,0},0);
  assert(run.finished() && run.hits()==3 && !run.ranked() && run.stars()==0);
  // Nonsense RPMs are not launches.
  open(run,FLAT);
  assert(run.launch({0,true,1,0},0)==Verdict::Ignored && run.launch({NAN,true,1,0},0)==Verdict::Ignored && !run.count());
}

// The power is marked in RPM, on the very first launch and the same for every
// player, on the whole number its result shows.
static void power_is_a_plain_rpm() {
  Run run;open(run,SOFT);
  assert(run.launch({3900,true,2,0},0)==Verdict::Counted && run.last().powerMark==Mark::Low && !strcmp(advice(run.last()),"Pull harder"));
  assert(run.launch({6100,true,2,0},0)==Verdict::Counted && run.last().powerMark==Mark::High && !strcmp(advice(run.last()),"Pull softer"));
  assert(run.launch({4000,true,2,0},0)==Verdict::Counted && run.last().hit() && run.launch({6000,true,2,0},0)==Verdict::Counted && run.last().hit());
  open(run,SOFT);
  assert(run.launch({3999.4f,true,2,0},0)==Verdict::Counted && run.last().powerMark==Mark::Low);
  assert(run.launch({3999.6f,true,2,0},0)==Verdict::Counted && run.last().powerMark==Mark::Hit);
  assert(run.launch({6000.4f,true,2,0},0)==Verdict::Counted && run.last().powerMark==Mark::Hit);
  assert(run.launch({6000.6f,true,2,0},0)==Verdict::Counted && run.last().powerMark==Mark::High);
  // What was launched before does not move it: a hard pull, then the same soft one is still a hit.
  open(run,SOFT);run.launch({5000,true,2,0},0);assert(run.last().hit());run.launch({12000,true,2,0},0);
  run.launch({5000,true,2,0},0);assert(run.last().hit());
}

// Min RPM is over a drill's power target when a launch barely over it is
// already too hard: asked of the marking itself, over every Min RPM and every
// target a player can choose. At the target's very top nothing real is left to
// hit it: the stick times a turn in whole microseconds, and 9,231 is 6,499.8
// rpm, never recorded under a Min RPM of 6,500, while 9,230 is 6,500.5, a miss.
static void min_rpm_is_over_a_target_only_when_nothing_can_hit_it() {
  const auto marked=[](Run &run,float rpm){run.open(run.drill(),run.target(),SET,true);run.launch({rpm,true,2,0},0);return run.last().powerMark;};
  Run run;
  const Drill &soft=drill(2);assert(soft.target.power.max==6000);
  open(run,soft,SET,5500);assert(marked(run,5500)==Mark::Hit && !run.floored() && run.lowRpm()==5500);
  open(run,soft,SET,6000);assert(run.floored());
  open(run,soft,SET,6500);assert(marked(run,6500)==Mark::High && run.floored());
  Setup s;unsigned walked=0;
  do for(uint8_t steps=MinRpm::MIN_STEPS;steps<=MinRpm::MAX_STEPS;++steps) {
    const float floor=MinRpm::rpm(steps);
    bool reachable=false;run.setFloor(floor);
    for(float rpm=floor+50;rpm<=30000 && !reachable;rpm+=50){run.open(soft,s.target(soft),SET,true);run.launch({rpm,true,2,0},0);reachable=run.last().powerMark==Mark::Hit;}
    assert(run.floored()==!reachable);
    if(!run.floored())assert(float(run.lowRpm())>=floor && run.lowRpm()<run.target().power.max);
  } while(s.stepPower(soft,false),++walked,s.moved(soft));
  assert(walked>=5);
}

static void tilt_bands_turn_and_match() {
  Run run;open(run,TILTED,3);
  assert(run.launch({6000,true,10,0},0)==Verdict::Counted && run.last().tiltMark==Mark::Low && !strcmp(advice(run.last()),"Tilt more"));
  assert(run.launch({6000,true,35,0},0)==Verdict::Counted && run.last().tiltMark==Mark::High);
  assert(run.launch({6000,true,15,0},0)==Verdict::Counted && run.last().hit() && run.finished() && run.stars()==0);
  // The launcher's turn through the pull.
  open(run,STEADY,3);
  assert(run.launch({6000,false,0,0},0)==Verdict::Unmeasured);
  assert(run.launch({6000,true,40,10},0)==Verdict::Counted && run.last().hit() && run.last().tiltMark==Mark::Unscored);
  assert(run.launch({6000,true,2,10.5f},0)==Verdict::Counted && run.last().turnMark==Mark::High && !strcmp(advice(run.last()),"Hold it steadier"));
  // Each launch against the first; no motion is needed for it.
  open(run,SAME);
  assert(!SAME.target.needsMotion() && run.launch({6000,false,0,0},0)==Verdict::Counted && run.last().matchMark==Mark::Hit && !run.last().motion);
  assert(run.launch({6300,false,0,0},0)==Verdict::Counted && run.last().matchMark==Mark::Hit);
  // Marked on the whole percent the result shows: 5.02% off reads +5% and is a hit, 5.5% reads +6%.
  assert(run.launch({6301,false,0,0},0)==Verdict::Counted && run.last().matchMark==Mark::Hit && run.last().off==5);
  open(run,SAME);run.launch({6000,false,0,0},0);run.launch({6300,false,0,0},0);
  assert(run.launch({6330,false,0,0},0)==Verdict::Counted && run.last().matchMark==Mark::High && run.last().off==6 && !strcmp(advice(run.last()),"Pull softer"));
  assert(run.launch({5670,false,0,0},0)==Verdict::Counted && run.last().matchMark==Mark::Low && !strcmp(advice(run.last()),"Pull harder"));
  assert(run.launch({5700,false,0,0},0)==Verdict::Counted && run.last().hit() && run.hits()==3 && run.stars()==1);
  float tilt=0;assert(!run.meanTilt(tilt));
}

// A pull Min RPM hid is said, and a pull belongs to the drill it was made for.
static void what_does_not_count_is_said() {
  Run run;open(run,FLAT);
  run.launch({7000,true,1,0},0);
  // On the launch page, from a result too, and cleared by the next launch.
  run.underMin();assert(run.notice()==Run::Notice::UnderMin && run.phase()==Phase::Ready && run.count()==1);
  run.launch({7000,true,1,0},0);assert(run.notice()==Run::Notice::None && run.count()==2);
  while(!run.finished())run.launch({7000,true,1,0},0);
  run.underMin();assert(run.notice()==Run::Notice::None && run.phase()==Phase::Result);  // the set is over
  // The window: open while the page is up, from the pass its drill opened. A
  // pull is settled as it is accepted, by when it ended.
  Window w;const auto here=[&](uint64_t endUs){w.pull(endUs);return w.holds(w.drill);};
  assert(!w.holds(0) && !here(1) && !here(5000));
  w.track(false,0,1000);assert(!here(2000));
  w.track(true,1,3000);assert(here(3000) && here(9000) && !here(2999));
  w.track(true,1,8000);assert(w.sinceUs==3000 && here(3000));  // still the same opening
  // Another drill, or other targets: a pull made before is not for it.
  w.track(true,2,8500);assert(!w.holds(2) && !here(8400) && here(8500));
  // Away from the page: a pull made there still counts, a later one does not.
  w.track(false,2,9000);assert(w.holds(2) && here(8900) && here(9000) && !here(9001));
  w.track(false,2,9900);assert(here(9000) && !here(9500));
  // Back in the same set, however often: a pull made in it still counts, one
  // made away from it never does.
  assert(here(9000));w.track(true,2,12000);w.track(false,2,12100);w.track(true,2,12200);assert(w.holds(2));
  w.track(false,2,12300);assert(!here(12400));w.track(true,2,12500);assert(!w.holds(2) && !here(12400) && here(12500));
  // In another set by the time its motion is in: not that one's.
  assert(!w.holds(3));w.track(true,3,12600);assert(!w.holds(3));
}

// The record 0.22 and 1.0.0 wrote, and what they read: byte for byte, so the
// stars survive the update, and with them the power base survives a rollback.
static void progress_is_as_0_22_keeps_it() {
  // base 8424, Full power three stars in four sets, Reverse X dash one in one.
  uint8_t wrote[35]={1,0xe8,0x20};wrote[3]=3;wrote[3+9]=1;wrote[19]=4;wrote[19+9]=1;
  static_assert(Progress::IMAGE_BYTES==35 && Progress::VERSION==1 && Progress::SLOTS==16);
  Progress p;assert(Progress::decode(wrote,sizeof(wrote),p) && p.base==8424 && p.stars(0)==3 && p.sets[0]==4 && p.stars(9)==1 && p.sets[9]==1);
  uint8_t image[35];p.encode(image);assert(!std::memcmp(image,wrote,sizeof(wrote)));
  // A set played since leaves the base where it was.
  p.finish(1,2);p.encode(image);assert(image[1]==0xe8 && image[2]==0x20 && image[3+1]==2 && image[19+1]==1);
  Progress played;played.finish(4,1);played.join(p);assert(played.base==8424 && played.stars(0)==3 && played.stars(4)==1);
}

static void progress_is_kept_small_and_checked() {
  Progress p;assert(!p.base && !p.stars(0) && !p.stars(99));
  assert(p.finish(3,2) && p.stars(3)==2 && p.sets[3]==1);
  // A worse set counts as played and keeps the best.
  assert(p.finish(3,1) && p.stars(3)==2 && p.sets[3]==2);
  assert(p.finish(3,3) && p.stars(3)==3 && !p.finish(Progress::SLOTS,3));
  // More stars than there are is a set played, never a best.
  assert(p.finish(2,4) && p.stars(2)==0 && p.sets[2]==1);
  p.sets[5]=255;p.best[5]=3;assert(!p.finish(5,3) && p.sets[5]==255);
  p.base=6100;
  uint8_t image[Progress::IMAGE_BYTES];p.encode(image);
  Progress back;assert(Progress::decode(image,sizeof(image),back) && back==p);
  // Another version, another length, stars without a set, too many stars, a base no launch has: not read.
  Progress kept=back;
  uint8_t bad[Progress::IMAGE_BYTES];
  auto corrupt=[&](unsigned at,uint8_t value){std::memcpy(bad,image,sizeof(bad));bad[at]=value;return Progress::decode(bad,sizeof(bad),back);};
  assert(!corrupt(0,Progress::VERSION+1) && !corrupt(3+3,4) && !corrupt(3+Progress::SLOTS+3,0));
  std::memcpy(bad,image,sizeof(bad));bad[1]=0xe7;bad[2]=0x03;assert(!Progress::decode(bad,sizeof(bad),back));  // 999 rpm
  assert(!Progress::decode(image,sizeof(image)-1,back) && back==kept);
  Progress empty;empty.encode(image);assert(Progress::decode(image,sizeof(image),back) && back==empty);
}

// The table itself: ids are the saved records' slots, the cue is there and
// the targets can be met.
static void the_drill_table_keeps_its_rules() {
  std::set<unsigned> ids;std::set<std::string> names;unsigned owns=0;
  for(unsigned i=0;i<DRILL_COUNT;++i) {
    const Drill &d=drill(i);
    assert(d.id<Progress::SLOTS && ids.insert(d.id).second && names.insert(d.name).second);
    assert(*d.name && *d.cue && drillIndex(d.id)==i);
    const Target &t=d.target;
    assert(t.tilt.scored() || t.power.scored() || t.turn || t.match);
    if(t.tilt.max)assert(t.tilt.min<t.tilt.max && t.tilt.max<=60);
    if(t.power.max)assert(t.power.min<t.power.max);
    // A power is in the steps a player moves it by, and one the stick records at the Min RPM a new unit has.
    assert(t.power.min%Setup::RPM_STEP==0 && t.power.max%Setup::RPM_STEP==0 && t.power.max<=14000 && t.match<=20);
    assert(!t.power.scored() || float(t.power.min)>=MinRpm::rpm(MinRpm::DEFAULT_STEPS));
    owns+=bool(d.flags&OWN);
  }
  // The ids 0.22 saved stars under still name the same launches.
  static constexpr const char *WAS[]={"Full power","Flat launch","Soft launch","Same again","Tilt launch","X dash","Wind-up","Tungsten","Drop stall","Reverse X dash"};
  for(unsigned id=0;id<10;++id)assert(!strcmp(drill(drillIndex(id)).name,WAS[id]));
  // Training opens on Full power on a new unit, the hardest pull of them all; Soft launch ends where Flat launch begins.
  assert(Setup{}.last==drill(0).id && (drill(0).flags&FASTEST));
  for(unsigned i=1;i<DRILL_COUNT;++i)assert(drill(i).target.power.min<drill(0).target.power.min && !(drill(i).flags&FASTEST));
  assert(drill(2).target.power.max==drill(1).target.power.min);
  // The player's own is the last, and no set leads on to it.
  assert(owns==1 && (drill(DRILL_COUNT-1).flags&OWN));
  std::set<unsigned> walked;unsigned at=0;
  for(unsigned i=0;i+1<DRILL_COUNT;++i){walked.insert(at);at=nextDrill(at);}
  assert(at==0 && walked.size()==DRILL_COUNT-1 && !walked.count(DRILL_COUNT-1) && nextDrill(DRILL_COUNT-1)==0);
  // Out of range or unknown, the first: never a read past the table.
  assert(&drill(DRILL_COUNT)==&drill(0) && drillIndex(200)==0);
}

// What a player can set a drill to: every choice can be met, both ways round
// the same, the drill's own is among them, and only standard sets are ranked.
static void targets_are_chosen_from_what_makes_sense() {
  const Drill &full=drill(drillIndex(0)),&flat=drill(drillIndex(1)),&soft=drill(drillIndex(2)),&same=drill(drillIndex(3)),&steep=drill(drillIndex(7)),&own=drill(DRILL_COUNT-1);
  for(unsigned i=0;i<DRILL_COUNT;++i) {
    const Drill &d=drill(i);Setup s;assert(s.target(d)==d.target && !s.moved(d) && s.ranked(d)==!(d.flags&OWN));
    const auto walk=[&](auto step,auto read) {
      std::set<unsigned> seen;const Setup start=s;unsigned n=0;
      do {
        step(false);const Target t=s.target(d);++n;
        assert(seen.insert(read(t)).second && n<=26);
        // Never a launch nothing marks, and each band is one a launch can be in.
        assert(t.tilt.scored() || t.power.scored() || t.match);
        if(t.tilt.scored())assert(t.tilt.min==d.target.tilt.min && t.tilt.max>=t.tilt.min+2 && t.tilt.max<=60);
        if(t.power.scored())assert(t.power.min>=2000 && t.power.min%500==0 && std::max(t.power.min,t.power.max)<=14000 && (t.power.max?t.power.max-t.power.min:0)==(d.target.power.max?d.target.power.max-d.target.power.min:0));
        assert(s.moved(d)==!(t==d.target) && s.ranked(d)==(!s.moved(d) && !(d.flags&OWN)));
        // Back undoes it.
        const Setup now=s;step(true);step(false);assert(s==now);
      } while(!(s==start));
      return seen;
    };
    const auto tilts=walk([&](bool back){s.stepTilt(d,back);},[](const Target &t){return unsigned(t.tilt.max);});
    const auto powers=walk([&](bool back){s.stepPower(d,back);},[](const Target &t){return unsigned(t.power.min);});
    const auto matches=walk([&](bool back){s.stepMatch(d,back);},[](const Target &t){return unsigned(t.match);});
    assert((tilts.size()>=5)==d.target.tilt.scored() && (powers.size()>=5)==d.target.power.scored() && (matches.size()>=5)==(d.target.match>0));
    // Off is My drill's alone.
    assert(tilts.count(0)==(!d.target.tilt.scored() || &d==&own) && powers.count(0)==(!d.target.power.scored() || &d==&own));
  }
  // By example: tilt under 8 to under 10; a power of 6,000 to 6,500; the soft band moves whole.
  Setup s;s.stepTilt(flat,false);assert((s.target(flat).tilt==Band{0,10}));s.stepTilt(flat,true);s.stepTilt(flat,true);assert((s.target(flat).tilt==Band{0,5}));
  s.stepPower(flat,false);assert((s.target(flat).power==Band{6500,0}));
  s.stepPower(soft,false);assert((s.target(soft).power==Band{4500,6500}));
  s.stepTilt(steep,true);assert((s.target(steep).tilt==Band{20,40}));
  s.stepMatch(same,true);assert(s.target(same).match==5);
  // Each drill's own: moving one leaves the others.
  assert(!s.moved(full) && s.ranked(full) && !s.ranked(flat));
  // Never both off.
  Setup o;while(o.target(own).power.scored())o.stepPower(own,false);
  assert(o.target(own).tilt.scored());o.stepTilt(own,true);o.stepTilt(own,true);
  for(unsigned i=0;i<20;++i){o.stepTilt(own,false);assert(o.target(own).tilt.scored());}
  // Sets of 3, 5 and 8, for every drill; a short one is not ranked, a long one is.
  Setup n;n.stepLaunches(false);assert(n.launches==8 && n.ranked(flat) && n.changed(flat) && !n.moved(flat));
  n.stepLaunches(false);assert(n.launches==3 && !n.ranked(flat));n.stepLaunches(true);assert(n.launches==8);
  // Reset: the drill as it came, in a standard set; the other drills keep theirs.
  s.stepLaunches(false);s.reset(flat);assert(!s.changed(flat) && s.launches==SET && s.moved(soft));
}

static void the_setup_is_kept_whole_and_checked() {
  const Drill &flat=drill(1),&soft=drill(2),&own=drill(DRILL_COUNT-1);
  Setup s;s.last=own.id;s.stepLaunches(false);s.stepTilt(flat,false);s.stepPower(soft,true);s.stepTilt(own,true);s.stepTilt(own,true);
  uint8_t image[Setup::IMAGE_BYTES];s.encode(image);
  Setup back;assert(Setup::decode(image,sizeof(image),back) && back==s);
  // Every choice a player can make comes back as it was.
  for(unsigned i=0;i<DRILL_COUNT;++i) {
    Setup w;for(unsigned n=0;n<200;++n) {
      const Drill &d=drill(i);
      if(n%3==0)w.stepTilt(d,false);else if(n%3==1)w.stepPower(d,n&1);else w.stepMatch(d,false);
      w.encode(image);assert(Setup::decode(image,sizeof(image),back) && back==w);
    }
  }
  s.encode(image);
  // Another version or length is not read, and leaves what was there.
  back=s;uint8_t bad[Setup::IMAGE_BYTES];std::memcpy(bad,image,sizeof(bad));bad[0]=Setup::VERSION+1;
  assert(!Setup::decode(bad,sizeof(bad),back) && !Setup::decode(image,sizeof(image)-1,back) && back==s);
  // 1.0.0 kept a power as 30 to 100 percent: every one reads as the drill's own
  // here, and every step of this one's is none of those (test_training_compat
  // reads each with 1.0.0's own code).
  for(unsigned percent=30;percent<=100;percent+=5) {
    uint8_t was[Setup::IMAGE_BYTES]={1,2,3};was[3+flat.id]=5;was[3+Setup::SLOTS+flat.id]=was[3+Setup::SLOTS+soft.id]=uint8_t(percent);was[3+2*Setup::SLOTS+3]=10;
    Setup r;assert(Setup::decode(was,sizeof(was),r));
    assert(r.last==2 && r.launches==3 && r.target(flat).tilt.max==5 && r.target(flat).power==flat.target.power && !r.moved(soft) && r.target(drill(3)).match==10);
  }
  {Setup w;do {w.stepPower(own,false);w.encode(bad);const uint8_t kept=bad[3+Setup::SLOTS+own.id];assert(bad[0]==1 && (kept<30 || kept==Setup::OFF));} while(w.moved(own));}
  // A choice this firmware does not offer is the drill's own; the rest is kept.
  auto with=[&](unsigned at,uint8_t value){std::memcpy(bad,image,sizeof(bad));bad[at]=value;Setup r;assert(Setup::decode(bad,sizeof(bad),r));return r;};
  assert(with(1,200).last==0 && with(2,0).launches==SET && with(2,4).launches==SET);
  const unsigned tilt=3,power=3+Setup::SLOTS,match=3+2*Setup::SLOTS;
  assert(!with(tilt+flat.id,7).moved(flat) && with(tilt+flat.id,7).moved(soft) && !with(tilt+flat.id,60).moved(flat) && !with(tilt+flat.id,Setup::OFF).moved(flat));
  assert(!with(power+soft.id,25).moved(soft) && with(power+soft.id,24).moved(soft) && !with(match+flat.id,5).match[flat.id]);
  // My drill with both off would mark nothing: its power comes back.
  {std::memcpy(bad,image,sizeof(bad));bad[tilt+own.id]=bad[power+own.id]=Setup::OFF;Setup r;assert(Setup::decode(bad,sizeof(bad),r));
   assert(!r.target(own).tilt.scored() && r.target(own).power.scored());}
  // A later release's drill keeps its choices through this one.
  assert(DRILL_COUNT<Setup::SLOTS);
  {const Setup later=with(tilt+DRILL_COUNT,42);assert(later.tilt[DRILL_COUNT]==42);uint8_t again[Setup::IMAGE_BYTES];later.encode(again);assert(again[tilt+DRILL_COUNT]==42);}
}

// A setup kept from before turns up after the player chose something on one of
// its own: what they chose is theirs, also where it is what the drills come
// with, and the rest is as it was kept.
static void choices_go_over_the_setup_kept_from_before() {
  const Drill &full=drill(drillIndex(0)),&flat=drill(drillIndex(1)),&soft=drill(drillIndex(2)),&same=drill(drillIndex(3));
  Setup kept;kept.open(soft);kept.stepLaunches(true);kept.stepTilt(flat,false);kept.stepPower(flat,false);kept.stepPower(soft,false);kept.stepMatch(same,false);
  {Setup s;s.join(kept);assert(s==kept);}  // nothing chosen
  {Setup s;s.open(full);s.join(kept);assert(s.last==full.id && s.launches==3 && s.tilt[flat.id]==kept.tilt[flat.id]);}
  {Setup s;s.stepLaunches(false);s.stepLaunches(true);assert(s==Setup{});s.join(kept);assert(s.launches==SET && s.last==soft.id);}
  {Setup s;s.stepTilt(flat,false);s.stepTilt(flat,true);s.join(kept);assert(!s.tilt[flat.id] && s.power[flat.id]==kept.power[flat.id] && s.power[soft.id]==kept.power[soft.id]);}
  {Setup s;s.stepPower(soft,true);s.stepPower(soft,false);s.stepMatch(same,true);s.stepMatch(same,false);s.join(kept);assert(!s.moved(soft) && !s.moved(same) && s.moved(flat));}
  {Setup s;s.reset(flat);s.join(kept);assert(!s.changed(flat) && s.moved(soft) && s.last==soft.id);}
  // Joined with a set open: the drill on the page is still the one Training is on.
  Controls::State c;c.openDrill(0);c.training.join(kept);assert(c.drillAt()==0 && &c.run.drill()==&full && c.training.launches==3);
}

static Launch meets(const Run &run) {
  const Target &t=run.target();
  return {float(t.power.min?t.power.min:5000)+400,true,float(t.tilt.min)+1,1};
}
static void the_pages_and_their_buttons() {
  using namespace Controls;using Row=State::TargetRow;
  State s;s.page=Page::Menu;s.menu=TRAINING_ROW;
  // A on the Menu's row is the last press: the drill is open and armed.
  assert(s.tapA()==Effect::None && s.page==Page::Training && !s.autoRecap() && !showsCornerBattery(s.page));
  assert(s.run.active() && &s.run.drill()==&drill(0) && s.run.phase()==Phase::Ready && s.drillsOpened==1);
  assert(s.trainingLaunch(meets(s.run),0)==Verdict::Counted && s.run.count()==1 && s.run.phase()==Phase::Result);
  // Hold A does nothing here; A on a result goes on; hold B leaves for the Menu.
  assert(s.holdA()==Effect::None && s.page==Page::Training && s.run.phase()==Phase::Result);
  s.tapA();assert(s.run.phase()==Phase::Ready && s.run.count()==1);
  s.holdB();assert(s.page==Page::Menu && s.menu==TRAINING_ROW && !s.run.active());
  s.holdB();assert(s.page==Page::Main);
  // B: the drills, on the open one. B walks them round, A opens one, armed.
  s.page=Page::Menu;s.tapA();s.trainingLaunch(meets(s.run),0);
  s.tapB();assert(s.page==Page::Drills && s.drillRow==0 && showsCornerBattery(s.page));
  for(unsigned i=0;i<DRILL_COUNT;++i)s.tapB();
  assert(s.drillRow==0);
  // The open drill again, or hold B: back to its set, launches kept.
  s.tapA();assert(s.page==Page::Training && s.run.count()==1);
  s.tapB();s.tapB();s.holdB();assert(s.page==Page::Training && s.run.count()==1 && &s.run.drill()==&drill(0));
  const unsigned opened=s.drillsOpened;
  s.tapB();assert(s.drillRow==0);s.tapB();s.tapA();
  assert(s.page==Page::Training && &s.run.drill()==&drill(1) && s.run.phase()==Phase::Ready && !s.run.count() && s.training.last==1 && s.drillsOpened==opened+1);
  // Training opens on it from now on.
  s.holdB();s.tapA();assert(&s.run.drill()==&drill(1));
  s.tapB();assert(s.drillRow==1);s.holdB();

  // A finished set: A goes on to the next drill, a launch starts the set
  // again by itself, under Min RPM as it is now.
  while(!s.run.finished())s.trainingLaunch(meets(s.run),0);
  s.tapA();assert(s.run.phase()==Phase::Summary && s.run.stars()==3);
  s.run.setFloor(3000);const unsigned before=s.drillsOpened;
  assert(s.trainingLaunch({6000,true,1,0},0)==Verdict::Counted && s.run.count()==1 && s.run.floor()==3000);
  assert(s.drillsOpened==before);  // the same drill: a launch already on its way is still for it
  s.run.setFloor(0);
  while(!s.run.finished())s.trainingLaunch({6000,true,1,0},0);
  // From the last result too, before the summary is up.
  assert(s.run.phase()==Phase::Result && s.trainingLaunch(meets(s.run),0)==Verdict::Counted && s.run.count()==1);
  while(!s.run.finished())s.trainingLaunch(meets(s.run),0);
  s.run.advance();
  // A pull Min RPM hid is said there as well, on the next set's page.
  s.trainingUnderMin();assert(s.run.phase()==Phase::Ready && !s.run.count() && s.run.notice()==Run::Notice::UnderMin);
  while(!s.run.finished())s.trainingLaunch(meets(s.run),0);
  // A summary that came up by itself does not take the press meant for the result.
  s.run.tick(Run::RESULT_MS);assert(s.run.phase()==Phase::Summary);
  s.tapA();assert(&s.run.drill()==&drill(1) && s.run.phase()==Phase::Summary);
  s.run.tick(Run::RESULT_MS+Run::SETTLE_MS);
  s.tapA();assert(s.page==Page::Training && &s.run.drill()==&drill(2) && s.run.phase()==Phase::Ready && !s.run.count() && s.training.last==2);
  // The finished drill picked from the list is a new set of it.
  while(!s.run.finished())s.trainingLaunch(meets(s.run),0);
  s.tapB();assert(s.page==Page::Drills && s.drillRow==2);s.holdB();assert(s.page==Page::Training && s.run.finished());
  s.tapB();s.tapA();assert(s.page==Page::Training && !s.run.count() && &s.run.drill()==&drill(2));

  // A: the targets. B walks the rows, A is the next value, hold A the one before.
  s.openDrill(1);s.trainingLaunch(meets(s.run),0);s.tapA();
  s.tapA();assert(s.page==Page::Targets && s.targetRow==0 && showsCornerBattery(s.page) && !s.autoRecap());
  Row rows[State::TARGET_ROWS];
  assert(s.targetRows(rows)==4 && rows[0]==Row::Tilt && rows[1]==Row::Power && rows[2]==Row::Launches && rows[3]==Row::Done);
  for(unsigned i=0;i<4;++i)s.tapB();
  assert(s.targetRow==0);
  // Looked at and left as they were: the open set goes on.
  s.holdB();assert(s.page==Page::Training && s.run.count()==1);
  s.tapA();s.tapA();s.holdA();for(unsigned i=0;i<3;++i)s.tapB();
  assert(s.targetRow==3);s.holdA();assert(s.page==Page::Targets);  // hold A is not Done
  s.tapA();assert(s.page==Page::Training && s.run.count()==1);
  // Three presses move a target: a new set, against it, and no stars to win.
  const unsigned sets=s.drillsOpened;
  s.tapA();s.tapA();s.holdB();
  assert(s.page==Page::Training && (s.run.target().tilt==Band{0,10}) && !s.run.count() && !s.run.ranked() && s.drillsOpened==sets+1);
  // Reset shows once something moved; with it gone the cursor is on Done.
  s.tapA();assert(s.targetRows(rows)==5 && rows[3]==Row::Reset && rows[4]==Row::Done);
  for(unsigned i=0;i<3;++i)s.tapB();
  s.tapA();assert(s.page==Page::Targets && s.targetRows(rows)==4 && rows[s.targetRow]==Row::Done);
  s.tapA();assert(s.page==Page::Training && s.run.ranked() && s.run.target()==drill(1).target);
  // The launches a set are every drill's.
  s.tapA();s.tapB();s.tapB();s.holdA();s.holdB();assert(s.run.reps()==3 && !s.run.ranked());
  s.openDrill(5);assert(s.run.reps()==3);s.training.launches=SET;
  // A drill that matches its first launch has that row alone.
  s.openDrill(3);s.tapA();assert(s.targetRows(rows)==3 && rows[0]==Row::Match);
  // The most rows there can be fit the page's list.
  for(unsigned i=0;i<DRILL_COUNT;++i){s.openDrill(i);s.training.launches=3;assert(s.targetRows(rows)<=State::TARGET_ROWS);}
}

// A captured pull as Training reads it: the tilt at the end of the pull and
// the launcher's turn from the first captured pose to that end.
static void a_pull_is_measured_from_its_trace() {
  LaunchMotion::Trace t;
  // No capture: the RPM alone.
  auto none=measure(t,6400);assert(none.rpm==6400 && !none.motion && !none.tilt && !none.turn);
  t.quality=LaunchMotion::Quality::Valid;t.fused=true;t.rpm=6400;t.durationMs=80;t.count=48;t.gravity[2]=1;
  // Half a second level and still, then a steady roll of 20 degrees through the 80 ms pull, then still.
  for(unsigned i=0;i<t.count;++i) {
    auto &p=t.points[i];p.ms=int16_t(i<12?-500+int(500*i/12):i<36?int(80*(i-12)/23):80+int(150*(i-35)/12));
    const float degrees=p.ms<=0?0:p.ms>=80?20:20.0f*p.ms/80,half=degrees/LaunchMotion::DEG/2;
    p.q[0]=int16_t(std::lround(std::cos(half)*16384));p.q[1]=int16_t(std::lround(std::sin(half)*16384));p.q[2]=p.q[3]=0;
  }
  LaunchMotion::recordLevels(t);
  assert(t.valid() && t.endLevel.valid());
  const auto launch=measure(t,6400);
  assert(launch.motion && launch.rpm==6400 && std::fabs(launch.tilt-20)<0.2f && std::fabs(launch.turn-20)<0.2f);
  // A level, still pull.
  for(unsigned i=0;i<t.count;++i){t.points[i].q[0]=16384;t.points[i].q[1]=0;}
  LaunchMotion::recordLevels(t);
  const auto still=measure(t,6400);assert(still.motion && still.tilt<0.1f && still.turn<0.1f);
  // Held tilted 25 degrees throughout: tilted, but no turn.
  for(unsigned i=0;i<t.count;++i) {
    const float half=25/LaunchMotion::DEG/2;
    t.points[i].q[0]=int16_t(std::lround(std::cos(half)*16384));t.points[i].q[2]=int16_t(std::lround(std::sin(half)*16384));
  }
  LaunchMotion::recordLevels(t);
  const auto held=measure(t,6400);assert(held.motion && std::fabs(held.tilt-25)<0.2f && held.turn<0.2f);
  // A trace that is not fused, or not valid, gives no motion.
  t.fused=false;assert(!measure(t,6400).motion);
  t.fused=true;t.quality=LaunchMotion::Quality::Gap;assert(!measure(t,6400).motion);
}

// A hit rises and a miss falls, a fifth of a second each: over inside the
// rearm second, no louder than an effect's sound, and without a click.
static void the_two_sounds_are_short_and_clean() {
  for(bool hit:{false,true}) {
    std::vector<int16_t> clip(TrainingCue::samples(hit)+2,1234);
    TrainingCue::render(hit,clip.data()+1);
    assert(clip.front()==1234 && clip.back()==1234);  // exactly its length
    clip.erase(clip.begin());clip.pop_back();
    assert(TrainingCue::milliseconds(hit)==200 && clip.size()==3200 && clip[0]==0 && std::abs(clip.back())<40);
    int peak=0;for(int16_t v:clip)peak=std::max(peak,std::abs(v));
    assert(peak>14000 && peak<=19661);
    // One note dies away to nothing before the next begins from nothing.
    assert(std::abs(clip[1118])<40 && std::abs(clip[1119])<40 && clip[1120]==0);
    // The pitch of each note, by its upward zero crossings.
    const auto hz=[&](size_t from,size_t to){unsigned up=0;for(size_t i=from+1;i<to;++i)up+=clip[i-1]<0 && clip[i]>=0;return float(up)*16000/float(to-from);};
    const float first=hz(0,1120),second=hz(1120,3200);
    assert(hit?second>first*1.3f:second<first*0.75f);
  }
}

int main() {
  the_two_sounds_are_short_and_clean();
  bands_and_stars();
  a_set_is_marked_launch_by_launch();
  power_is_a_plain_rpm();
  min_rpm_is_over_a_target_only_when_nothing_can_hit_it();
  tilt_bands_turn_and_match();
  what_does_not_count_is_said();
  progress_is_as_0_22_keeps_it();
  progress_is_kept_small_and_checked();
  the_drill_table_keeps_its_rules();
  targets_are_chosen_from_what_makes_sense();
  the_setup_is_kept_whole_and_checked();
  choices_go_over_the_setup_kept_from_before();
  the_pages_and_their_buttons();
  a_pull_is_measured_from_its_trace();
  std::cout<<"PASS: Training marks each launch on tilt, power, turn and match, runs a set to its stars, keeps the best, "
             "holds its drill table and the player's targets to their rules, and its pages are armed and follow A, B and the holds\n";
}

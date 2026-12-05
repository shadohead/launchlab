// Training (training.h, training_drills.h, controls.h): how a launch is
// marked, how a set runs and is scored, what is kept, the drill table's own
// rules, and the pages' buttons.
#include <cassert>
#include <cmath>
#include <cstring>
#include <iostream>
#include <set>
#include <string>
#include "controls.h"
#include "training_launch.h"

using namespace Training;
using Phase=Run::Phase;using Verdict=Run::Verdict;

static constexpr Drill FLAT{14,"Level","",{"","",""},"",{{0,6},{70,0},0,0},5,0};
static constexpr Drill SOFT{15,"Soft","",{"","",""},"",{{0,8},{40,60},0,0},5,0};
static constexpr Drill TILTED{13,"Tilted","",{"","",""},"",{{15,30},{0,0},0,0},3,0};
static constexpr Drill SAME{12,"Same","",{"","",""},"",{{0,0},{0,0},0,5},5,0};
static constexpr Drill STEADY{11,"Steady","",{"","",""},"",{{0,0},{0,0},10,0},3,0};
static constexpr Drill POWER{10,"Power","",{"","",""},"",{{0,10},{90,0},0,0},3,SETS_BASE};

static void bands_and_stars() {
  static_assert(!Band{}.scored() && Band{0,6}.scored() && Band{70,0}.scored());
  static_assert(Band{}.mark(50)==Mark::Unscored);
  // Level: up to and including the limit.
  static_assert(Band{0,6}.mark(0)==Mark::Hit && Band{0,6}.mark(6)==Mark::Hit && Band{0,6}.mark(6.1f)==Mark::High);
  // No upper limit; a band; under a limit.
  static_assert(Band{70,0}.mark(69.9f)==Mark::Low && Band{70,0}.mark(70)==Mark::Hit && Band{70,0}.mark(400)==Mark::Hit);
  static_assert(Band{15,30}.mark(14)==Mark::Low && Band{15,30}.mark(22)==Mark::Hit && Band{15,30}.mark(31)==Mark::High);
  // Every launch a hit, all but one, three in five; fewer is no star.
  static_assert(stars(5,5)==3 && stars(4,5)==2 && stars(3,5)==1 && stars(2,5)==0 && stars(0,5)==0);
  static_assert(stars(3,3)==3 && stars(2,3)==2 && stars(1,3)==0 && stars(0,0)==0 && stars(0,1)==0 && stars(1,1)==3);
  static_assert(stars(8,8)==3 && stars(7,8)==2 && stars(5,8)==1 && stars(4,8)==0);
  assert(percent(4200,8400)==50.0f && percent(4200,0)==0 && rpmAt(70,8400)==5900 && rpmAt(100,8449)==8400);
}

static void a_set_is_marked_launch_by_launch() {
  Run run;assert(!run.active() && run.launch({6000,true,2,3},0)==Verdict::Ignored);
  run.open(FLAT,8000);
  assert(run.active() && run.phase()==Phase::Brief && run.page()==0 && run.reps()==5 && run.base()==8000);
  // The explanation's pages wrap; a launch made while reading is not the drill's.
  run.nextPage();run.nextPage();assert(run.page()==2);run.nextPage();assert(run.page()==0);
  assert(run.launch({6000,true,2,3},0)==Verdict::Ignored && !run.count());
  run.begin();assert(run.phase()==Phase::Ready && !run.count() && !run.finished());
  // A hit: level and hard enough.
  assert(run.launch({6000,true,5.9f,20},1000)==Verdict::Counted && run.phase()==Phase::Result);
  assert(run.count()==1 && run.last().hit() && run.last().tiltMark==Mark::Hit && run.last().powerMark==Mark::Hit && run.last().power==75.0f);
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
  // The last result gives way to the summary, which takes no more launches.
  run.advance();assert(run.phase()==Phase::Summary);
  assert(run.launch({7000,true,1,0},40000)==Verdict::Ignored && run.count()==5);
  // B on the summary: the set again, from nothing.
  run.begin();assert(run.phase()==Phase::Ready && !run.count() && !run.hits() && !run.finished());
  // The set's last result waits for A: a press meant for it never lands on the summary.
  for(unsigned i=0;i<5;++i)run.launch({7000,true,1,0},50000+i);
  assert(run.finished() && run.stars()==3 && !run.launching() && !run.tick(50004+10*Run::RESULT_MS) && run.phase()==Phase::Result);
  run.advance();assert(run.phase()==Phase::Summary);
  run.close();assert(!run.active() && run.reps()==0);
  // Nonsense RPMs are not launches.
  run.open(FLAT,8000);run.begin();
  assert(run.launch({0,true,1,0},0)==Verdict::Ignored && run.launch({NAN,true,1,0},0)==Verdict::Ignored && !run.count());
}

static void power_needs_a_base() {
  Run run;run.open(SOFT,0);run.begin();
  // No base yet: the tilt alone is marked.
  assert(run.launch({9000,true,2,0},0)==Verdict::Counted && run.last().powerMark==Mark::Unscored && run.last().hit());
  run.open(SOFT,10000);run.begin();
  assert(run.launch({3900,true,2,0},0)==Verdict::Counted && run.last().powerMark==Mark::Low && !strcmp(advice(run.last()),"Pull harder"));
  assert(run.launch({6100,true,2,0},0)==Verdict::Counted && run.last().powerMark==Mark::High && !strcmp(advice(run.last()),"Pull softer"));
  assert(run.launch({4000,true,2,0},0)==Verdict::Counted && run.last().hit() && run.launch({6000,true,2,0},0)==Verdict::Counted && run.last().hit());
  // A base that is no number is no base.
  run.open(SOFT,NAN);assert(run.base()==0);run.open(SOFT,-5);assert(run.base()==0);
}

static void tilt_bands_turn_and_match() {
  Run run;run.open(TILTED,8000);run.begin();
  assert(run.launch({6000,true,10,0},0)==Verdict::Counted && run.last().tiltMark==Mark::Low && !strcmp(advice(run.last()),"Tilt more"));
  assert(run.launch({6000,true,35,0},0)==Verdict::Counted && run.last().tiltMark==Mark::High);
  assert(run.launch({6000,true,15,0},0)==Verdict::Counted && run.last().hit() && run.finished() && run.stars()==0);
  // The launcher's turn through the pull.
  run.open(STEADY,8000);run.begin();
  assert(run.launch({6000,false,0,0},0)==Verdict::Unmeasured);
  assert(run.launch({6000,true,40,10},0)==Verdict::Counted && run.last().hit() && run.last().tiltMark==Mark::Unscored);
  assert(run.launch({6000,true,2,10.5f},0)==Verdict::Counted && run.last().turnMark==Mark::High && !strcmp(advice(run.last()),"Hold it steadier"));
  // Each launch against the first; no motion is needed for it.
  run.open(SAME,0);run.begin();
  assert(!SAME.target.needsMotion() && run.launch({6000,false,0,0},0)==Verdict::Counted && run.last().matchMark==Mark::Hit && !run.last().motion);
  assert(run.launch({6300,false,0,0},0)==Verdict::Counted && run.last().matchMark==Mark::Hit);
  // Marked on the whole percent the result shows: 5.02% off reads +5% and is a hit, 5.5% reads +6%.
  assert(run.launch({6301,false,0,0},0)==Verdict::Counted && run.last().matchMark==Mark::Hit && run.last().off==5);
  run.open(SAME,0);run.begin();run.launch({6000,false,0,0},0);run.launch({6300,false,0,0},0);
  assert(run.launch({6330,false,0,0},0)==Verdict::Counted && run.last().matchMark==Mark::High && run.last().off==6 && !strcmp(advice(run.last()),"Pull softer"));
  assert(run.launch({5670,false,0,0},0)==Verdict::Counted && run.last().matchMark==Mark::Low && !strcmp(advice(run.last()),"Pull harder"));
  assert(run.launch({5700,false,0,0},0)==Verdict::Counted && run.last().hit() && run.hits()==3 && run.stars()==1);
  float tilt=0;assert(!run.meanTilt(tilt));
}

// A on the launch page shows how again without losing the set; a pull Min
// RPM hid is said; a pull belongs to a set only if it ended after the set opened.
static void a_set_survives_a_look_at_the_explanation() {
  Run run;run.open(FLAT,8000);
  assert(!run.launching() && !run.paused());
  run.review();assert(run.phase()==Phase::Brief && run.page()==0);  // only from the launch page
  run.begin();assert(run.launching());
  run.launch({7000,true,1,0},0);run.launch({7000,true,20,0},0);run.advance();
  run.review();
  assert(run.phase()==Phase::Brief && run.page()==1 && run.paused() && !run.launching() && run.count()==2);
  // A launch made while reading is not the set's; the pages still turn.
  assert(run.launch({7000,true,1,0},0)==Verdict::Ignored);run.nextPage();assert(run.page()==2 && run.paused());
  run.resume();assert(run.phase()==Phase::Ready && run.count()==2 && run.hits()==1 && run.launching());
  // Not from a result (A there is Next), and not once the set is whole.
  run.launch({7000,true,1,0},0);run.review();assert(run.phase()==Phase::Result);
  run.resume();assert(run.phase()==Phase::Result);
  // Under Min RPM: said on the launch page, from a result too, and cleared by the next launch.
  run.underMin();assert(run.notice()==Run::Notice::UnderMin && run.phase()==Phase::Ready && run.count()==3);
  run.launch({7000,true,1,0},0);assert(run.notice()==Run::Notice::None);
  run.launch({7000,true,1,0},0);assert(run.finished());
  run.underMin();assert(run.notice()==Run::Notice::None && run.phase()==Phase::Result);  // the set is over
  run.review();run.resume();assert(run.phase()==Phase::Result && !run.paused());
  // The window: open from the pass the set starts taking launches.
  Window w;assert(!w.holds(0) && !w.holds(5000));
  w.track(false,1000);assert(!w.holds(2000));
  w.track(true,3000);assert(w.holds(3000) && w.holds(9000) && !w.holds(2999));
  w.track(true,8000);assert(w.sinceUs==3000 && w.holds(3000));  // still the same opening
  w.track(false,9000);assert(!w.holds(9500));
  w.track(true,12000);assert(!w.holds(11000) && w.holds(12000));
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
  assert(p.setBase(8423.6f) && p.base==8424 && !p.setBase(8424) && !p.setBase(999) && !p.setBase(NAN) && !p.setBase(70000) && p.base==8424);
  // A lower base replaces a higher one: the player can set it again.
  assert(p.setBase(6100) && p.base==6100);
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

// The table itself: ids are the saved record's slots, the text is there, the
// targets can be met and every drill is in a playlist.
static void the_drill_table_keeps_its_rules() {
  std::set<unsigned> ids;std::set<std::string> names;unsigned bases=0;
  for(unsigned i=0;i<DRILL_COUNT;++i) {
    const Drill &d=drill(i);
    assert(d.id<Progress::SLOTS && ids.insert(d.id).second && names.insert(d.name).second);
    assert(*d.name && *d.what && d.watch);
    for(const char *step:d.steps)assert(step && *step);
    assert(d.reps>=3 && d.reps<=MAX_REPS);
    const Target &t=d.target;
    assert(t.tilt.scored() || t.power.scored() || t.turn || t.match);
    if(t.tilt.max)assert(t.tilt.min<t.tilt.max && t.tilt.max<=60);
    if(t.power.max)assert(t.power.min<t.power.max);
    assert(t.power.min<=100 && t.power.max<=100 && t.match<=20);
    bases+=bool(d.flags&SETS_BASE);
  }
  // One drill sets the power base, and it opens the first playlist: every
  // drill that marks the power comes after it.
  assert(bases==1 && (drill(playlist(0).drills[0]).flags&SETS_BASE));
  std::set<unsigned> listed;
  assert(PLAYLISTS>=1 && PLAYLISTS<=4);
  for(unsigned l=0;l<PLAYLISTS;++l) {
    const Playlist &list=playlist(l);
    assert(*list.name && list.count>=1 && list.count<=sizeof(list.drills));
    for(unsigned i=0;i<list.count;++i){assert(list.drills[i]<DRILL_COUNT);listed.insert(list.drills[i]);}
  }
  assert(listed.size()==DRILL_COUNT);
  // Out of range, the first of each: never a read past the table.
  assert(&drill(DRILL_COUNT)==&drill(0) && &playlist(PLAYLISTS)==&playlist(0));
}

static void the_pages_and_their_buttons() {
  using namespace Controls;
  State s;s.page=Page::Menu;s.menu=TRAINING_ROW;s.trainingBase=8000;
  assert(s.tapA()==Effect::None && s.page==Page::Training && s.playlist==0 && !s.autoRecap());
  // B walks the playlists and Back, wrapping; A on Back and hold B leave for the Menu.
  for(unsigned i=0;i<PLAYLISTS;++i)s.tapB();
  assert(s.playlist==PLAYLISTS);s.tapA();assert(s.page==Page::Menu && s.menu==TRAINING_ROW);
  s.tapA();assert(s.page==Page::Training && s.playlist==0);
  s.tapB();s.holdB();assert(s.page==Page::Menu);
  s.tapA();s.tapA();assert(s.page==Page::Drills && s.drillRow==0 && s.drillRows()==unsigned(playlist(0).count)+1);
  for(unsigned i=0;i<s.drillRows();++i)s.tapB();
  assert(s.drillRow==0);
  for(unsigned i=0;i<playlist(0).count;++i)s.tapB();
  s.tapA();assert(s.page==Page::Training);s.tapA();assert(s.page==Page::Drills && s.drillRow==0);
  s.holdB();assert(s.page==Page::Training);s.tapA();
  // A opens the drill on its explanation; B turns its pages; A starts the set.
  s.tapA();assert(s.page==Page::Drill && s.run.active() && &s.run.drill()==&drill(playlist(0).drills[0]) && s.run.phase()==Phase::Brief && s.run.base()==8000);
  assert(!s.autoRecap() && !showsCornerBattery(s.page));
  s.tapB();assert(s.run.page()==1);s.tapA();assert(s.run.phase()==Phase::Ready);
  // Neither B nor hold A does anything while launching; A shows how again.
  assert(s.tapB()==Effect::None && s.holdA()==Effect::None && s.page==Page::Drill && s.run.phase()==Phase::Ready);
  s.tapA();assert(s.run.phase()==Phase::Brief && s.run.page()==1 && !s.run.paused());s.tapA();assert(s.run.phase()==Phase::Ready);
  const Target &t=s.run.drill().target;
  const Launch good{8000*float(t.power.min?t.power.min+5:60)/100,true,float(t.tilt.min)+1,1};
  assert(s.run.launch(good,0)==Verdict::Counted && s.run.phase()==Phase::Result);
  // A on a result goes on; B waits.
  s.tapB();assert(s.run.phase()==Phase::Result);s.tapA();assert(s.run.phase()==Phase::Ready && s.run.count()==1);
  // A on the launch page mid-set: how again, on its page, the launch kept; A returns to the set.
  s.tapA();assert(s.run.phase()==Phase::Brief && s.run.page()==1 && s.run.count()==1);
  s.tapB();assert(s.run.page()==2);s.tapA();assert(s.run.phase()==Phase::Ready && s.run.count()==1);
  while(!s.run.finished())s.run.launch(good,0);
  s.tapA();assert(s.run.phase()==Phase::Summary);
  // B: the set again, against the base and Min RPM as they are now. A: the playlist's next drill, on its explanation.
  s.trainingBase=7000;s.trainingFloor=3000;
  s.tapB();assert(s.run.phase()==Phase::Ready && !s.run.count() && s.run.base()==7000 && s.run.floor()==3000);
  s.trainingBase=8000;
  while(!s.run.finished())s.run.launch(good,0);
  s.run.advance();
  if(playlist(0).count>1) {
    s.tapA();assert(s.page==Page::Drill && s.drillRow==1 && &s.run.drill()==&drill(playlist(0).drills[1]) && s.run.phase()==Phase::Brief);
  }
  // After the playlist's last drill, A goes back to its list, on Back.
  s.drillRow=uint8_t(playlist(0).count-1);s.openDrill();s.tapA();
  while(!s.run.finished())s.run.launch({8000,true,float(s.run.drill().target.tilt.min),0},0);
  s.run.advance();assert(s.run.phase()==Phase::Summary);
  s.tapA();assert(s.page==Page::Drills && s.drillRow==playlist(0).count && !s.run.active());
  // Hold B from anywhere in a drill closes it and returns to the list.
  s.drillRow=0;s.tapA();s.tapA();assert(s.run.phase()==Phase::Ready);
  s.holdB();assert(s.page==Page::Drills && !s.run.active() && s.drillRow==0);
  // A drill opened later takes the base as it is then.
  s.trainingBase=9100;s.tapA();assert(s.run.base()==9100);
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

int main() {
  bands_and_stars();
  a_set_is_marked_launch_by_launch();
  power_needs_a_base();
  tilt_bands_turn_and_match();
  a_set_survives_a_look_at_the_explanation();
  progress_is_kept_small_and_checked();
  the_drill_table_keeps_its_rules();
  the_pages_and_their_buttons();
  a_pull_is_measured_from_its_trace();
  std::cout<<"PASS: Training marks each launch on tilt, power, turn and match, runs a set to its stars, keeps the best and the power base, "
             "holds its drill table to its rules, and its pages follow A, B and hold B\n";
}

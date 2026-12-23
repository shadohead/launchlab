#!/usr/bin/env python3
"""Run Training through the actual sketch loop (check_wipe_pipeline's fakes).

The Menu's Training row lands on an armed page, and launches are published as
the optical task publishes them. Each launch is recorded like any other
(history takes it, its motion is captured), and once its motion is in, the
sketch's own trainingLaunch() marks it for the open drill: the set's hits, its
stars, the record saved with the settings, the power base the Full power drill
sets, and the hit or miss sound. Every launch made with the page up counts;
one made anywhere else never reaches a drill, a pull whose tilt was not
captured does not count against the player, and neither does a pull made for
another drill (its motion arrives later) or one Min RPM hid.
"""
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_wipe_pipeline as pipeline  # noqa: E402

TESTS = r'''
#include <cmath>
using Phase=AnalogTachometer::Phase;
using RunPhase=Training::Run::Phase;
static std::vector<std::string> lines(const char *prefix,size_t from=0) {
  std::vector<std::string> out;
  for(size_t i=from;i<Serial.lines.size();++i)if(!Serial.lines[i].rfind(prefix,0))out.push_back(Serial.lines[i]);
  return out;
}
static std::string field(const std::string &line,const std::string &name) {
  const auto at=line.find(" "+name+"=");if(at==std::string::npos)return "";
  const auto start=at+name.size()+2;return line.substr(start,line.find_first_of(" \n",start)-start);
}
// A captured pull: held at `tilt` degrees throughout, so it ends there having turned nothing.
static LaunchMotion::Trace trace(float rpm,float tilt,uint32_t number) {
  LaunchMotion::Trace t;t.quality=LaunchMotion::Quality::Valid;t.fused=true;t.rpm=rpm;t.number=number;t.durationMs=80;t.count=48;t.gravity[2]=1;
  const float half=tilt/LaunchMotion::DEG/2;
  for(unsigned i=0;i<t.count;++i) {
    auto &p=t.points[i];p.ms=int16_t(i<12?-500+int(500*i/12):i<36?int(80*(i-12)/23):80+int(150*(i-35)/12));
    p.q[0]=int16_t(std::lround(std::cos(half)*16384));p.q[1]=int16_t(std::lround(std::sin(half)*16384));p.q[2]=p.q[3]=0;
  }
  LaunchMotion::recordLevels(t);return t;
}
static uint32_t launches=100,revision=100;
// One pull as the loop sees it: the result is published, history takes it and
// its motion is asked for. captured: it will come with its tilt; otherwise the
// pull's motion was lost.
static void pull(float rpm,float tilt,bool captured=true) {
  step();  // the page a press just opened has been up for a pass
  Snapshot e=acquisition.state;e.phase=Phase::Hold;e.revision=++revision;e.launches=++launches;e.valid=true;e.resultRpm=rpm;
  e.burstEndHostUs=esp_timer_get_time();e.burstStartHostUs=e.burstEndHostUs-80000;
  acquisition.state=e;acquisition.events.push_back(e);
  imuAcquisition.trace=captured?trace(rpm,tilt,launches):LaunchMotion::Trace{};
  const unsigned accepted=practice.accepted;
  step();
  // Recorded like any launch, wherever the player is.
  assert(practice.accepted==accepted+1 && motionPending && latestMotion.number==launches && latestMotion.rpm==rpm);
}
static void arrive(){for(unsigned i=0;motionPending;++i){assert(i<400);step();}acquisition.state.phase=Phase::Ready;}
static void launch(float rpm,float tilt,bool captured=true){pull(rpm,tilt,captured);arrive();}
// The same launch with a button pressed while its motion is still out.
template<class Press>static void launchThen(float rpm,float tilt,Press press) {
  pull(rpm,tilt);step();assert(motionPending);press();step();assert(motionPending);arrive();
}
static unsigned indexOf(unsigned id){const unsigned i=Training::drillIndex(id);assert(Training::drill(i).id==id);return i;}
// From the Menu's Training row to an armed page on drill `id`.
static void openDrill(unsigned id) {
  controls.page=Page::Menu;controls.menu=Controls::TRAINING_ROW;syncNavigation();buttonA();
  assert(controls.page==Page::Training && historyPage && controls.run.active() && controls.run.phase()==RunPhase::Ready);
  if(controls.run.drill().id==id)return;
  buttonB();assert(controls.page==Page::Drills);
  while(controls.drillRow!=indexOf(id))buttonB();
  buttonA();assert(controls.page==Page::Training && controls.run.phase()==RunPhase::Ready && controls.run.drill().id==id);
}
static const Training::Drill &byId(unsigned id){return Training::drill(indexOf(id));}

// The owner's complaint, counted: from Main, every press on the way to the
// first launch that counts. The Menu's row is reached as a player reaches it.
static void few_presses_to_an_armed_page() {
  reset();step();
  unsigned presses=0;buttonB();++presses;assert(controls.page==Page::Menu);
  while(controls.menu!=Controls::TRAINING_ROW){buttonB();++presses;}
  buttonA();++presses;
  assert(controls.page==Page::Training && controls.run.phase()==RunPhase::Ready);
  launch(8000,2);
  assert(controls.run.count()==1 && lines("TRAINING_LAUNCH").size()==1);
  // One to open the Menu and one to choose the row: nothing inside Training.
  std::cout<<"Main to an armed Training page: "<<presses<<" presses ("<<presses-2<<" of them down the Menu)\n";
}

// Full power with no base and no best yet: the tilt alone is marked, and the
// set's fastest launch becomes the base, saved with the stars.
static void the_first_set_makes_the_power_base() {
  reset();step();
  assert(controls.trainingBase==0 && controls.run.floor()==MinRpm::rpm(MinRpm::DEFAULT_STEPS));
  openDrill(0);
  assert(byId(0).flags&Training::SETS_BASE);
  const size_t from=Serial.lines.size();
  const float rpms[]={7600,8423.6f,8100,7900,8000};
  for(unsigned i=0;i<5;++i) {
    assert(controls.run.count()==i);
    launch(rpms[i],i==3?25.0f:2.0f);
    assert(controls.run.count()==i+1 && controls.run.phase()==RunPhase::Result && dirty==false);
    assert(controls.run.last().powerMark==Training::Mark::Unscored && controls.run.last().hit()==(i!=3));
  }
  auto marked=lines("TRAINING_LAUNCH",from);
  assert(marked.size()==5 && field(marked[1],"counted")=="1" && field(marked[1],"rep")=="2/5" && field(marked[1],"hit")=="1" && field(marked[1],"motion")=="1");
  assert(field(marked[3],"hit")=="0" && field(marked[3],"tilt_deg")=="25.0" && field(marked[1],"rpm")=="8423.6");
  auto sets=lines("TRAINING_SET",from);
  assert(sets.size()==1 && field(sets[0],"drill")=="0" && field(sets[0],"hits")=="4/5" && field(sets[0],"ranked")=="1" && field(sets[0],"stars")=="2" && field(sets[0],"base_rpm")=="8424");
  assert(trainingProgress.base==8424 && trainingProgress.stars(0)==2 && trainingProgress.sets[0]==1 && (settingsSave.marked&SettingsSave::Training));
  // The last result waits for A, or a while; the base reaches the next drill opened.
  step();assert(controls.run.phase()==RunPhase::Result && controls.trainingBase==8424);
  buttonA();assert(controls.run.phase()==RunPhase::Summary);
  // A on the summary: the next drill, armed and marked against the new base.
  buttonA();assert(controls.page==Page::Training && controls.run.phase()==RunPhase::Ready && &controls.run.drill()==&Training::drill(1) &&
    controls.run.base()==8424 && controls.run.floor()==MinRpm::rpm(MinRpm::DEFAULT_STEPS));
}

// Without a base of Training's own, the stick's best launch stands in.
static void the_best_launch_stands_in_for_a_base() {
  reset();personalBests.rpm[1]=9000;personalBests.rpm[0]=7000;step();
  assert(controls.trainingBase==9000);
  openDrill(1);
  const Training::Target &t=byId(1).target;
  assert(t.tilt.scored() && t.power.scored() && controls.run.base()==9000);
  launch(9000*float(t.power.min+3)/100,2);assert(controls.run.last().hit() && controls.run.last().powerMark==Training::Mark::Hit);
  launch(9000*float(t.power.min-3)/100,2);assert(!controls.run.last().hit() && controls.run.last().powerMark==Training::Mark::Low);
  launch(9000,float(t.tilt.max)+4);assert(!controls.run.last().hit() && controls.run.last().tiltMark==Training::Mark::High);
  // A pull whose motion was lost is not held against the player: it does not count.
  const size_t from=Serial.lines.size();
  launch(9000,0,false);
  assert(controls.run.count()==3 && controls.run.notice()==Training::Run::Notice::NoTilt && controls.run.phase()==RunPhase::Ready);
  auto marked=lines("TRAINING_LAUNCH",from);assert(marked.size()==1 && field(marked[0],"counted")=="0" && field(marked[0],"motion")=="0");
  launch(9000,1);launch(9000,1);
  assert(controls.run.finished() && controls.run.hits()==3 && trainingProgress.stars(1)==1 && trainingProgress.sets[1]==1);
  // This drill sets no base.
  assert(!trainingProgress.base && lines("TRAINING_SET").size()==1);
  // The next launch is the set again, by itself; a better set raises the best, a worse one never lowers it.
  buttonA();assert(controls.run.phase()==RunPhase::Summary);
  for(unsigned i=0;i<5;++i)launch(9000,1);
  assert(trainingProgress.stars(1)==3 && trainingProgress.sets[1]==2);
  for(unsigned i=0;i<5;++i)launch(9000,40);
  assert(controls.run.stars()==0 && trainingProgress.stars(1)==3 && trainingProgress.sets[1]==3);
}

// A set against the player's own targets, or a short one, is played and
// marked but never touches the drill's stars; Full power still sets the base.
static void own_targets_never_touch_the_stars() {
  reset();trainingProgress.finish(1,2);step();openDrill(1);
  // Two presses to the tilt's next value, a hold back to the page: armed again.
  buttonA();assert(controls.page==Page::Targets);buttonA();holdB();
  assert(controls.page==Page::Training && controls.run.phase()==RunPhase::Ready && controls.run.target().tilt.max==byId(1).target.tilt.max+2);
  const size_t from=Serial.lines.size();
  for(unsigned i=0;i<5;++i)launch(8000,float(byId(1).target.tilt.max)+1);
  assert(controls.run.finished() && controls.run.hits()==5 && trainingProgress.stars(1)==2 && trainingProgress.sets[1]==1);
  auto sets=lines("TRAINING_SET",from);
  assert(sets.size()==1 && field(sets[0],"ranked")=="0" && field(sets[0],"hits")=="5/5" && field(sets[0],"stars")=="0" && field(sets[0],"best_stars")=="2");
  reset();step();openDrill(0);controls.training.launches=3;controls.openDrill(0);
  for(float rpm:{8000.0f,8500.0f,8100.0f})launch(rpm,2);
  assert(controls.run.finished() && !controls.run.ranked() && trainingProgress.base==8500 && !trainingProgress.sets[0] && (settingsSave.marked&SettingsSave::Training));
}

// Which drill was last and what a player set is saved once they leave
// Training: never from an armed page, where the save's checkpoint would
// restart the detector's rearm second under the next pull.
static void the_setup_is_saved_away_from_the_armed_page() {
  reset();step();assert(!(settingsSave.marked&SettingsSave::TrainingSetup));
  openDrill(4);assert(controls.training.last==4);
  for(unsigned i=0;i<50;++i)step();
  buttonA();buttonA();step();holdB();step();buttonB();step();holdB();step();
  assert(controls.page==Page::Training && !(settingsSave.marked&SettingsSave::TrainingSetup));
  holdB();step();assert(controls.page==Page::Menu && (settingsSave.marked&SettingsSave::TrainingSetup));
  // Nothing changed: nothing to save.
  savedTraining=controls.training;settingsSave.marked=0;
  buttonA();holdB();for(unsigned i=0;i<50;++i)step();
  assert(!settingsSave.marked);
}

// Only launches made with the page up are the drill's, and all of them are.
static void launches_elsewhere_are_not_the_drills() {
  reset();step();
  // On Main, in the Menu, on the list of drills and on the targets.
  launch(8000,2);
  controls.page=Page::Menu;controls.menu=Controls::TRAINING_ROW;syncNavigation();launch(8000,2);
  buttonA();buttonB();assert(controls.page==Page::Drills);launch(8000,2);
  holdB();buttonA();assert(controls.page==Page::Targets);launch(8000,2);
  assert(!controls.run.count() && lines("TRAINING_LAUNCH").empty() && practice.accepted==4);
  holdB();assert(controls.page==Page::Training);
  // On a result, launched without waiting for it to give way.
  launch(8000,2);assert(controls.run.count()==1 && controls.run.phase()==RunPhase::Result);
  launch(8000,2);assert(controls.run.count()==2);
  while(!controls.run.finished())launch(8000,2);
  // On the last result, and on the summary: the first of the next set.
  const size_t from=Serial.lines.size();
  launch(8000,2);assert(controls.run.count()==1 && lines("TRAINING_LAUNCH",from).size()==1);
  while(!controls.run.finished())launch(8000,2);
  buttonA();assert(controls.run.phase()==RunPhase::Summary);
  launch(8000,2);assert(controls.run.count()==1 && trainingProgress.sets[0]==2);
  // Leaving closes the drill.
  holdB();assert(controls.page==Page::Menu && controls.menu==Controls::TRAINING_ROW && !controls.run.active());
  const size_t left=Serial.lines.size();launch(8000,2);assert(lines("TRAINING_LAUNCH",left).empty());
  holdB();assert(controls.page==Page::Main && !historyPage);
}

// A pull belongs to the drill it was made for: its motion arrives up to three
// seconds later, and the player may have pressed something since.
static void a_pull_is_marked_by_the_drill_it_was_made_for() {
  // Pulled in the Menu; the page is up when the capture comes in.
  reset();step();controls.page=Page::Menu;controls.menu=Controls::TRAINING_ROW;syncNavigation();
  launchThen(8000,2,[]{buttonA();});
  assert(controls.run.phase()==RunPhase::Ready && !controls.run.count() && lines("TRAINING_LAUNCH").empty());
  launch(8000,2);assert(controls.run.count()==1);
  // Pulled here, then the list or the targets opened: it still counts.
  launchThen(8000,2,[]{buttonB();});assert(controls.page==Page::Drills && controls.run.count()==2);
  holdB();launchThen(8000,2,[]{buttonA();buttonA();});
  assert(controls.page==Page::Targets && controls.run.count()==3);holdB();
  // Pulled here, then another drill opened: it is not that one's.
  size_t from=Serial.lines.size();
  launchThen(8000,2,[]{buttonB();buttonB();buttonA();});
  assert(controls.page==Page::Training && &controls.run.drill()==&Training::drill(1) && !controls.run.count() && lines("TRAINING_LAUNCH",from).empty());
  // The same drill with other targets is another set too.
  launchThen(8000,2,[]{buttonA();buttonA();holdB();});
  assert(controls.page==Page::Training && !controls.run.count() && lines("TRAINING_LAUNCH",from).empty());
  // On the summary, A opens the next drill: the pull before it is not its first.
  while(!controls.run.finished())launch(8000,2);
  buttonA();assert(controls.run.phase()==RunPhase::Summary);
  launchThen(8000,2,[]{buttonA();});
  assert(&controls.run.drill()==&Training::drill(2) && !controls.run.count());
  launch(8000,2);assert(controls.run.count()==1);
  // The button that opens another drill, let go in the very pass the motion comes in.
  buttonB();buttonB();holdB();imuAcquisition.refusals=1000;pull(8000,2);buttonB();buttonB();
  for(unsigned i=0;i<20;++i)step();
  step(true);assert(controls.page==Page::Drills && motionPending);from=Serial.lines.size();
  imuAcquisition.refusals=0;step(false);
  assert(!motionPending && controls.page==Page::Training && &controls.run.drill()==&Training::drill(3));
  if(controls.run.count())std::cout<<"a pull made for "<<Training::drill(2).name<<" was marked by "<<controls.run.drill().name<<"\n";
  assert(!controls.run.count() && lines("TRAINING_LAUNCH",from).empty());
}

// Every launch made with the page up counts, whatever is pressed while its
// motion is still out: History has it, so the set has it too. A copy of the
// motion that fails is retried for up to three seconds, time enough to look at
// the drills or the targets and be back. It used to be dropped from the set.
static void a_look_elsewhere_never_drops_a_launch() {
  reset();step();openDrill(3);
  void (*const looks[])()={
    []{buttonB();step();buttonA();},                                  // the drills, and the open one again
    []{buttonB();step();holdB();},                                    // the drills, and back
    []{buttonA();step();holdB();},                                    // the targets, left as they were
    []{buttonB();step();buttonA();step();buttonB();step();buttonA();}, // twice
  };
  for(auto look:looks) {
    imuAcquisition.refusals=60;
    launchThen(8000,2,look);
    assert(controls.page==Page::Training && practice.accepted==controls.run.count() && controls.run.phase()==RunPhase::Result);
    buttonA();
  }
  assert(controls.run.count()==4);
  // One made on the list is not the set's, though its motion comes in with the page up again.
  buttonB();imuAcquisition.refusals=60;launchThen(8000,2,[]{holdB();step();buttonB();step();holdB();});
  assert(controls.page==Page::Training && practice.accepted==5 && controls.run.count()==4);
  // On the summary a launch is the next set's first, also when that set is
  // opened from the list before its motion is in.
  launch(8000,2);assert(controls.run.finished());buttonA();assert(controls.run.phase()==RunPhase::Summary);
  imuAcquisition.refusals=60;launchThen(8000,2,looks[0]);
  assert(controls.page==Page::Training && practice.accepted==7 && controls.run.count()==1);
}

// A second pull before the first one's motion is in: both are in History, so
// both are in the set, in the order they were made. The first used to vanish.
static void a_quick_second_pull_never_drops_the_first() {
  reset();appearance.sound=Appearance::Sound::Low;step();openDrill(3);
  const auto twice=[](float first,float second){
    imuAcquisition.refusals=1000;pull(first,2);
    acquisition.state.phase=Phase::Ready;for(unsigned i=0;i<60;++i)step();  // rearmed, its motion still out
    assert(motionPending);pull(second,2);imuAcquisition.refusals=0;
  };
  const size_t from=Serial.lines.size();
  twice(8000,8100);
  // The first is marked on its RPM as the second takes its place, in silence:
  // no sound starts while a pull's motion is being captured.
  assert(controls.run.count()==1 && controls.run.last().rpm==8000 && !controls.run.last().motion && !soundPlayer.hits && !soundPlayer.misses);
  arrive();
  assert(practice.accepted==2 && motionDrops==1 && controls.run.count()==2 && controls.run.last().rpm==8100 && controls.run.last().motion && soundPlayer.hits==1);
  auto marked=lines("TRAINING_LAUNCH",from);
  assert(marked.size()==2 && field(marked[0],"rep")=="1/5" && field(marked[1],"rep")=="2/5");
  assert(std::stoul(field(marked[1],"launch"))==std::stoul(field(marked[0],"launch"))+1);
  // A drill that marks the tilt cannot mark the first without it: said to the
  // log and never held against the player, like any pull whose tilt was lost.
  openDrill(1);const size_t tilted=Serial.lines.size();twice(8000,8100);
  assert(!controls.run.count() && controls.run.notice()==Training::Run::Notice::NoTilt);arrive();
  marked=lines("TRAINING_LAUNCH",tilted);
  assert(marked.size()==2 && field(marked[0],"counted")=="0" && field(marked[1],"counted")=="1" && controls.run.count()==1);
  // Its motion can be had by then, the first time the loop gets to ask: it is
  // marked on its tilt like any other. Both results were waiting for one pass.
  openDrill(2);openDrill(1);pull(8000,2);
  {imuAcquisition.trace=trace(8000,2,launches);
   Snapshot e=acquisition.state;e.revision=++revision;e.launches=++launches;e.resultRpm=8100;
   clockMs+=1500;e.burstEndHostUs=esp_timer_get_time();e.burstStartHostUs=e.burstEndHostUs-80000;
   acquisition.state=e;acquisition.events.push_back(e);step();}
  if(!controls.run.count())std::cout<<"the first pull's tilt was still buffered, and thrown away\n";
  assert(controls.run.count()==1 && controls.run.last().rpm==8000 && controls.run.last().motion && motionPending && latestMotion.rpm==8100);
  arrive();assert(controls.run.count()==2 && controls.run.last().rpm==8100);
  // The first made in the Menu, the second on the page: only that one is the set's.
  holdB();imuAcquisition.refusals=1000;pull(8000,2);acquisition.state.phase=Phase::Ready;for(unsigned i=0;i<55;++i)step();
  openDrill(3);pull(8100,2);imuAcquisition.refusals=0;arrive();
  assert(controls.run.count()==1 && controls.run.last().rpm==8100);
}

// A new session started from the phone (or over USB) while a drill is up: the
// page stays, so what is drawn, what marks a launch and what the buttons do
// are the same page. The stick used to draw Main, with the drill marking on
// unseen behind it and Main's recap over the next launch.
static void a_new_session_leaves_the_drill_up() {
  reset();step();openDrill(1);launch(8000,2);launchFeedback.clear();
  Serial.feed("n\n");step();step();
  assert(practice.sessions==1 && controls.page==Page::Training && historyPage && !resultPage() && controls.run.count()==1);
  launch(8000,2);assert(controls.run.count()==2 && !launchFeedback.shown());
  buttonA();buttonA();assert(controls.page==Page::Targets);
  Serial.feed("n\n");step();step();assert(practice.sessions==2 && controls.page==Page::Targets && historyPage);
  holdB();launch(8000,2);assert(controls.run.count()==3);
}

// The next set is marked against the base as it is now: the one the set
// itself just made, not the best launch that stood in for it.
static void the_next_set_takes_the_new_base() {
  reset();personalBests.rpm[0]=9000;step();
  openDrill(0);assert(controls.run.base()==9000);
  for(unsigned i=0;i<5;++i)launch(7000,2);
  assert(controls.run.stars()==0 && trainingProgress.base==7000 && trainingProgress.sets[0]==1);
  for(unsigned i=0;i<5;++i)launch(7000,2);
  assert(controls.run.base()==7000 && controls.run.stars()==3 && trainingProgress.stars(0)==3);
}

// A hit and a miss are heard, once each, in the detector's rearm second only:
// a motion that comes in with the detector ready again is marked in silence,
// and so is every launch with Sound off or a celebration's sound on its way.
static void hits_and_misses_are_heard_between_launches() {
  reset();appearance.sound=Appearance::Sound::Low;step();openDrill(1);
  launch(8000,2);assert(controls.run.last().hit() && soundPlayer.hits==1 && !soundPlayer.misses);
  launch(8000,30);assert(!controls.run.last().hit() && soundPlayer.hits==1 && soundPlayer.misses==1);
  launch(8000,2,false);assert(soundPlayer.hits==1 && soundPlayer.misses==1);  // not counted: no verdict to hear
  const auto late=[](Phase phase){
    const unsigned count=controls.run.count();
    pull(8000,2);acquisition.state.phase=phase;arrive();assert(controls.run.count()==count+1);
  };
  late(Phase::Ready);late(Phase::Launch);late(Phase::Settling);
  assert(soundPlayer.hits==1 && soundPlayer.misses==1);
  holdB();soundRequest.active=true;openDrill(1);launch(8000,2);soundRequest.active=false;assert(soundPlayer.hits==1);
  appearance.sound=Appearance::Sound::Off;launch(8000,2);assert(controls.run.count()==2 && soundPlayer.hits==1);
}

// A pull slower than Min RPM is recorded nowhere: the launch page says so
// instead of sitting still.
static void a_pull_under_min_rpm_is_said() {
  reset();step();openDrill(2);
  launch(3000,2);
  const unsigned count=controls.run.count();
  ++acquisition.state.belowMin;step();
  assert(controls.run.notice()==Training::Run::Notice::UnderMin && controls.run.phase()==RunPhase::Ready && controls.run.count()==count && dirty==false);
  launch(3000,2);assert(controls.run.notice()==Training::Run::Notice::None);
  // Said on the summary too, where the next pull would have started a set.
  while(!controls.run.finished())launch(3000,2);
  buttonA();assert(controls.run.phase()==RunPhase::Summary);
  ++acquisition.state.belowMin;step();
  assert(controls.run.phase()==RunPhase::Ready && !controls.run.count() && controls.run.notice()==Training::Run::Notice::UnderMin);
  // Elsewhere it is nobody's business.
  holdB();++acquisition.state.belowMin;step();assert(!controls.run.active());
  buttonA();assert(controls.run.phase()==RunPhase::Ready && controls.run.notice()==Training::Run::Notice::None);
}

// Min RPM moved from the phone while a set is open: the page follows it at
// once, and the set goes on, against the base it was opened with.
static void the_open_set_follows_min_rpm() {
  reset();trainingProgress.base=6250;minRpmSteps=12;step();openDrill(2);  // 50 to 80 percent of 6,250 under a Min RPM of 6,000
  // The page at rest; then Min RPM moves, and it is drawn once.
  const auto moved=[](uint8_t steps){
    buttonA();drawnDrillReady=wearDetectorReady(acquisition.state);step();
    unsigned before=draws;step();assert(controls.run.phase()==RunPhase::Ready && draws==before);
    minRpmSteps=steps;step();if(draws==before)std::cout<<"Min RPM moved, and the page was not drawn again\n";
    assert(draws==before+1);step();assert(draws==before+1);
  };
  launch(6000,2);assert(controls.run.floored() && controls.run.last().powerMark==Training::Mark::High);
  moved(10);
  if(controls.run.floored())std::cout<<"Min RPM is 5,000 now, and the page still says to lower it\n";
  assert(!controls.run.floored() && controls.run.lowRpm()==5000 && controls.run.count()==1 && controls.run.base()==6250);
  launch(5000,2);assert(controls.run.count()==2 && controls.run.last().hit());
  moved(12);assert(controls.run.floored() && controls.run.count()==2);
}

// The launch page redraws as the launcher tilts and when the detector rearms;
// a result gives way to the next launch's page by itself.
static void the_launch_page_follows_the_tilt() {
  reset();step();openDrill(1);
  // The fake draw() only counts: what the real one remembers of the level it drew is kept here.
  const auto pass=[](float gx,float gz){
    const unsigned before=draws;level.feed(gx,0,gz,clockMs+20);step();
    if(draws!=before){drawnLevel=StickS3Level::forDisplay(level.reading(clockMs),false);drawnDrillReady=wearDetectorReady(acquisition.state);}
  };
  for(unsigned i=0;i<20;++i)pass(0,1);
  unsigned before=draws;
  for(unsigned i=0;i<20;++i)pass(0,1);
  assert(draws==before);  // still and level: nothing to redraw
  // Tilted 15 degrees: the page follows, then rests again.
  for(unsigned i=0;i<40;++i)pass(0.2588f,0.9659f);
  assert(draws>before);before=draws;
  for(unsigned i=0;i<20;++i)pass(0.2588f,0.9659f);
  assert(draws==before);
  // The detector's rearm second: LAUNCH becomes WAIT, once.
  acquisition.state.phase=Phase::Hold;for(unsigned i=0;i<20;++i)pass(0.2588f,0.9659f);
  assert(draws==before+1);
  acquisition.state.phase=Phase::Ready;for(unsigned i=0;i<20;++i)pass(0.2588f,0.9659f);
  assert(draws==before+2);
  launch(8000,2);assert(controls.run.phase()==RunPhase::Result);
  before=draws;
  for(unsigned i=0;i<=Training::Run::RESULT_MS/20;++i)step();
  assert(controls.run.phase()==RunPhase::Ready && draws>before);
}

int main() {
  few_presses_to_an_armed_page();
  the_first_set_makes_the_power_base();
  the_best_launch_stands_in_for_a_base();
  launches_elsewhere_are_not_the_drills();
  a_pull_is_marked_by_the_drill_it_was_made_for();
  a_look_elsewhere_never_drops_a_launch();
  a_quick_second_pull_never_drops_the_first();
  a_new_session_leaves_the_drill_up();
  the_next_set_takes_the_new_base();
  own_targets_never_touch_the_stars();
  the_setup_is_saved_away_from_the_armed_page();
  hits_and_misses_are_heard_between_launches();
  a_pull_under_min_rpm_is_said();
  the_open_set_follows_min_rpm();
  the_launch_page_follows_the_tilt();
  std::cout<<"PASS: Training through the actual loop: the Menu's row lands on an armed page, its launches are recorded like any other and marked "
              "once their motion is in, a finished set saves its stars and the power base, own targets leave the stars alone, the setup is saved away from the armed page, "
              "and a pull without its tilt, one made for another drill or one under Min RPM does not count\n";
}
'''


# The launch's own path through the sketch is real here: prepareMotion() and
# finishMotion() as check_motion_pipeline.py runs them, and New session.
FAKES = (
    ("static void prepareMotion(const Snapshot &,bool celebrate=true){++motionPreps;celebrations+=celebrate;normal();}", "static void prepareMotion(const Snapshot &,bool);"),
    ("static void finishMotion(){normal();if(motionReady){motionReady=false;trainingLaunch();}}", "static void finishMotion();"),
    ("static void newSession(){normal();}", "static void newSession();"),
    ("bool quiet(uint32_t){return true;}}imuAcquisition;", """bool quiet(uint32_t){return true;}
  // Its samples are in as time passes; refusals: ring copies it still fails.
  struct State {uint64_t fusedUs;};State snapshot()const{return {esp_timer_get_time()};}
  unsigned refusals=0;LaunchMotion::Trace trace;
  bool capture(uint64_t,uint64_t,float rpm,uint32_t number,LaunchMotion::Trace &out){
    if(refusals){--refusals;return false;}
    out=trace;out.rpm=rpm;out.number=number;return true;}}imuAcquisition;"""),
    ("bool accept(uint32_t,bool,float,uint32_t){++accepted;normal();return true;}",
     "unsigned sessions=0;void newSession(){++sessions;}\n  bool accept(uint32_t n,bool,float rpm,uint32_t){++accepted;record.number=n;record.rpm=rpm;normal();return true;}"),
    ("struct Snapshot {\n", "struct Snapshot {\n  StickS3SensorProfile::Mode sensorProfile=StickS3SensorProfile::DEFAULT_MODE;RpmEstimator::Mode estimator=RpmEstimator::DEFAULT_MODE;\n"),
)
MOTION = r'''
#include "milestones.h"
static Milestones::Config milestones;static const Appearance::Effect *milestonePicks(){return nullptr;}
static struct {bool ready()const{return true;}} bestStore;
namespace HistoryLog {enum class Source {Log,Nvs};}static struct {struct {HistoryLog::Source from=HistoryLog::Source::Nvs;} bests;} bootFrom;
static uint64_t motionStart=0;static uint32_t motionDrops=0,lastAcceptedAt=0,historyPendingSince=0,motionCaptureRetries=0;
static void takeCurve(const Snapshot &){}
'''


def main():
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else pipeline.SOURCE
    text = source.read_text()
    for fake, real in FAKES:
        if pipeline.PREFIX.count(fake) != 1:
            raise RuntimeError("check_wipe_pipeline's fake changed: " + fake)
        pipeline.PREFIX = pipeline.PREFIX.replace(fake, real)
    retry = re.search(r"static constexpr uint64_t MOTION_CAPTURE_RETRY_US=\d+;", text)[0]
    real = "\n".join(pipeline.function(text, name).replace("bool celebrate=true", "bool celebrate") for name in ("prepareMotion", "finishMotion", "newSession"))
    pipeline.run(MOTION + retry + "\n" + real + TESTS, source=source)


if __name__ == "__main__":
    main()

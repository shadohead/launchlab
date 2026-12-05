#!/usr/bin/env python3
"""Run Training through the actual sketch loop (check_wipe_pipeline's fakes).

A drill is opened with the real buttons, and launches are published as the
optical task publishes them. Each launch is recorded like any other (history
takes it, its motion is captured), and once its motion is in, the sketch's own
trainingLaunch() marks it for the open drill: the set's hits, its stars, the
record saved with the settings, and the power base the Full power drill sets.
Launches made anywhere else never reach a drill, and a pull whose tilt was
not captured does not count against the player, and neither does a pull that
ended before the set was open (its motion arrives later) or one Min RPM hid.
"""
from pathlib import Path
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
// One launch as the loop sees it: the result is published, history takes it
// and its motion is asked for; a pass later the capture is in (captured:
// with its tilt; otherwise the pull's motion was lost).
static void launch(float rpm,float tilt,bool captured=true) {
  Snapshot e=acquisition.state;e.phase=Phase::Hold;e.revision=++revision;e.launches=++launches;e.valid=true;e.resultRpm=rpm;
  acquisition.state=e;acquisition.events.push_back(e);
  const unsigned accepted=practice.accepted,preps=motionPreps;
  step();
  // Recorded like any launch, wherever the player is.
  assert(practice.accepted==accepted+1 && motionPreps==preps+1);
  latestMotion=captured?trace(rpm,tilt,launches):LaunchMotion::Trace{};latestMotion.rpm=rpm;latestMotion.number=launches;
  motionEnd=esp_timer_get_time();  // the pull ended in that pass
  motionReady=true;step();assert(!motionReady);
  acquisition.state.phase=Phase::Ready;
}
static unsigned indexOf(unsigned id){for(unsigned i=0;i<Training::DRILL_COUNT;++i)if(Training::drill(i).id==id)return i;assert(false);return 0;}
// Menu, Training, the playlist that holds drill `id`, the drill's explanation, its set.
static void openDrill(unsigned id) {
  controls.page=Page::Menu;controls.menu=Controls::TRAINING_ROW;buttonA();
  assert(controls.page==Page::Training && historyPage);
  const unsigned index=indexOf(id);
  for(unsigned l=0;l<Training::PLAYLISTS;++l)for(unsigned d=0;d<Training::playlist(l).count;++d)if(Training::playlist(l).drills[d]==index) {
    for(unsigned i=0;i<l;++i)buttonB();
    buttonA();assert(controls.page==Page::Drills);
    for(unsigned i=0;i<d;++i)buttonB();
    buttonA();assert(controls.page==Page::Drill && controls.run.phase()==RunPhase::Brief && controls.run.drill().id==id);
    buttonA();assert(controls.run.phase()==RunPhase::Ready);
    return;
  }
  assert(false);
}
static const Training::Drill &byId(unsigned id){return Training::drill(indexOf(id));}

// Full power with no base and no best yet: the tilt alone is marked, and the
// set's fastest launch becomes the base, saved with the stars.
static void the_first_set_makes_the_power_base() {
  reset();step();
  assert(controls.trainingBase==0 && controls.trainingFloor==MinRpm::rpm(MinRpm::DEFAULT_STEPS));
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
  assert(sets.size()==1 && field(sets[0],"drill")=="0" && field(sets[0],"hits")=="4/5" && field(sets[0],"stars")=="2" && field(sets[0],"base_rpm")=="8424");
  assert(trainingProgress.base==8424 && trainingProgress.stars(0)==2 && trainingProgress.sets[0]==1 && (settingsSave.marked&SettingsSave::Training));
  // The set's last result waits for A; the base reaches the next drill opened.
  for(unsigned i=0;i<=2*Training::Run::RESULT_MS/20;++i)step();
  assert(controls.run.phase()==RunPhase::Result && controls.trainingBase==8424);
  buttonA();assert(controls.run.phase()==RunPhase::Summary);
  // A on the summary: the playlist's next drill, marked against the new base.
  buttonA();assert(controls.page==Page::Drill && controls.run.phase()==RunPhase::Brief && controls.run.base()==8424 && controls.run.floor()==MinRpm::rpm(MinRpm::DEFAULT_STEPS));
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
  // B on the summary plays the set again; a better set raises the best, a worse one never lowers it.
  buttonA();assert(controls.run.phase()==RunPhase::Summary);
  buttonB();assert(controls.run.phase()==RunPhase::Ready && !controls.run.count());
  for(unsigned i=0;i<5;++i)launch(9000,1);
  assert(trainingProgress.stars(1)==3 && trainingProgress.sets[1]==2);
  buttonA();buttonB();
  for(unsigned i=0;i<5;++i)launch(9000,40);
  assert(controls.run.stars()==0 && trainingProgress.stars(1)==3 && trainingProgress.sets[1]==3);
}

// Only launches made with a set open are the drill's.
static void launches_elsewhere_are_not_the_drills() {
  reset();step();
  // On Main, in the Menu, on Training's lists and on a drill's explanation.
  launch(8000,2);
  controls.page=Page::Menu;controls.menu=Controls::TRAINING_ROW;syncNavigation();launch(8000,2);
  buttonA();launch(8000,2);buttonA();launch(8000,2);
  buttonA();assert(controls.page==Page::Drill && controls.run.phase()==RunPhase::Brief);launch(8000,2);
  assert(!controls.run.count() && lines("TRAINING_LAUNCH").empty() && practice.accepted==5);
  // The summary takes no more; leaving the drill closes it.
  buttonA();for(unsigned i=0;i<controls.run.reps();++i)launch(8000,2);
  const unsigned sets=trainingProgress.sets[controls.run.drill().id];
  buttonA();assert(controls.run.phase()==RunPhase::Summary);
  const size_t from=Serial.lines.size();
  launch(8000,2);assert(lines("TRAINING_LAUNCH",from).empty() && trainingProgress.sets[controls.run.drill().id]==sets);
  holdB();assert(controls.page==Page::Drills && !controls.run.active());
  launch(8000,2);assert(lines("TRAINING_LAUNCH",from).empty());
  holdB();holdB();assert(controls.page==Page::Menu && controls.menu==Controls::TRAINING_ROW);
  holdB();assert(controls.page==Page::Main && !historyPage);
}

// A pull belongs to a set only if it ended after the set opened: its motion
// arrives up to three seconds later, and the player may have pressed A since.
static void a_pull_made_before_the_set_is_not_its_first_launch() {
  reset();step();
  controls.page=Page::Menu;controls.menu=Controls::TRAINING_ROW;buttonA();buttonA();buttonA();
  assert(controls.page==Page::Drill && controls.run.phase()==RunPhase::Brief);
  // Pulled while reading; the capture is still out when A starts the set.
  Snapshot e=acquisition.state;e.phase=Phase::Hold;e.revision=++revision;e.launches=++launches;e.valid=true;e.resultRpm=8000;
  acquisition.state=e;acquisition.events.push_back(e);step();
  motionEnd=esp_timer_get_time();latestMotion=trace(8000,2,launches);
  step();buttonA();assert(controls.run.phase()==RunPhase::Ready);
  step();motionReady=true;step();
  assert(!controls.run.count() && lines("TRAINING_LAUNCH").empty() && controls.run.phase()==RunPhase::Ready);
  acquisition.state.phase=Phase::Ready;
  // The next pull is the set's first.
  launch(8000,2);assert(controls.run.count()==1);
  // The same on the summary: a pull there is not the first of the set B starts.
  while(!controls.run.finished())launch(8000,2);
  buttonA();assert(controls.run.phase()==RunPhase::Summary);
  e=acquisition.state;e.phase=Phase::Hold;e.revision=++revision;e.launches=++launches;e.valid=true;e.resultRpm=8000;
  acquisition.state=e;acquisition.events.push_back(e);step();
  motionEnd=esp_timer_get_time();latestMotion=trace(8000,2,launches);
  step();buttonB();assert(controls.run.phase()==RunPhase::Ready);
  step();motionReady=true;step();assert(!controls.run.count());
  acquisition.state.phase=Phase::Ready;
}

// B on the summary plays the set against the base as it is now: the one the
// set itself just made, not the best launch that stood in for it.
static void again_takes_the_new_base() {
  reset();personalBests.rpm[0]=9000;step();
  openDrill(0);assert(controls.run.base()==9000);
  for(unsigned i=0;i<5;++i)launch(7000,2);
  assert(controls.run.stars()==0 && trainingProgress.base==7000 && trainingProgress.sets[0]==1);
  buttonA();assert(controls.run.phase()==RunPhase::Summary);
  step();buttonB();
  assert(controls.run.phase()==RunPhase::Ready && controls.run.base()==7000);
  for(unsigned i=0;i<5;++i)launch(7000,2);
  assert(controls.run.stars()==3 && trainingProgress.stars(0)==3);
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
  // Elsewhere it is nobody's business.
  holdB();++acquisition.state.belowMin;step();assert(!controls.run.active());
  buttonA();buttonA();assert(controls.run.phase()==RunPhase::Ready && controls.run.notice()==Training::Run::Notice::None);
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
  the_first_set_makes_the_power_base();
  the_best_launch_stands_in_for_a_base();
  launches_elsewhere_are_not_the_drills();
  a_pull_made_before_the_set_is_not_its_first_launch();
  again_takes_the_new_base();
  a_pull_under_min_rpm_is_said();
  the_launch_page_follows_the_tilt();
  std::cout<<"PASS: Training through the actual loop: a drill's launches are recorded like any other and marked once their motion is in, "
              "a finished set saves its stars and the power base, a pull without its tilt, one made before the set opened or one under Min RPM does not count, launches elsewhere are not a drill's\n";
}
'''

if __name__ == "__main__":
    pipeline.run(TESTS, source=Path(sys.argv[1]) if len(sys.argv) > 1 else pipeline.SOURCE)

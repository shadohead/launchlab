#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>

// Training (docs/FIRMWARE_TRAINING.md): drills that teach a launch. A drill
// explains one launch, then asks for a set of launches and marks each one on
// what the stick measures: the launch RPM, the launcher's tilt as the Bey
// leaves it, and how far the launcher turned through the pull. Where the Bey
// lands, how high it was launched and how it travels are not measured: the
// drill's text teaches those and the player judges them.
// Launches made here are ordinary launches: History, bests and Min RPM treat
// them as any other. Pure logic, so the host tests run exactly this.
namespace Training {
// One launch as a drill sees it. `motion`: the pull's tilt was captured.
// tilt: degrees from level at the end of the pull. turn: how far the
// launcher turned from the start of the captured motion (up to half a second
// before the pull) to its end.
struct Launch {
  float rpm=0;
  bool motion=false;
  float tilt=0,turn=0;
};
enum class Mark:uint8_t {Unscored,Hit,Low,High};
// min and max of zero: not scored. A max of zero with a min: no upper limit.
struct Band {
  uint8_t min=0,max=0;
  constexpr bool scored()const{return min || max;}
  constexpr Mark mark(float value)const {
    return !scored()?Mark::Unscored:value<float(min)?Mark::Low:max && value>float(max)?Mark::High:Mark::Hit;
  }
};
// What a launch must do to be a hit. tilt in degrees; power in percent of
// the player's power base (base()); turn: the most the launcher may turn,
// in degrees; match: each launch within this many percent of the drill's
// first launch.
struct Target {
  Band tilt,power;
  uint8_t turn=0,match=0;
  constexpr bool needsMotion()const{return tilt.scored() || turn;}
};
enum Flag:uint8_t {SETS_BASE=1};
static constexpr unsigned STEPS=3,MAX_REPS=8,STARS=3;
struct Drill {
  uint8_t id;            // The saved record's slot: never reused for another launch.
  const char *name;      // The list row and the heading.
  const char *what;      // What the launch is and when it is used.
  const char *steps[STEPS];
  const char *watch;     // What the stick cannot see: judge it yourself.
  Target target;
  uint8_t reps;
  uint8_t flags;
};
// Stars for a finished set: every launch a hit, all but one, or three in five.
constexpr unsigned stars(unsigned hits,unsigned reps) {
  return !reps || !hits?0:hits>=reps?3:hits+1>=reps?2:hits*5>=reps*3?1:0;
}
// A launch's power in percent of the base; zero without a base.
inline float percent(float rpm,float base){return base>0 && std::isfinite(rpm)?rpm*100.0f/base:0.0f;}
// The RPM a percentage of the base is, to the nearest hundred.
inline unsigned rpmAt(unsigned percentOfBase,float base){return unsigned(std::lround(base*float(percentOfBase)/10000.0f))*100u;}

// A launch is marked on the whole numbers its result shows (degrees,
// percent), so a page never says "8 deg" beside a miss on "under 8".
struct Rep {
  float rpm=0,tilt=0,turn=0,power=0,off=0;  // power: percent of the base; off: percent from the set's first launch
  Mark tiltMark=Mark::Unscored,powerMark=Mark::Unscored,turnMark=Mark::Unscored,matchMark=Mark::Unscored;
  bool motion=false;
  constexpr bool hit()const {
    return (tiltMark==Mark::Unscored || tiltMark==Mark::Hit) && (powerMark==Mark::Unscored || powerMark==Mark::Hit) &&
      (turnMark==Mark::Unscored || turnMark==Mark::Hit) && (matchMark==Mark::Unscored || matchMark==Mark::Hit);
  }
};
// The first thing to change after a miss, most important first: the tilt
// decides where the Bey goes, then the power, then how alike the launches are.
inline const char *advice(const Rep &r) {
  if(r.tiltMark==Mark::High)return "Tilt less";
  if(r.tiltMark==Mark::Low)return "Tilt more";
  if(r.powerMark==Mark::Low)return "Pull harder";
  if(r.powerMark==Mark::High)return "Pull softer";
  if(r.turnMark==Mark::High)return "Hold it steadier";
  // Off the first launch: softer than it, or harder.
  if(r.matchMark==Mark::Low)return "Pull harder";
  if(r.matchMark==Mark::High)return "Pull softer";
  return "";
}

// Whether a pull is the open set's: it must end after the set opened for
// launches. A pull's motion arrives up to three seconds after it (a retried
// capture), so one made on the explanation or the summary could otherwise be
// marked as the first launch of a set started in that time.
struct Window {
  bool open=false;
  uint64_t sinceUs=0;
  // Each loop pass: whether a set is taking launches now.
  void track(bool launching,uint64_t nowUs){if(launching && !open)sinceUs=nowUs;open=launching;}
  bool holds(uint64_t pullEndUs)const{return open && pullEndUs>=sinceUs;}
};

// One drill being played: its pages of explanation, then its launches, each
// shown as a result for a moment, then the set's summary.
class Run {
public:
  enum class Phase:uint8_t {Brief,Ready,Result,Summary};
  enum class Verdict:uint8_t {Ignored,Counted,Unmeasured};
  // Why the last pull was not a launch of the set: its tilt was not
  // captured, or it was slower than Min RPM (which records nothing).
  enum class Notice:uint8_t {None,NoTilt,UnderMin};
  // What, How and Goal.
  static constexpr unsigned BRIEF_PAGES=3;
  // A result stays this long, or until A or the next launch. The set's last
  // result stays until A: its summary is never passed by a late press.
  static constexpr uint32_t RESULT_MS=4000;
  // base: the player's power base in RPM (zero: none yet). floor: Min RPM,
  // below which the stick records no launch at all.
  void open(const Drill &drill,float base,float floor=0) {
    drill_=&drill;base_=base>0 && std::isfinite(base)?base:0;floor_=floor>0 && std::isfinite(floor)?floor:0;page_=0;phase_=Phase::Brief;clear();
  }
  void close(){drill_=nullptr;phase_=Phase::Brief;page_=0;clear();}
  bool active()const{return drill_!=nullptr;}
  const Drill &drill()const{return *drill_;}
  Phase phase()const{return phase_;}
  unsigned page()const{return page_;}
  float base()const{return base_;}
  float floor()const{return floor_;}
  // The power target in RPM as the player can meet it: never below Min RPM.
  unsigned lowRpm()const{return std::max(rpmAt(drill_->target.power.min,base_),unsigned(std::lround(floor_)));}
  unsigned highRpm()const{return rpmAt(drill_->target.power.max,base_);}
  // Min RPM hides the launches this drill asks for: its upper limit is under it.
  bool floored()const{return drill_ && base_>0 && drill_->target.power.max && float(highRpm())<=floor_;}
  unsigned count()const{return count_;}
  unsigned reps()const{return drill_?std::min<unsigned>(drill_->reps,MAX_REPS):0;}
  const Rep &rep(unsigned i)const{return reps_[i<count_?i:0];}
  const Rep &last()const{return reps_[count_?count_-1:0];}
  Notice notice()const{return notice_;}
  bool finished()const{return drill_ && count_>=reps();}
  // The set is open for launches.
  bool launching()const{return drill_ && (phase_==Phase::Ready || phase_==Phase::Result) && !finished();}
  // The explanation is up over a set already begun: A goes back to it.
  bool paused()const{return drill_ && phase_==Phase::Brief && count_ && !finished();}
  unsigned hits()const{unsigned n=0;for(unsigned i=0;i<count_;++i)n+=reps_[i].hit();return n;}
  unsigned stars()const{return finished()?Training::stars(hits(),reps()):0;}
  float bestRpm()const{float best=0;for(unsigned i=0;i<count_;++i)best=std::max(best,reps_[i].rpm);return best;}
  float meanRpm()const{if(!count_)return 0;double sum=0;for(unsigned i=0;i<count_;++i)sum+=reps_[i].rpm;return float(sum/count_);}
  // The mean tilt of the launches whose tilt was captured; false without one.
  bool meanTilt(float &degrees)const {
    double sum=0;unsigned n=0;
    for(unsigned i=0;i<count_;++i)if(reps_[i].motion){sum+=reps_[i].tilt;++n;}
    if(!n)return false;
    degrees=float(sum/n);return true;
  }
  // The explanation's next page (B), wrapping.
  void nextPage(){if(phase_==Phase::Brief)page_=uint8_t((page_+1)%BRIEF_PAGES);}
  // A new set, from nothing.
  void begin() {
    if(!drill_)return;
    clear();phase_=Phase::Ready;
  }
  // The explanation again, in the middle of a set (A on the launch page): on
  // How, with the launches made kept. resume() goes back to them.
  void review(){if(phase_==Phase::Ready){phase_=Phase::Brief;page_=1;}}
  void resume(){if(paused()){phase_=Phase::Ready;notice_=Notice::None;}}
  // A on a result: on to the next launch, or to the summary.
  void advance(){if(phase_==Phase::Result)phase_=finished()?Phase::Summary:Phase::Ready;}
  // A pull slower than Min RPM while the set is open: nothing was recorded.
  void underMin(){if(launching()){notice_=Notice::UnderMin;phase_=Phase::Ready;}}
  // A launch while the set is open. Unmeasured: the drill scores the tilt
  // and this pull's was not captured, so it does not count either way.
  Verdict launch(const Launch &l,uint32_t now) {
    if(!drill_ || (phase_!=Phase::Ready && phase_!=Phase::Result) || finished())return Verdict::Ignored;
    if(!std::isfinite(l.rpm) || l.rpm<=0)return Verdict::Ignored;
    const Target &t=drill_->target;
    if(t.needsMotion() && !l.motion){notice_=Notice::NoTilt;phase_=Phase::Ready;return Verdict::Unmeasured;}
    notice_=Notice::None;
    const float first=count_?reps_[0].rpm:l.rpm;
    Rep r;r.rpm=l.rpm;r.motion=l.motion;
    r.tilt=l.motion?std::round(l.tilt):0;r.turn=l.motion?std::round(l.turn):0;
    r.power=std::round(percent(l.rpm,base_));r.off=std::round((l.rpm-first)*100.0f/first);
    r.tiltMark=t.tilt.mark(r.tilt);
    // Without a base there is nothing to be a share of: the power is not scored.
    if(base_>0)r.powerMark=t.power.mark(r.power);
    if(t.turn)r.turnMark=r.turn>float(t.turn)?Mark::High:Mark::Hit;
    if(t.match)r.matchMark=r.off>float(t.match)?Mark::High:r.off<-float(t.match)?Mark::Low:Mark::Hit;
    reps_[count_++]=r;phase_=Phase::Result;resultAt_=now;
    return Verdict::Counted;
  }
  // Each loop pass: true when the screen changes (a result timing out).
  bool tick(uint32_t now) {
    if(phase_!=Phase::Result || finished() || uint32_t(now-resultAt_)<RESULT_MS)return false;
    advance();return true;
  }
private:
  void clear(){count_=0;notice_=Notice::None;resultAt_=0;for(auto &r:reps_)r=Rep{};}
  const Drill *drill_=nullptr;
  float base_=0,floor_=0;
  Rep reps_[MAX_REPS]{};
  uint32_t resultAt_=0;
  uint8_t count_=0,page_=0;
  Phase phase_=Phase::Brief;
  Notice notice_=Notice::None;
};

// What the stick keeps: the power base and each drill's best stars and
// finished sets, by drill id. One small NVS record (training_setting.h).
struct Progress {
  static constexpr unsigned SLOTS=16,IMAGE_BYTES=3+2*SLOTS;
  static constexpr uint8_t VERSION=1;
  uint16_t base=0;
  uint8_t best[SLOTS]={},sets[SLOTS]={};
  unsigned stars(unsigned id)const{return id<SLOTS?best[id]:0;}
  // A finished set. True when the record changed.
  bool finish(unsigned id,unsigned starsWon) {
    if(id>=SLOTS)return false;
    bool changed=false;
    if(sets[id]<255){++sets[id];changed=true;}
    if(starsWon>best[id] && starsWon<=STARS){best[id]=uint8_t(starsWon);changed=true;}
    return changed;
  }
  bool setBase(float rpm) {
    if(!std::isfinite(rpm) || rpm<1000 || rpm>65000)return false;
    const uint16_t value=uint16_t(std::lround(rpm));
    if(value==base)return false;
    base=value;return true;
  }
  void encode(uint8_t *image)const {
    image[0]=VERSION;image[1]=uint8_t(base);image[2]=uint8_t(base>>8);
    for(unsigned i=0;i<SLOTS;++i){image[3+i]=best[i];image[3+SLOTS+i]=sets[i];}
  }
  static bool decode(const uint8_t *image,size_t length,Progress &out) {
    if(length!=IMAGE_BYTES || image[0]!=VERSION)return false;
    Progress p;p.base=uint16_t(image[1]|(uint16_t(image[2])<<8));
    if(p.base && p.base<1000)return false;
    for(unsigned i=0;i<SLOTS;++i) {
      p.best[i]=image[3+i];p.sets[i]=image[3+SLOTS+i];
      if(p.best[i]>STARS || (p.best[i] && !p.sets[i]))return false;
    }
    out=p;return true;
  }
  bool operator==(const Progress &o)const{return base==o.base && !std::memcmp(best,o.best,SLOTS) && !std::memcmp(sets,o.sets,SLOTS);}
};
}

#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>

// Training (docs/FIRMWARE_TRAINING.md): drills that teach a launch. A drill
// asks for a set of launches and marks each one on what the stick measures:
// the launch RPM, the launcher's tilt as the Bey leaves it, and how far the
// launcher turned through the pull. Where the Bey lands, how high it was
// launched and how it travels are not measured: the player judges those.
// While Training's page is up it is armed: every launch is marked, on the
// open set or, after a finished one, as the first of the next.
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
  constexpr bool operator==(const Band &o)const{return min==o.min && max==o.max;}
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
  constexpr bool operator==(const Target &o)const{return tilt==o.tilt && power==o.power && turn==o.turn && match==o.match;}
};
// SETS_BASE: its fastest launch becomes the power base. OWN: the player's own
// drill, any of whose targets may be off and which earns no stars.
enum Flag:uint8_t {SETS_BASE=1,OWN=2};
// SET: the launches of a standard set, the fewest that earn stars.
static constexpr unsigned SET=5,MAX_REPS=8,STARS=3;
struct Drill {
  uint8_t id;            // The saved records' slot: never reused for another launch.
  const char *name;      // The list row and the heading.
  const char *cue;       // The launch in a few words, one line of the launch page.
  Target target;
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

// Whether the last pull was made for the drill that is open. That is settled
// as the pull is accepted: its motion arrives up to three seconds after it (a
// retried capture), and by then the player may have left the page, come back
// to the same set, or chosen another drill or other targets, which are another
// set. One made just before they left the page still counts.
struct Window {
  bool open=false,mine=false;
  uint8_t drill=0,pulled=0;
  uint64_t sinceUs=0,untilUs=0;
  // Each loop pass: whether Training's page is up, and how many drills were
  // opened so far (Controls::State::drillsOpened).
  void track(bool up,uint8_t opened,uint64_t nowUs) {
    if(up && (!open || opened!=drill))sinceUs=nowUs;
    if(!up && open)untilUs=nowUs;
    open=up;drill=opened;
  }
  // A pull is accepted, moments after it ended.
  void pull(uint64_t endUs){mine=endUs>=sinceUs && (open || endUs<=untilUs);pulled=drill;}
  // As it is marked: for the drill open by now, which a press later in the
  // same loop pass than track() may just have opened.
  bool holds(uint8_t opened)const{return mine && pulled==opened;}
};

// One drill being played: its launches, each shown as a result for a moment,
// then the set's summary.
class Run {
public:
  enum class Phase:uint8_t {Ready,Result,Summary};
  enum class Verdict:uint8_t {Ignored,Counted,Unmeasured};
  // Why the last pull was not a launch of the set: its tilt was not
  // captured, or it was slower than Min RPM (which records nothing).
  enum class Notice:uint8_t {None,NoTilt,UnderMin};
  // A result stays this long, or until A or the next launch.
  static constexpr uint32_t RESULT_MS=4000;
  // A summary that came up by itself takes no press for this long: one meant
  // for the result it replaced must not open the next drill.
  static constexpr uint32_t SETTLE_MS=700;
  // Opens a new set, ready for its first launch. target and reps: what the
  // player plays it with; ranked: the drill's own targets in a full set, which
  // is what its stars are for. base: the player's power base in RPM (zero:
  // none yet).
  void open(const Drill &drill,const Target &target,unsigned reps,bool ranked,float base) {
    drill_=&drill;target_=target;of_=uint8_t(std::min(std::max(reps,1u),MAX_REPS));ranked_=ranked;
    base_=base>0 && std::isfinite(base)?base:0;clear();
  }
  void close(){drill_=nullptr;clear();}
  bool active()const{return drill_!=nullptr;}
  const Drill &drill()const{return *drill_;}
  const Target &target()const{return target_;}
  bool ranked()const{return ranked_;}
  Phase phase()const{return phase_;}
  float base()const{return base_;}
  // Min RPM, below which the stick records no launch. The stick's as it is
  // now, not the set's: the phone can move it while one is open. True when it did.
  float floor()const{return floor_;}
  bool setFloor(float rpm){if(rpm==floor_)return false;floor_=rpm;return true;}
  // The power target in RPM as the player can meet it: never below Min RPM.
  unsigned lowRpm()const{return std::max(rpmAt(target_.power.min,base_),floorRpm());}
  unsigned highRpm()const{return std::max(rpmAt(target_.power.max,base_),floorRpm());}
  // Min RPM hides the launches this drill asks for: the slowest one the stick
  // records is already marked as too hard.
  bool floored()const{return drill_ && base_>0 && target_.power.mark(powerOf(floor_))==Mark::High;}
  unsigned count()const{return count_;}
  unsigned reps()const{return drill_?of_:0;}
  const Rep &rep(unsigned i)const{return reps_[i<count_?i:0];}
  const Rep &last()const{return reps_[count_?count_-1:0];}
  Notice notice()const{return notice_;}
  bool finished()const{return drill_ && count_>=of_;}
  // A press on the summary is the summary's.
  bool settled()const{return phase_!=Phase::Summary || settled_;}
  unsigned hits()const{unsigned n=0;for(unsigned i=0;i<count_;++i)n+=reps_[i].hit();return n;}
  // Zero for a set that is not ranked: it won none.
  unsigned stars()const{return finished() && ranked_?Training::stars(hits(),of_):0;}
  float bestRpm()const{float best=0;for(unsigned i=0;i<count_;++i)best=std::max(best,reps_[i].rpm);return best;}
  float meanRpm()const{if(!count_)return 0;double sum=0;for(unsigned i=0;i<count_;++i)sum+=reps_[i].rpm;return float(sum/count_);}
  // The mean tilt of the launches whose tilt was captured; false without one.
  bool meanTilt(float &degrees)const {
    double sum=0;unsigned n=0;
    for(unsigned i=0;i<count_;++i)if(reps_[i].motion){sum+=reps_[i].tilt;++n;}
    if(!n)return false;
    degrees=float(sum/n);return true;
  }
  // A on a result: on to the next launch, or to the summary.
  void advance(){if(phase_==Phase::Result){phase_=finished()?Phase::Summary:Phase::Ready;settled_=true;}}
  // A pull slower than Min RPM while the set is open: nothing was recorded.
  void underMin(){if(drill_ && !finished()){notice_=Notice::UnderMin;phase_=Phase::Ready;}}
  // A launch of the open set. Unmeasured: the drill scores the tilt and this
  // pull's was not captured, so it does not count either way.
  Verdict launch(const Launch &l,uint32_t now) {
    if(!drill_ || finished() || !std::isfinite(l.rpm) || l.rpm<=0)return Verdict::Ignored;
    const Target &t=target_;
    if(t.needsMotion() && !l.motion){notice_=Notice::NoTilt;phase_=Phase::Ready;return Verdict::Unmeasured;}
    notice_=Notice::None;
    const float first=count_?reps_[0].rpm:l.rpm;
    Rep r;r.rpm=l.rpm;r.motion=l.motion;
    r.tilt=l.motion?std::round(l.tilt):0;r.turn=l.motion?std::round(l.turn):0;
    r.power=powerOf(l.rpm);r.off=std::round((l.rpm-first)*100.0f/first);
    r.tiltMark=t.tilt.mark(r.tilt);
    // Without a base there is nothing to be a share of: the power is not scored.
    if(base_>0)r.powerMark=t.power.mark(r.power);
    if(t.turn)r.turnMark=r.turn>float(t.turn)?Mark::High:Mark::Hit;
    if(t.match)r.matchMark=r.off>float(t.match)?Mark::High:r.off<-float(t.match)?Mark::Low:Mark::Hit;
    reps_[count_++]=r;phase_=Phase::Result;shownAt_=now;
    return Verdict::Counted;
  }
  // Each loop pass: true when the screen changes (a result timing out).
  bool tick(uint32_t now) {
    if(phase_==Phase::Summary && !settled_ && uint32_t(now-shownAt_)>=SETTLE_MS)settled_=true;
    if(phase_!=Phase::Result || uint32_t(now-shownAt_)<RESULT_MS)return false;
    advance();settled_=false;shownAt_=now;return true;
  }
private:
  // A launch's power as it is shown and marked.
  float powerOf(float rpm)const{return std::round(percent(rpm,base_));}
  unsigned floorRpm()const{return unsigned(std::lround(floor_));}
  void clear(){count_=0;phase_=Phase::Ready;notice_=Notice::None;shownAt_=0;settled_=true;for(auto &r:reps_)r=Rep{};}
  const Drill *drill_=nullptr;
  Target target_{};
  float base_=0,floor_=0;
  Rep reps_[MAX_REPS]{};
  uint32_t shownAt_=0;
  uint8_t count_=0,of_=0;
  bool ranked_=false,settled_=true;
  Phase phase_=Phase::Ready;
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
  // What was played on a record of its own joins the one kept from before.
  void join(const Progress &kept) {
    if(!base)base=kept.base;
    for(unsigned i=0;i<SLOTS;++i){best[i]=std::max(best[i],kept.best[i]);sets[i]=uint8_t(std::min(255,sets[i]+kept.sets[i]));}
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

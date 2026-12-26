// Every screen the theme editor previews and the host render check pins,
// composed the way LaunchLabMini.ino's draw() composes them, from the
// firmware's own drawing code and M5GFX. Shared by the host renderer
// (ui_render.cpp) and the browser build (ui_wasm.cpp).
#pragma once
#include <cstdint>
#include <cstring>
#include "controls_ui.h"
#include "splash_screen.h"
#include "practice_ui.h"
#include "motion_ui.h"
#include "screens_ui.h"
#include "best_effect_ui.h"
#include "milestones.h"
#include "theme_library.h"
#include "brightness.h"
#include "power_status.h"
#include "rpm_estimator.h"
#include "mic_view_ui.h"
#include "battle_ui.h"
#include "training_ui.h"
#include "analysis_ui.h"
#include "analysis_result_ui.h"
#include "spin_history_ui.h"
#include "spin_fixture.h"

namespace UiCatalog {
constexpr int WIDTH=135,HEIGHT=240;
// What the screen shows: its colors, the selected theme ID and the name the
// Theme rows show for it.
struct Look {
  Palette::Colors colors;
  Appearance::Theme theme=Appearance::Theme::Classic;
  const char *name="Pegasus Cyan";
};
struct Screen {const char *id;const char *title;};
inline constexpr Screen SCREENS[]={
  {"main","Main"},{"main-tilted","Main, tilted"},{"main-idle","Main, new session"},{"main-too-slow","Main, a pull below Min RPM"},{"main-charging","Main, charging"},{"main-idle-charging","Main, new session, charging"},
  {"recap","Recap"},{"recap-best","Recap, new best (Orbit)"},{"recap-flames","Best: Flames"},{"recap-sparkles","Best: Sparkles"},
  {"recap-shockwave","Best: Shockwave"},{"recap-lightning","Best: Lightning"},{"recap-slash","Best: Slash"},
  {"recap-milestone","Recap, 12K milestone (Flames)"},{"recap-demo","Recap demo"},{"recap-capturing","Recap, capturing"},
  {"menu","Menu"},{"menu-battery-low","Menu, battery low"},{"menu-charging","Menu, charging"},{"menu-settings","Menu, Settings"},{"menu-wear-check","Menu, String wear check"},
  {"settings","Settings"},{"settings-launches","Settings, second page"},{"settings-more","Settings, last page"},
  {"bluetooth","Bluetooth, off"},{"bluetooth-enable","Bluetooth, experimental notice"},{"bluetooth-on","Bluetooth, on with a phone"},{"bluetooth-failed","Bluetooth, the radio did not start"},
  {"bluetooth-forget","Bluetooth, forget phones"},{"bluetooth-pair","Bluetooth, pairing number"},
  {"bluetooth-beyblade-x","Bluetooth, Beyblade X page"},{"bluetooth-beyblade-x-held","Bluetooth, Beyblade X, pass button held"},
  {"theme-editor","Theme editor"},{"effect-editor","Best effect editor"},{"celebrate-editor","Celebrate editor"},
  {"battery-icon-editor","Battery icon editor, Off"},{"min-rpm-editor","Min RPM editor, 10000"},
  {"splash-editor","Splash screen editor"},{"splash-editor-off","Splash screen editor, Off"},{"splash-editor-picture","Splash screen editor, My picture"},{"splash","Splash screen, LaunchLab"},{"splash-picture","Splash screen, a picture"},
  {"history","Launches"},{"history-older","Launches, an older session"},{"pull-trend","Launch trend"},{"session-trend","Session trend"},{"history-empty","History, empty"},
  {"battery","Device"},{"battery-low","Device, battery low"},{"hold","Hold to enter tournament"},
  {"wipe","Wipe all"},{"wear-check","Wear check"},{"wear-check-retry","Wear check, retry level"},
  {"wear-check-down","Wear check, string down"},{"wear-check-wait","Wear check, rearming"},
  {"wear-check-hold","Wear check, hold"},{"wear-check-let-go","Wear check, let go"},
  {"wear-check-early","Wear check, let go early"},{"wear-check-missed","Wear check, not measured"},{"wear-check-flip","Wear check, flip"},{"wear-check-sidecar","Wear check, Sidecar mount"},{"wear-check-mount-hint","Wear check, other Mounting"},{"wear-check-no-imu","Wear check, no tilt"},
  {"wear-check-result","Wear check result"},{"tournament","Tournament"},{"tournament-rpm","Tournament RPM"},{"tournament-rpm-high","Tournament RPM, five digits"},{"diagnostics","Signal diagnostics"},
};
constexpr unsigned COUNT=sizeof(SCREENS)/sizeof(SCREENS[0]);

namespace detail {
// The corner battery on the catalog's screens: a fixed reading, so no pinned
// frame moves with the host.
inline ControlsUI::CornerBattery corner(int percent=72,bool charging=false){return ControlsUI::cornerBattery(true,percent,charging);}
// The device's 't' history demo, value for value.
inline const PracticeHistory &demoHistory() {
  static PracticeHistory h;static bool made=false;
  if(!made) {
    uint32_t count=0;
    for(unsigned session=0;session<18;++session) {
      h.newSession();
      for(unsigned i=0;i<12;++i)h.accept(++count,true,4200+session*130+float(int(i%5)-2)*260+i*35,session*900000+i*20000);
    }
    made=true;
  }
  return h;
}
// A picture with every palette entry, an edge on each side and nothing symmetric
// about it: a turned, mirrored or shifted one shows.
inline Splash::Image demoPicture() {
  static uint8_t bytes[Splash::MAX_IMAGE_BYTES];
  constexpr unsigned N=Splash::MAX_COLORS;
  for(unsigned i=0;i<N;++i){const uint16_t color=uint16_t((i*31/(N-1))<<11|(63-i*63/(N-1))<<5|(i*7%32));bytes[2*i]=uint8_t(color);bytes[2*i+1]=uint8_t(color>>8);}
  for(unsigned y=0;y<Splash::HEIGHT;++y)for(unsigned x=0;x<Splash::WIDTH;++x)
    bytes[2*N+y*Splash::WIDTH+x]=!x || !y || x+1==Splash::WIDTH || y+1==Splash::HEIGHT?uint8_t(N-1):x<40 && y<40?0:uint8_t((x+y*2)*N/(Splash::WIDTH+2*Splash::HEIGHT));
  return Splash::Image::of(bytes,sizeof(bytes),N);
}
inline const LaunchMotion::Trace &demoTrace() {
  static LaunchMotion::Trace t;static bool made=false;
  if(!made){MotionUI::makeDemo(t,false);made=true;}
  return t;
}
// The recap a celebration draws on: the demo pull at another RPM.
inline const LaunchMotion::Trace &demoTrace(float rpm) {
  static LaunchMotion::Trace t;t=demoTrace();t.rpm=rpm;return t;
}
}

// The wear check `id` shows: its session, the raw tilt and the one drawn.
inline void wearCheck(lgfx::LGFX_Sprite &g,const char *id,bool flip) {
  using WearCheck::Tilt;
  auto is=[&](const char *name){return !std::strcmp(id,name);};
  WearCheck::Session wear;uint32_t launch=0;
  const Tilt level{true,1.2f,.03f,-.02f},down{true,88.6f,.12f,.99f},up{true,89.1f,-.08f,-1.0f};
  auto pull=[&](float rpm,const Tilt &t){wear.observePull(++launch,true,rpm,t);};
  Tilt shown{true,3.4f,.08f,.06f};
  // The steps of a pull: the string out (marks), held still, let go.
  uint64_t t=1000000;uint32_t turns=0;
  auto marks=[&]{t+=WearCheck::STILL_US;wear.observeOptics(t,turns+=WearCheck::RUN_TURNS,true);};
  auto still=[&](uint64_t us,bool ready){t+=us;wear.observeOptics(t,turns,ready);};
  wear.observeOptics(t,turns,true);
  if(is("wear-check-retry")){pull(3259,level);pull(3301,Tilt{true,21.5f,.6f,.4f});shown={true,17.8f,.48f,.33f};}
  else if(is("wear-check-wait")){pull(3259,level);shown=level;}
  else if(is("wear-check-mount-hint")) {
    // A Sidecar install measured as Top: 90 degrees off here, level there.
    shown={true,89.6f,0.99f,.05f};
    for(uint32_t ms:{1000u,1000u+WearCheck::MOUNT_HINT_MS})wear.observeMount(ms,shown,Tilt{true,0.6f,.01f,.01f});
  }
  else if(is("wear-check-hold")){pull(3259,level);marks();still(400000,false);}
  else if(is("wear-check-let-go")){pull(3259,level);marks();still(WearCheck::HOLD_US,true);}
  else if(is("wear-check-early")){pull(3259,level);marks();still(400000,false);marks();}
  else if(is("wear-check-missed")){pull(3259,level);marks();still(WearCheck::HOLD_US,true);marks();still(WearCheck::MISSED_US,true);}
  else if(is("wear-check-down")){for(float r:{3259.f,3240.f,3278.f})pull(r,level);pull(2029,down);pull(2048,down);shown={true,84.3f,.2f,.98f};}
  else if(is("wear-check-flip")) {
    for(float r:{3259.f,3240.f,3278.f})pull(r,level);
    for(float r:{2029.f,2010.f,2048.f})pull(r,down);
    pull(2031,down);shown=down;
  }
  else if(is("wear-check-no-imu")){wear.observePull(++launch,false,0,level);shown=Tilt{};}
  else if(is("wear-check-result")) {
    for(float r:{3259.f,3240.f,3278.f})pull(r,level);
    for(float r:{2029.f,2010.f,2048.f})pull(r,down);
    for(float r:{3680.f,3701.f,3722.f})pull(r,up);
  }
  Tilt drawn=shown;
  drawn.right*=DisplayOrientation::axisSign(flip);drawn.down*=DisplayOrientation::axisSign(flip);
  ControlsUI::wearCheck(g,wear,shown,drawn,!is("wear-check-wait"),is("wear-check-sidecar")?"Sidecar mount":"Top mount");
}

// The recap with a celebration `elapsed` ms in: the frame the device draws
// for a pull of `rpm` labelled `badge` (NEW BEST, a milestone, or none).
inline void celebration(lgfx::LGFX_Sprite &g,const Palette::Colors &c,bool flip,float rpm,const char *badge,Appearance::Effect effect,uint32_t elapsed) {
  ControlsUI::colors=c;
  g.fillScreen(c.background);g.setTextDatum(top_center);g.setTextColor(c.text,c.background);
  const auto &trace=detail::demoTrace(rpm);
  MotionUI::feedback(g,trace,false,false,MotionReplay::playbackProgress(trace,elapsed),flip,c,badge,MotionUI::demoCurve(rpm));
  ControlsUI::footer(g,"A Main  B Menu");
  static BestEffectUI::Renderer renderer;
  renderer.draw({static_cast<uint16_t *>(g.getBuffer()),WIDTH,HEIGHT},effect,elapsed,c.accent,BestEffectUI::Renderer::Anchor(),c.background);
}

// The battle cards and the Battles pages: pinned by the render check, and not
// in the theme preview, which shows SCREENS.
inline constexpr Screen BATTLE_SCREENS[]={
  {"menu-battles","Menu, Battles"},{"battle-versus","Battle, open"},{"battle-versus-slower","Battle, the slower launch"},
  {"battle-versus-wide","Battle, long name and five digits"},{"battle-versus-skip","Battle, hold B to skip"},
  {"battle-versus-start","Battle, a match starts"},{"battle-versus-match-point","Battle, match point"},{"battle-versus-long","Battle, first to 7"},
  {"battle-versus-five","Battle, first to 5"},{"battle-versus-fifteen","Battle, first to 15"},
  {"battle-pick-won","Battle, won by"},{"battle-pick-lost","Battle, lost by"},{"battle-pick-none","Battle, take a result back"},
  {"battle-result-win","Battle result, win"},{"battle-result-loss","Battle result, loss being told"},
  {"battle-result-match","Battle result, match won"},{"battle-result-match-lost","Battle result, match lost"},
  {"battle-result-void","Battle result, both claimed"},{"battle-result-later","Battle result, rival out of reach"},
  {"battle-result-match-point","Battle result, now match point"},{"battle-result-long","Battle result, first to 7"},
  {"battle-result-long-match","Battle result, first to 7 won"},{"battle-result-fifteen","Battle result, first to 15"},
  {"battles","Battles"},{"battles-off","Battles, off"},{"battles-bluetooth","Battles, Bluetooth off"},{"battles-rival","Battles, a rival row"},
  {"battles-match","Battles, match length"},{"battles-match-long","Battles, first to 5"},
  {"battles-more","Battles, second page"},{"battles-back","Battles, Back"},{"rival","Rival"},{"rival-new","Rival, no result yet"},
};
constexpr unsigned BATTLE_COUNT=sizeof(BATTLE_SCREENS)/sizeof(BATTLE_SCREENS[0]);
inline void battleScreen(lgfx::LGFX_Sprite &g,unsigned index,const Look &look,bool flip) {
  using Battle::Outcome;using Battle::Finish;
  const auto &c=look.colors;
  ControlsUI::colors=c;
  const char *id=BATTLE_SCREENS[index].id;
  auto is=[&](const char *name){return !std::strcmp(id,name);};
  auto prefix=[&](const char *name){return !std::strncmp(id,name,std::strlen(name));};
  g.fillScreen(c.background);g.setTextDatum(top_center);g.setTextColor(c.text,c.background);
  if(is("menu-battles")){ControlsUI::list(g,"Menu",ControlsUI::MENU,Controls::MENU_COUNT,Controls::BATTLES_ROW,Controls::MENU_GROUPS);ControlsUI::cornerBattery(g,detail::corner(),true);return;}
  // A stick with some history: Kai most of all, the others in passing.
  const uint32_t KAI=0xd5d21001,MAX=0x9fd52002,LONG=0x1d043003,NEW=0xb1e23c11;
  Battle::Book book;uint16_t tag=0;
  // Each battle takes the next two tags, mine first (one statement each: the
  // order of a call's arguments is unspecified).
  auto begin=[&](uint32_t id,uint16_t mine,uint16_t theirs,uint8_t matchTo=Battle::MATCH_SHORT){
    const uint16_t myTag=++tag;const uint16_t theirTag=++tag;book.begin(id,myTag,theirTag,mine,theirs,matchTo);};
  auto battle=[&](uint32_t id,uint16_t mine,uint16_t theirs,Outcome o,Finish f){begin(id,mine,theirs);if(o!=Outcome::None)book.claim(id,o,f);};
  battle(MAX,5980,6105,Outcome::Lost,Finish::Over);battle(MAX,6230,6012,Outcome::Won,Finish::Spin);book.rename(MAX,"Max");
  battle(LONG,6100,11250,Outcome::Lost,Finish::Xtreme);book.rename(LONG,"SixteenCharsLong");
  battle(NEW,6050,5400,Outcome::None,Finish::Spin);
  // Kai: a match won 4 - 1, and 2 - 1 into the next.
  const struct {Outcome outcome;Finish finish;} kai[]={{Outcome::Won,Finish::Xtreme},{Outcome::Lost,Finish::Spin},{Outcome::Won,Finish::Spin},
    {Outcome::Won,Finish::Over},{Outcome::Lost,Finish::Spin}};
  for(unsigned i=0;i<5;++i)battle(KAI,uint16_t(6000+i*31),uint16_t(6200-i*47),kai[i].outcome,kai[i].finish);
  book.rename(KAI,"Kai");
  if(prefix("battles")) {
    if(is("battles-more"))for(uint32_t i=0;i<5;++i){battle(0x70000000u+i,6000,5900,Outcome::Won,Finish::Spin);}
    const unsigned row=is("battles-rival")?BattleUI::FIRST_RIVAL_ROW:prefix("battles-match")?BattleUI::MATCH_ROW:is("battles-more")?8:
      is("battles-back")?book.count()+BattleUI::FIRST_RIVAL_ROW:0;
    BattleUI::battles(g,book,row,!is("battles-bluetooth"),!is("battles-off"),is("battles-match-long")?5:Battle::MATCH_SHORT);
    ControlsUI::cornerBattery(g,detail::corner());return;
  }
  if(is("rival")){BattleUI::rival(g,*book.find(KAI));return;}
  if(is("rival-new")){BattleUI::rival(g,*book.find(NEW));return;}
  // Zed: first to 7, 4 - 2 into the match.
  const uint32_t ZED=0x2e0d4004;
  for(auto o:{Outcome::Won,Outcome::Lost,Outcome::Won}){begin(ZED,6100,6000,Battle::MATCH_LONG);book.claim(ZED,o,Finish::Over);}
  book.rename(ZED,"Zed");
  // Ada: first to 5, 3 - 1. Noa: first to 15, 9 - 6, too long for dots on the battle card.
  const uint32_t ADA=0x3f1a5005,NOA=0x4e2b6006;
  for(auto o:{Outcome::Won,Outcome::Lost,Outcome::Won}){begin(ADA,6100,6000,5);book.claim(ADA,o,o==Outcome::Lost?Finish::Spin:book.find(ADA)->matchMe?Finish::Spin:Finish::Over);}
  book.rename(ADA,"Ada");
  for(unsigned i=0;i<5;++i){begin(NOA,6100,6000,Battle::MATCH_MAX);book.claim(NOA,i&1?Outcome::Lost:Outcome::Won,Finish::Xtreme);}
  book.rename(NOA,"Noa");
  // The battle on screen: against Kai, 2 - 1 into the match.
  if(is("battle-versus-match-point"))battle(KAI,6100,6000,Outcome::Won,Finish::Spin);
  if(is("battle-versus-start"))battle(KAI,6100,6000,Outcome::Won,Finish::Spin),battle(KAI,6100,6000,Outcome::Won,Finish::Spin);
  begin(KAI,is("battle-versus-slower")?5870:6420,5980);
  uint32_t rival=KAI;
  if(is("battle-versus-wide")){begin(LONG,12480,11250);rival=LONG;}
  if(prefix("battle-versus-long") || prefix("battle-result-long")){begin(ZED,6380,6215,Battle::MATCH_LONG);rival=ZED;}
  if(is("battle-versus-five")){begin(ADA,6380,6215,5);rival=ADA;}
  if(is("battle-versus-fifteen") || is("battle-result-fifteen")){begin(NOA,6380,6215,Battle::MATCH_MAX);rival=NOA;}
  if(prefix("battle-versus")) {
    BattleUI::versus(g,c,"Ready",ScreensUI::Tone::Ready,*book.find(rival));
    ScreensUI::level(g,c,WIDTH/2,StickS3Level::forDisplay({StickS3Level::State::Valid,1.4f,.2f,-.35f},flip));
    ControlsUI::footer(g,"A Won  B Lost");
    if(is("battle-versus-skip"))ControlsUI::hold(g,"Skip battle",600,1000);
    return;
  }
  if(is("battle-pick-won")){BattleUI::picker(g,c,*book.find(rival),Outcome::Won,Finish::Spin);return;}
  if(is("battle-pick-lost")){BattleUI::picker(g,c,*book.find(rival),Outcome::Lost,Finish::Burst);return;}
  if(is("battle-pick-none")){book.claim(KAI,Outcome::Won,Finish::Spin);BattleUI::picker(g,c,*book.find(rival),Outcome::Won,Finish::Xtreme,true,true);return;}
  auto told=BattleUI::Told::Agreed;
  if(is("battle-result-win"))book.claim(KAI,Outcome::Won,Finish::Spin);
  else if(is("battle-result-loss")){book.claim(KAI,Outcome::Lost,Finish::Burst);told=BattleUI::Told::Telling;}
  else if(is("battle-result-match"))book.claim(KAI,Outcome::Won,Finish::Xtreme);
  else if(is("battle-result-match-lost")){book.claim(KAI,Outcome::Lost,Finish::Xtreme);}
  else if(is("battle-result-void")){Battle::Claim both;both.rev=1;both.outcome=Outcome::Void;book.merge(KAI,book.find(KAI)->theirTag,both);}
  else if(is("battle-result-later")){book.claim(KAI,Outcome::Won,Finish::Over);told=BattleUI::Told::Later;}
  else if(is("battle-result-match-point"))book.claim(KAI,Outcome::Won,Finish::Spin);
  else if(is("battle-result-long"))book.claim(ZED,Outcome::Lost,Finish::Burst);
  else if(is("battle-result-long-match"))book.claim(ZED,Outcome::Won,Finish::Xtreme);
  else if(is("battle-result-fifteen"))book.claim(NOA,Outcome::Won,Finish::Over);
  BattleUI::result(g,c,*book.find(rival),told);
}
// Training's pages, reached through the navigation the device uses: the Menu
// on its row, the launch page as it opens for every drill (so each cue and
// target is seen as the device draws it) and in each state, results,
// summaries, the list of drills and the targets. Pinned by the render check,
// and not in the theme preview.
struct TrainingScreen {char id[32];char title[48];};
inline constexpr Screen TRAINING_SCREENS[]={
  {"menu-training","Menu, Training"},
  {"training-new","Training, a new player"},
  {"training-off","Training, tilted off target"},{"training-wait","Training, detector rearming"},
  {"training-no-tilt","Training, no tilt"},{"training-again","Training, tilt not read"},{"training-under","Training, a pull under Min RPM"},
  {"training-floored","Training, Min RPM over the target"},{"training-set","Training, two launches in"},{"training-match-set","Training, matching the first launch"},
  {"training-moved","Training, the player's targets"},{"training-eight","Training, eight launches"},{"training-own-off","Training, My drill without tilt"},
  {"training-hit","Result, a hit"},{"training-miss","Result, tilted too far"},{"training-miss-power","Result, too soft"},
  {"training-miss-match","Result, off the first launch"},{"training-last","Result, the last launch, rearming"},
  {"training-stars","Summary, three stars"},{"training-one","Summary, one star, a better best"},{"training-none","Summary, no stars"},
  {"training-fastest","Summary, Full power's fastest"},{"training-hits","Summary, the player's targets"},{"training-short","Summary, a short set"},
  {"drills-new","Drills, nothing played"},{"drills","Drills, stars won"},{"drills-long","Drills, the longest name"},{"drills-own","Drills, My drill"},
  {"targets","Targets, tilt"},{"targets-power","Targets, power"},{"targets-launches","Targets, launches"},{"targets-done","Targets, Done"},
  {"targets-band","Targets, a power band"},{"targets-match","Targets, match"},{"targets-moved","Targets, moved"},{"targets-reset","Targets, Reset"},
  {"targets-off","Targets, My drill without tilt"},
};
inline constexpr unsigned TRAINING_FIXED=sizeof(TRAINING_SCREENS)/sizeof(TRAINING_SCREENS[0]);
inline constexpr unsigned TRAINING_COUNT=TRAINING_FIXED+Training::DRILL_COUNT;
inline TrainingScreen trainingName(unsigned index) {
  TrainingScreen out{};
  if(index<TRAINING_FIXED){snprintf(out.id,sizeof(out.id),"%s",TRAINING_SCREENS[index].id);snprintf(out.title,sizeof(out.title),"%s",TRAINING_SCREENS[index].title);return out;}
  const Training::Drill &d=Training::drill(index-TRAINING_FIXED);
  snprintf(out.id,sizeof(out.id),"launch-%02u",unsigned(d.id));snprintf(out.title,sizeof(out.title),"Training, %s",d.name);
  return out;
}
inline void trainingScreen(lgfx::LGFX_Sprite &g,unsigned index,const Look &look,bool flip) {
  const auto &c=look.colors;
  ControlsUI::colors=c;
  const TrainingScreen named=trainingName(index);const char *id=named.id;
  auto is=[&](const char *name){return !std::strcmp(id,name);};
  auto prefix=[&](const char *name){return !std::strncmp(id,name,std::strlen(name));};
  g.fillScreen(c.background);g.setTextDatum(top_center);g.setTextColor(c.text,c.background);
  if(is("menu-training")){ControlsUI::list(g,"Menu",ControlsUI::MENU,Controls::MENU_COUNT,Controls::TRAINING_ROW,Controls::MENU_GROUPS);ControlsUI::cornerBattery(g,detail::corner(),true);return;}
  // A player part of the way in: three, two and one star.
  enum {FULL,FLAT,SOFT,AGAIN,TILT,OWN=Training::DRILL_COUNT-1};
  Controls::State s;Training::Progress progress;
  const bool fresh=std::strstr(id,"-new");
  if(!fresh)for(unsigned i=0;i<3;++i)progress.finish(Training::drill(i).id,3-i);
  auto choose=[&](unsigned drill){s.training.last=Training::drill(drill).id;};
  // The player's choices, by the presses that make them.
  auto turn=[&](unsigned row,unsigned times,bool back=false){s.targetRow=uint8_t(row);while(times--){if(back)s.holdA();else s.tapA();}};
  choose(is("training-new") || is("drills-new") || is("training-fastest")?FULL:is("training-floored") || is("targets-band")?SOFT:
    prefix("training-match") || is("training-miss-match") || is("targets-match")?AGAIN:is("drills-long")?9:
    is("training-own-off") || is("targets-off") || is("drills-own")?OWN:prefix("launch-")?index-TRAINING_FIXED:FLAT);
  if(is("training-floored"))s.run.setFloor(7000);
  s.page=Controls::Page::Menu;s.menu=Controls::TRAINING_ROW;s.tapA();
  const bool own=is("training-moved") || is("training-hits") || is("targets-moved") || is("targets-reset");
  if(own || is("training-eight") || is("training-short") || is("training-own-off") || prefix("targets")) {
    s.tapA();  // the Targets page
    if(own){turn(0,2);turn(1,2);}
    if(is("training-eight"))turn(2,1);
    if(is("training-short"))turn(2,1,true);
    if(is("training-own-off") || is("targets-off"))turn(0,1,true),turn(0,3,true);
    s.targetRow=is("targets-power") || is("targets-band") || is("targets-moved")?1:is("targets-launches")?2:is("targets-done") || is("targets-reset")?3:0;
    if(prefix("targets")){TrainingUI::targets(g,s);ControlsUI::cornerBattery(g,detail::corner());return;}
    s.holdB();
  }
  if(prefix("drills")) {
    s.tapB();TrainingUI::drills(g,progress,s.drillRow);ControlsUI::cornerBattery(g,detail::corner());return;
  }
  // Launches by what they do against the drill's target.
  const Training::Target &t=s.run.target();const unsigned of=s.run.reps();
  const float inTilt=float(t.tilt.min)+2.0f,inPower=(t.power.scored()?float(t.power.min):6000)+430;
  auto launch=[&](float rpm,bool motion,float tilt){s.trainingLaunch({rpm,motion,tilt,4.0f},0);};
  auto hit=[&](float more=0){launch(inPower+more,true,inTilt);};
  auto tiltedOff=[&]{launch(inPower,true,float(t.tilt.max)+7.0f);};
  auto next=[&]{s.run.advance();};
  if(is("training-set")){hit();tiltedOff();next();}
  else if(is("training-match-set")){hit();next();}
  else if(is("training-eight")){for(unsigned i=0;i<4;++i)hit();tiltedOff();next();}
  else if(is("training-again"))launch(inPower,false,0);
  else if(is("training-under"))s.trainingUnderMin();
  else if(is("training-hit")){hit();hit();hit(140);}
  else if(is("training-miss")){hit();tiltedOff();}
  else if(is("training-miss-power")){hit();launch(float(t.power.min)-840,true,inTilt);}
  else if(is("training-miss-match")){hit();launch(inPower*0.88f,true,inTilt);}
  else if(is("training-last"))for(unsigned i=0;i<of;++i)hit(float(i)*40);
  else if(is("training-stars") || is("training-fastest") || is("training-one") || is("training-none") || is("training-hits") || is("training-short")) {
    const unsigned hits=is("training-one")?3:is("training-none")?1:is("training-hits")?4:of;
    for(unsigned i=0;i<of;++i){if(i<hits)hit(float(i)*90);else tiltedOff();}
    next();
    if(s.run.ranked())progress.finish(s.run.drill().id,s.run.stars());
  }
  const bool off=is("training-off"),wait=is("training-wait") || is("training-last");
  const float degrees=off?float(t.tilt.max)+9.0f:inTilt+0.4f;
  const auto reading=StickS3Level::forDisplay({StickS3Level::State::Valid,degrees,.2f,-.35f},flip);
  TrainingUI::training(g,s.run,s.training,progress,!is("training-no-tilt"),degrees,reading.right,reading.down,!wait);
}
// The Analysis page's screens, composed as LaunchLabMini.ino's draw() composes
// them: pinned by the render check, and not in the theme preview.
inline constexpr Screen ANALYSIS_SCREENS[]={
  {"analysis-ready","Analysis, ready"},{"analysis-warming","Analysis, mic warming up"},
  {"analysis-early","Analysis, 6 s in"},{"analysis-early-forecast","Analysis, first forecast"},
  {"analysis-unheard","Analysis, too little heard"},
  {"analysis-forecast","Analysis, forecast"},{"analysis-word","Analysis, forecast with a word cue"},
  {"analysis-overdue","Analysis, still up past the forecast"},
  {"analysis-mic-failed","Analysis, mic unavailable"},
  {"analysis-fitting","Analysis, fitting after stop"},{"analysis-fitted","Analysis, fitted"},
  {"analysis-timeout","Analysis, time limit"},{"analysis-save-pending","Analysis, save pending"},
  {"analysis-details","Analysis details"},{"analysis-details-more","Analysis details, second page"},
  {"analysis-details-fitting","Analysis details, fitting"},
  {"analysis-spins-empty","Spins, none yet"},{"analysis-spins","Spins"},{"analysis-spins-last","Spins, last page"},
  {"analysis-compare","Compare, too close to call"},{"analysis-compare-newer","Compare, newer spin held longer"},
  {"analysis-compare-older","Compare, averages of five"},{"analysis-compare-reading","Compare, reading"},
  {"analysis-compare-one","Compare, one spin"},{"analysis-compare-oldest","Compare, no older spin to compare with"},{"analysis-compare-unheard","Compare, nothing heard"},
};
constexpr unsigned ANALYSIS_COUNT=sizeof(ANALYSIS_SCREENS)/sizeof(ANALYSIS_SCREENS[0]);
namespace detail {
// A 7,300 RPM launch that topples at 578 RPM after 96 s.
inline float demoSpin(float t){return t>=96?578.f:578.f+6722.f*std::pow(1.f-t/96.f,1.6f);}
}
// Analysis's past spins (spin_history_ui.h): made-up recordings, read as the
// device reads its own. The archive holds one spoiled record, #120, so numbers
// run on from there.
inline void spinHistoryScreen(lgfx::LGFX_Sprite &g,const char *id,const Palette::Colors &c) {
  using namespace SpinHistory;
  auto is=[&](const char *name){return !std::strcmp(id,name);};
  struct Archive {
    bool spoiled;FlashLayout::Superblock::Image table;
    bool read(uint32_t at,void *out,size_t n) {
      std::memset(out,0xff,n);
      if(at==FlashLayout::SUPER_OFFSET[0] && n==table.size())std::memcpy(out,table.data(),n);
      if(spoiled && at==Calibration::Archive::BASE && n==Calibration::Archive::HEADER_BYTES) {
        uint8_t h[Calibration::Archive::HEADER_BYTES];
        FlashLayout::put32(h,0x3141434c);FlashLayout::put32(h+4,120);FlashLayout::put32(h+8,500);FlashLayout::put32(h+12,FlashLayout::crc32(h,12));
        std::memcpy(out,h,n);
      }
      return true;
    }
    bool write(uint32_t,const void *,size_t){return false;}
    bool erase(uint32_t,size_t){return false;}
  } flash;
  auto layout=FlashLayout::historyLayout(1);
  layout.regions[layout.count++]={Calibration::Archive::KIND,0,Calibration::Archive::BASE,Calibration::Archive::BYTES};
  layout.encode(flash.table);
  flash.spoiled=!is("analysis-spins-empty") && !is("analysis-compare-one");
  using SpinFixture::Made;
  auto made=[](float launch,float scale,float hold,unsigned end=1){
    Made m;m.launchRpm=launch;m.scale=scale;m.seconds=SpinFixture::crossing(m)+hold;m.end=end;m.jitter=70;m.wrong=40;m.hum=2450;return m;};
  std::vector<Made> spins;
  if(is("analysis-compare-one"))spins={made(8700,.95f,112)};
  else if(is("analysis-compare-oldest"))spins={made(8400,1,32,2),made(8700,.95f,112)};
  else if(is("analysis-compare-unheard")){spins={made(8700,.95f,112),made(9100,.95f,108)};spins[1].heard=false;}
  else if(is("analysis-compare-newer"))spins={made(9400,.9f,106),made(8600,1.18f,162)};
  else if(!is("analysis-spins-empty")) {
    spins={made(9400,1.15f,163),made(8800,1.2f,158),made(10300,1.1f,161),made(9100,1.2f,156),made(9900,1.15f,164),
           made(8300,.95f,122),made(9200,.9f,128),made(8900,.95f,119),made(8100,.98f,124),made(8600,.92f,131)};
    if(is("analysis-spins") || is("analysis-spins-last")) {
      spins.insert(spins.begin()+8,made(8400,1,32,2));spins.insert(spins.begin()+7,made(4400,1,98));
      spins.insert(spins.begin()+6,made(11200,3,200,0));spins[6].seconds=300;
    }
  }
  static Store store;
  std::vector<std::vector<uint8_t>> packets;
  for(const auto &m:spins)packets.push_back(SpinFixture::packet(m));
  store.refresh(flash,[&](auto &&add){for(const auto &p:packets)add(0,p.data(),p.size());});
  const bool reading=is("analysis-compare-reading");
  while(!reading && store.step(flash)){}
  Browser browser;
  if(!std::strncmp(id,"analysis-compare",16)) {
    browser.openCompare();
    if(is("analysis-compare-older"))for(unsigned i=1;i<Sides::MOST;++i)browser.tapA(store);
    if(reading)for(unsigned i=0;i<spins.size();++i)browser.tapB(store);
  } else {
    browser.openList();
    for(unsigned i=0;i<(is("analysis-spins-last")?store.count()-1:is("analysis-spins")?1:0);++i)browser.tapB(store);
  }
  SpinHistoryUI::draw(g,c,&store,browser);
}
inline void analysisScreen(lgfx::LGFX_Sprite &g,unsigned index,const Look &look) {
  using namespace MicTrace;
  const auto &c=look.colors;
  ControlsUI::colors=c;
  const char *id=ANALYSIS_SCREENS[index].id;
  auto is=[&](const char *name){return !std::strcmp(id,name);};
  g.fillScreen(c.background);g.setTextDatum(top_center);g.setTextColor(c.text,c.background);
  if(!std::strncmp(id,"analysis-spins",14) || !std::strncmp(id,"analysis-compare",16)){spinHistoryScreen(g,id,c);return;}
  constexpr uint32_t LAUNCH=7;constexpr float RPM=7300;constexpr uint64_t START=1000000;
  AnalysisMode::Session session;
  static StoredTrace t;t.clear();
  static Decay::Session input;input=Decay::Session{};
  Decay::Results fit;Decay::Curve curve;
  auto spinTo=[&](float seconds,bool trace){
    if(trace){t.begin(LAUNCH,RPM);
      for(unsigned i=0;seconds>0 && Trace::seconds(i)<=std::min(seconds,float(MAX_READINGS-1)*HOP_S);++i){
        Step s;s.launch=LAUNCH;s.index=uint16_t(i);
        const float at=Trace::seconds(i);
        // Silent for the first 0.8 s, then a reading most hops, with the odd miss.
        const bool heard=at>=.8f && at<95.f && (i%9)!=4;
        s.reason=heard?MicRpm::Reason::Tracking:MicRpm::Reason::WeakHarmonics;
        if(heard)s.rpm=uint16_t(std::lround(detail::demoSpin(at)+(int((i*37)%11)-5)*18));
        t.add(s);
      }}
  };
  auto fitTo=[&](float lastHeard,float end,bool samples){
    fit.launcherRpm=RPM;fit.launcherTime=0;fit.initialRpm=detail::demoSpin(.8f);fit.acousticStart=.8f;fit.lastTime=lastHeard;
    fit.fixedRiccati=true;fit.best=int(Decay::Model::Riccati);fit.sampleCount=400;
    curve.end=end;for(unsigned i=0;i<Decay::CURVE_POINTS;++i)curve.rpm[i]=detail::demoSpin(curve.seconds(i)*96.f/end);
    if(samples){
      input.launcherRpm=RPM;
      for(float at=.8f;at<=lastHeard && input.count<Decay::MAX_SAMPLES;at+=.1f){
        const unsigned i=input.count;
        input.samples[input.count++]={uint32_t(std::lround(at*1000)),detail::demoSpin(at)+float(int((i*37)%11)-5)*22.f,false,(i%23)==7};
      }
    }
  };
  const MicView::Mic mic=is("analysis-warming")?MicView::Mic::Starting:is("analysis-mic-failed")?MicView::Mic::Failed:MicView::Mic::On;
  uint64_t now=START;
  const char *state="READY";bool ready=true,fitting=false,pending=false;EarlySpin::Forecast published;
  auto expect=[&](float seconds){published={unsigned((now-START)/1000),t.rawCount(),seconds,seconds*.88f,seconds*1.12f};};
  const Decay::Results *fitIn=nullptr;const Decay::Session *inputIn=nullptr;const Decay::Curve *curveIn=nullptr;
  if(is("analysis-ready")){}
  else if(is("analysis-warming")){session.begin(LAUNCH,true,RPM,START);now=START+1200000;t.begin(LAUNCH,RPM);}
  else if(is("analysis-early")){session.begin(LAUNCH,true,RPM,START);now=START+6400000;spinTo(6.3f,true);}
  else if(is("analysis-early-forecast")){session.begin(LAUNCH,true,RPM,START);now=START+12300000;spinTo(12.2f,true);expect(101.f);}
  else if(is("analysis-unheard")){session.begin(LAUNCH,true,RPM,START);now=START+24000000;t.begin(LAUNCH,RPM);}
  else if(is("analysis-overdue")){
    session.begin(LAUNCH,true,RPM,START);now=START+113500000;spinTo(94.f,true);
    fitTo(42.4f,97.f,false);fitIn=&fit;curveIn=&curve;expect(97.f);
  }
  else if(is("analysis-forecast")){
    session.begin(LAUNCH,true,RPM,START);now=START+42500000;spinTo(42.4f,true);
    fitTo(42.4f,97.f,false);fitIn=&fit;curveIn=&curve;expect(97.f);
  }
  else if(is("analysis-word")){
    // Into the last three seconds of a ten-second cue cycle: a word, settled.
    session.begin(LAUNCH,true,RPM,START);now=START+57800000;spinTo(57.7f,true);
    fitTo(57.7f,97.f,false);fitIn=&fit;curveIn=&curve;expect(97.f);
  }
  else if(is("analysis-mic-failed")){session.begin(LAUNCH,true,RPM,START);now=START+18000000;}
  else if(is("analysis-fitting")){session.begin(LAUNCH,true,RPM,START);session.stop(START+95400000);now=START+96000000;spinTo(95.f,true);fitting=true;}
  else if(is("analysis-fitted") || is("analysis-details") || is("analysis-details-more") || is("analysis-details-fitting")){
    session.begin(LAUNCH,true,RPM,START);session.stop(START+95400000);now=START+97000000;spinTo(95.f,true);
    fitTo(94.f,95.4f,true);fitIn=&fit;inputIn=&input;curveIn=&curve;
  }
  else if(is("analysis-timeout")){session.begin(LAUNCH,true,RPM,START);session.stop(START+AnalysisMode::Session::LIMIT_US+1000,false);now=START+AnalysisMode::Session::LIMIT_US+2000000;spinTo(120.f,true);}
  else if(is("analysis-save-pending")){session.begin(LAUNCH,true,RPM,START);session.stop(START+95400000);now=START+95500000;spinTo(95.f,true);pending=true;}
  if(is("analysis-details") || is("analysis-details-more") || is("analysis-details-fitting")) {
    session.nextResult();if(is("analysis-details-more"))session.nextResult();
    const auto summary=AnalysisDetails::summarize(curve,RPM,95.4f);
    AnalysisResultUI::draw(g,session,is("analysis-details-fitting")?nullptr:&summary,is("analysis-details-fitting"),false,c);
    return;
  }
  static const LaunchMotion::Trace motion{};
  AnalysisUI::draw(g,session,now,&t,mic,motion,false,false,c,MotionUI::demoCurve(RPM),state,ready,nullptr,
                   fitIn,inputIn,curveIn,fitting,published,pending);
}

// Draws screen `index` into a 135x240 16-bit canvas.
inline void draw(lgfx::LGFX_Sprite &g,unsigned index,const Look &look,bool flip) {
  using Controls::Page;
  const auto &c=look.colors;
  static const Look *current=nullptr;current=&look;
  ControlsUI::colors=c;
  ControlsUI::themeLabel=[](Appearance::Theme t){return t==current->theme?current->name:Appearance::label(t);};
  const char *id=index<COUNT?SCREENS[index].id:"main";
  auto is=[&](const char *name){return !std::strcmp(id,name);};
  auto prefix=[&](const char *name){return !std::strncmp(id,name,std::strlen(name));};
  const int cx=WIDTH/2;
  g.fillScreen(c.background);
  g.setTextDatum(top_center);
  g.setTextColor(c.text,c.background);
  const bool tournament=prefix("tournament"),diagnostics=is("diagnostics");
  const bool recap=prefix("recap"),main=prefix("main") || is("hold");
  if(diagnostics)ScreensUI::diagnosticsHeader(g,c,false,"Ready",true);
  g.setTextColor(c.text,c.background);
  if(tournament) {
    ScreensUI::tournament(g,c,true,is("tournament"),true,is("tournament-rpm-high")?28888:7340);
    ControlsUI::footer(g,"B View  Hold A Exit");
  } else if(diagnostics) {
    ScreensUI::diagnostics(g,1,612,388,3410,50000);
  } else if(recap) {
    g.fillScreen(c.background);
    const bool best=!is("recap") && !is("recap-demo") && !is("recap-capturing");
    const bool milestone=is("recap-milestone");
    const float progress=is("recap-demo")?.3f:is("recap")?.55f:.8f;
    const auto &trace=milestone?detail::demoTrace(12340):detail::demoTrace();
    MotionUI::feedback(g,trace,is("recap-capturing"),is("recap-demo"),progress,flip,c,!best?nullptr:milestone?"MILESTONE 12K":"NEW BEST",
      MotionUI::demoCurve(trace.rpm));
    ControlsUI::footer(g,"A Main  B Menu");
    if(best) {
      static BestEffectUI::Renderer renderer;
      const auto effect=is("recap-flames") || milestone?Appearance::Effect::Flames:is("recap-sparkles")?Appearance::Effect::Sparkles:
        is("recap-shockwave")?Appearance::Effect::Shockwave:is("recap-lightning")?Appearance::Effect::Lightning:
        is("recap-slash")?Appearance::Effect::Slash:Appearance::Effect::Orbit;
      // Slash mid-split; the others at their busiest.
      renderer.draw({static_cast<uint16_t *>(g.getBuffer()),WIDTH,HEIGHT},effect,effect==Appearance::Effect::Slash?600:450,c.accent,
        BestEffectUI::Renderer::Anchor(),c.background);
    }
  } else if(main) {
    const bool tilted=is("main-tilted"),idle=is("main-idle") || is("main-idle-charging"),slow=is("main-too-slow");
    // A pull Min RPM kept back: the earlier result stays while it rearms.
    ScreensUI::live(g,c,idle?"New session ready":tilted?"Settling":slow?"TOO SLOW":"Ready",
      idle?ScreensUI::Tone::Text:tilted || slow?ScreensUI::Tone::Warning:ScreensUI::Tone::Ready,!tilted,idle?12345:6512);
    StickS3Level::Reading level;
    if(tilted)level={StickS3Level::State::Valid,7.5f,.8f,.4f};
    else if(!idle)level={StickS3Level::State::Valid,1.4f,.2f,-.35f};
    ScreensUI::level(g,c,cx,StickS3Level::forDisplay(level,flip));
  } else {
    g.fillScreen(c.background);
    Controls::State state;
    // A new unit's settings: every value is its default.
    const uint8_t values[]={InactivityTimer::DEFAULT_MINUTES,uint8_t(RpmEstimator::DEFAULT_MODE),Brightness::DEFAULT_PERCENT,uint8_t(flip),0,uint8_t(look.theme),uint8_t(Appearance::Effect::Random),uint8_t(Milestones::DEFAULT_MODE),0,0,uint8_t(InactivityTimer::SHAKE_WAKE_DEFAULT),
      0,0,uint8_t(Controls::BATTERY_ICON_DEFAULT),0,MinRpm::DEFAULT_STEPS,0,uint8_t(Splash::Mode::Off)};  // Wipe all and About have no value; Bluetooth is Off
    static_assert(sizeof(values)==Controls::SETTING_COUNT,"a default for every setting");
    static const Milestones::Config defaults;ControlsUI::milestones=&defaults;
    ControlsUI::runtime="0.20.8-sticks3-songs-pm";  // fixed, so a release number never moves a pinned frame
    if(is("bluetooth"))ControlsUI::bluetoothPage(g,0,false,false,"BEYBLADE_TOOL01",0);
    else if(is("bluetooth-enable"))ControlsUI::enableBluetooth(g);
    else if(is("bluetooth-on"))ControlsUI::bluetoothPage(g,1,true,true,"BEYBLADE_TOOL01",1);
    else if(is("bluetooth-failed"))ControlsUI::bluetoothPage(g,0,true,false,"BEYBLADE_TOOL01",0,true);
    else if(is("bluetooth-forget"))ControlsUI::forgetPhones(g,false);
    else if(is("bluetooth-pair"))ControlsUI::comparison(g,123456,false);
    else if(is("bluetooth-beyblade-x") || is("bluetooth-beyblade-x-held")) {
      ControlsUI::PassView v;v.on=v.app=v.phone=true;v.button=is("bluetooth-beyblade-x-held");v.waiting=3;v.synced=2;
      ControlsUI::beybladeX(g,v);
    }
    else if(prefix("menu")){state.menu=is("menu-settings")?Controls::SETTINGS_ROW:is("menu-wear-check")?Controls::WEAR_ROW:0;ControlsUI::list(g,"Menu",ControlsUI::MENU,Controls::MENU_COUNT,state.menu,Controls::MENU_GROUPS);}
    else if(is("settings")){ControlsUI::settings(g,state,values);}
    else if(is("settings-launches")){state.setting=uint8_t(Controls::rowAt(Controls::PAGE_ROWS));ControlsUI::settings(g,state,values);}
    else if(is("settings-more")){state.setting=unsigned(Controls::Setting::WipeAll);ControlsUI::settings(g,state,values);}
    else if(is("celebrate-editor")) {
      state.page=Page::Edit;state.setting=unsigned(Controls::Setting::Celebrate);state.draft=uint8_t(Milestones::Mode::Both);
      ControlsUI::editor(g,state,false,false);
    }
    else if(is("theme-editor")){state.page=Page::Edit;state.setting=5;state.draft=uint8_t(look.theme);ControlsUI::editor(g,state,false,false);}
    else if(is("battery-icon-editor")){state.page=Page::Edit;state.setting=unsigned(Controls::Setting::BatteryIcon);state.draft=0;ControlsUI::editor(g,state,false,false);}
    else if(prefix("splash-editor")) {
      state.page=Page::Edit;state.setting=unsigned(Controls::Setting::Splash);state.draft=uint8_t(is("splash-editor")?Splash::Mode::LaunchLab:is("splash-editor-picture")?Splash::Mode::Custom:Splash::Mode::Off);
      ControlsUI::editor(g,state,false,false);
    }
    else if(is("splash"))SplashUI::logo(g,c);
    else if(is("splash-picture"))SplashUI::picture(g,detail::demoPicture());
    // Its widest value.
    else if(is("min-rpm-editor")){state.page=Page::Edit;state.setting=unsigned(Controls::Setting::MinRpm);state.draft=MinRpm::MAX_STEPS;ControlsUI::editor(g,state,false,false);}
    else if(is("effect-editor")) {
      state.page=Page::Edit;state.setting=unsigned(Controls::Setting::BestEffect);state.draft=uint8_t(Appearance::Effect::Orbit);ControlsUI::editor(g,state,false,false);
      static BestEffectUI::Renderer renderer;BestEffectUI::Renderer::Anchor card;
      card.top=72;card.bottom=128;card.left=8;card.right=WIDTH-9;
      renderer.draw({static_cast<uint16_t *>(g.getBuffer()),WIDTH,HEIGHT},Appearance::Effect::Orbit,500,c.accent,card,c.background);
    }
    // The demo's newest page, then one past the session's start.
    else if(is("history-older"))PracticeUI::draw(g,detail::demoHistory(),PracticeUI::View::Recent,10,false,c);
    else if(is("history"))PracticeUI::draw(g,detail::demoHistory(),PracticeUI::View::Recent,0,true,c);
    else if(is("pull-trend"))PracticeUI::draw(g,detail::demoHistory(),PracticeUI::View::Pulls,0,true,c);
    else if(is("session-trend"))PracticeUI::draw(g,detail::demoHistory(),PracticeUI::View::Sessions,0,true,c);
    else if(is("history-empty")){static PracticeHistory empty;PracticeUI::draw(g,empty,PracticeUI::View::Recent,0,false,c);}
    else if(is("battery"))ControlsUI::device(g,true,72,3984,true,true,{8388608,3011000,0x330000},"7C:E8:B1:12:34:56",128);
    else if(is("battery-low"))ControlsUI::device(g,true,15,3512,true,false,{8388608,3011000,0x330000},"7C:E8:B1:12:34:56",128);
    else if(is("wipe")){static WipeConfirmation flow;flow.begin(0);ControlsUI::wipe(g,flow,0,false,false,false);}
    else if(prefix("wear-check"))wearCheck(g,id,flip);
  }
  if(!tournament && (diagnostics || main)) {
    g.setTextDatum(top_center);g.setTextColor(c.muted,c.background);
    ControlsUI::footer(g,"A Recap  B Menu");
  }
  if(is("hold"))ControlsUI::hold(g,"Enter tournament",600,1000);
  // The corner battery (Battery icon, on by default) on the Menu and Settings
  // pages, where the unit draws it (Controls::showsCornerBattery); the Battery
  // icon editor previews Off.
  if(prefix("menu") || prefix("settings") || (std::strstr(id,"-editor") && !is("battery-icon-editor")))
    ControlsUI::cornerBattery(g,detail::corner(is("menu-battery-low")?15:72,is("menu-charging")),prefix("menu"));
  // Main shows it only while charging (Controls::showsChargingBattery).
  if(is("main-charging") || is("main-idle-charging"))ControlsUI::cornerBattery(g,detail::corner(is("main-idle-charging")?100:72,true));
}
}

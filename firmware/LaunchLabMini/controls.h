#pragma once
#include <cstdint>
#include "appearance.h"
#include "effect_set.h"
#include "min_rpm.h"
#include "mount_orientation.h"
#include "training_setup.h"
#include "wear_check.h"

// Navigation never starts/stops measurement. Effects are handled by the sketch
// after the visible state changes; setting writes only happen on Apply.
namespace Controls {
// Battery retains its persisted page ID; Settings and the screen call it Device.
// From 1.0.0 it also shows what About did, so About is never opened. Nor are
// HistoryMenu (Menu, History opens the launches at once) and NewSession (its
// Menu row starts one at once): the three keep their values for older records.
// Analysis (0.21.0, experimental) took the value of the Mic RPM page it
// replaced (0.20.7-0.20.11): neither is ever saved for wake.
// Training's three pages (the drill being played, the list of drills, the
// drill's targets) are never saved for wake either: they wake on the Menu's row.
enum class Page:uint8_t {Main,Menu,HistoryMenu,History,Battery,Settings,Edit,NewSession,Tournament,Wipe,WearCheck,Analysis,About,
  Bluetooth,ForgetPhones,EnableBluetooth,BeybladeX,Battles,Rival,Training,Drills,Targets};
enum class Effect:uint8_t {None,Recap,BeginEdit,Preview,Apply,CancelEdit,Older,NewSession,Tournament,BeginWipe,ConfirmWipe,CancelWipe,ForgetPhones,ToggleBluetooth,
  ToggleBattles,LongerMatch,ShorterMatch,AnalysisStop,AnalysisReplay,HistoryView,TournamentHint};
// The Menu, top to bottom (1.0.0): what a player opens most, then the other
// ways to play and measure, then Back. Tournament and Analysis also open from
// Main with a hold, so their rows can be further down. Device and Bluetooth
// are rows of Settings. B from Main always opens the Menu on its first row:
// with two buttons a player learns a count of presses, which must not change.
// Through 0.20.8 the rows were in the order they were added (MENU_ROWS_0208);
// from 0.20.9 they were grouped by session, tools and device, and grew to
// eleven (MENU_ROWS_0209, _0210, _0220).
enum MenuRow:uint8_t {TRAINING_ROW,HISTORY_ROW,NEW_SESSION_ROW,SETTINGS_ROW,BATTLES_ROW,TOURNAMENT_ROW,ANALYSIS_ROW,WEAR_ROW,BACK_ROW};
static constexpr unsigned MENU_COUNT=9;
// Bit i: row i starts a group, drawn with a little space above it.
static constexpr unsigned MENU_GROUPS=(1u<<BATTLES_ROW)|(1u<<BACK_ROW);
// Where each older layout's rows are now. Device and Bluetooth wake on Settings.
// 0.20.7-0.20.8's rows before their Back (0.20.3 had the first six, earlier the first five).
static constexpr MenuRow MENU_ROWS_0208[]={HISTORY_ROW,NEW_SESSION_ROW,SETTINGS_ROW,SETTINGS_ROW,TOURNAMENT_ROW,WEAR_ROW,ANALYSIS_ROW};
// The nine rows of 0.20.9-0.20.11 and the Min RPM builds, Back included.
static constexpr MenuRow MENU_ROWS_0209[]={HISTORY_ROW,NEW_SESSION_ROW,TOURNAMENT_ROW,WEAR_ROW,ANALYSIS_ROW,SETTINGS_ROW,SETTINGS_ROW,SETTINGS_ROW,BACK_ROW};
// The ten rows of 0.21.0, with Battles and before Training.
static constexpr MenuRow MENU_ROWS_0210[]={HISTORY_ROW,NEW_SESSION_ROW,TOURNAMENT_ROW,BATTLES_ROW,WEAR_ROW,ANALYSIS_ROW,SETTINGS_ROW,SETTINGS_ROW,SETTINGS_ROW,BACK_ROW};
// The eleven rows of 0.22.0-0.22.2, with Training.
static constexpr MenuRow MENU_ROWS_0220[]={HISTORY_ROW,NEW_SESSION_ROW,TOURNAMENT_ROW,BATTLES_ROW,TRAINING_ROW,WEAR_ROW,ANALYSIS_ROW,SETTINGS_ROW,SETTINGS_ROW,SETTINGS_ROW,BACK_ROW};
// Values are stable (HIL `!set N`, saved wake navigation, the Bluetooth
// protocol's setting ids); the screen shows them in ORDER.
// About (0.20.8; the Device row from 1.0.0) opens the Device page: the
// battery and what the unit runs. It edits nothing.
// Battery icon (0.20.8) shows the charge in the top right corner of the
// Menu and Settings pages, On by default.
// Bluetooth (0.20.9, experimental) keeps a value and an editor (the protocol's
// id 14, HIL), but its row opens its own page, which asks before turning it
// on. Min RPM (0.21.0, value 15) is the slowest launch recorded (min_rpm.h).
// Splash screen (1.1.0, value 17) is what the unit shows as it starts.
// ROWS is the list's length; SETTING_COUNT stands for Back.
enum class Setting:uint8_t {Sleep,Rpm,Brightness,Flip,Sensor,Theme,BestEffect,Celebrate,Sound,Mount,ShakeWake,WipeAll,About,BatteryIcon,Bluetooth,MinRpm,Compass,Splash};
static constexpr unsigned SETTING_COUNT=18,ROWS=18;
static constexpr bool BATTERY_ICON_DEFAULT=true;
// History's views, which A steps through: the launches, then the two trends.
static constexpr unsigned HISTORY_VIEWS=3;
// The pages with the corner battery: the Menu and Battles lists, Training's
// drills and targets, Settings and its editors. Not Main (owner, 2026-11-05),
// the history graphs, the Device page or the pages that use the top band (Wear
// check, Analysis, Training's launch page).
constexpr bool showsCornerBattery(Page page) {
  return page==Page::Menu || page==Page::Settings || page==Page::Edit || page==Page::Battles ||
    page==Page::Drills || page==Page::Targets;
}
// Main shows it only while the unit charges (0.20.9), so a plugged-in unit says so.
constexpr bool showsChargingBattery(Page page){return page==Page::Main;}
// Pages on which the optical ADC may rest once the unit has lain still
// (sensor_idle.h), as it does on Main: all but those that show the signal or
// wait for a pull (Battles says to launch), and the editors and Wipe, which
// are over in seconds.
constexpr bool restsSensor(Page page) {
  return page!=Page::Edit && page!=Page::Tournament && page!=Page::Wipe && page!=Page::WearCheck && page!=Page::Analysis &&
    page!=Page::BeybladeX && page!=Page::Training && page!=Page::Battles && page!=Page::Rival;
}
// Nearly empty shows there too, so a player sees it before a match and not after.
constexpr int LOW_BATTERY_PERCENT=10;
constexpr bool mainShowsBattery(bool charging,int percent){return charging || (percent>=0 && percent<=LOW_BATTERY_PERCENT);}
// Every row but Wipe all and About has an editor and a value.
constexpr bool editable(unsigned setting) {
  return setting<SETTING_COUNT && setting!=unsigned(Setting::WipeAll) && setting!=unsigned(Setting::About);
}
// The Settings list, in pages of PAGE_ROWS: the look and the sound, which are
// changed most, then how the unit sleeps and measures, then the unit itself,
// ending with Wipe all and Back (SETTING_COUNT, after the last). B goes down
// the rows; hold A turns the page (1.0.0), so no row is far away. Back is
// under the last page's settings.
static constexpr unsigned PAGE_ROWS=6;
static constexpr Setting ORDER[ROWS]={Setting::Brightness,Setting::Sound,Setting::Theme,Setting::Celebrate,Setting::BestEffect,Setting::Splash,
  Setting::Flip,Setting::Mount,Setting::Sleep,Setting::ShakeWake,Setting::Compass,Setting::MinRpm,
  Setting::Rpm,Setting::Sensor,Setting::BatteryIcon,Setting::Bluetooth,Setting::About,Setting::WipeAll};
static constexpr unsigned SETTINGS_PAGES=ROWS/PAGE_ROWS;
static_assert(ROWS%PAGE_ROWS==0,"every Settings page is full");
// A row's place in ORDER (Back, SETTING_COUNT, is last), and the row after it.
constexpr unsigned position(unsigned setting) {
  for(unsigned i=0;i<ROWS;++i)if(unsigned(ORDER[i])==setting)return i;
  return ROWS;
}
constexpr unsigned rowAt(unsigned position){return position<ROWS?unsigned(ORDER[position]):SETTING_COUNT;}
constexpr unsigned nextRow(unsigned setting){return rowAt((position(setting)+1)%(ROWS+1));}
// The page a row is on (Back is on the last), and the first row of the page after it.
constexpr unsigned pageOf(unsigned setting){return setting==SETTING_COUNT?SETTINGS_PAGES-1:position(setting)/PAGE_ROWS;}
constexpr unsigned nextPage(unsigned setting){return rowAt((pageOf(setting)+1)%SETTINGS_PAGES*PAGE_ROWS);}
struct State {
  Page page=Page::Main;
  uint8_t menu=0,history=0,setting=uint8_t(ORDER[0]),draft=0;
  bool forgetChosen=false;
  // Whether Bluetooth is on, kept current by the sketch: turning it on asks first.
  bool bluetoothOn=false;
  Page enableFrom=Page::Bluetooth;  // who asked to turn it on: B goes back there
  // The Bluetooth page's row: 0 On/Off, 1 Beyblade X, 2 Forget phones, 3 Back.
  // Beyblade X opens a page for the Battle Pass profile, where A held is the
  // pass's button (apps want it pressed to register a pass) and B goes back.
  uint8_t bluetoothRow=0;
  // The Battles page: row 0 turns Auto battles on or off, row 1 switches
  // the match length (first to 4 or 7), then one row for each rival, most
  // recent first, then Back. The sketch keeps the choices and the number of
  // rivals current; Rival shows the one at `rival`.
  static constexpr uint8_t BATTLE_AUTO_ROW=0,BATTLE_MATCH_ROW=1,BATTLE_RIVAL_ROW=2;
  bool battlesOn=true;
  uint8_t battleRow=0,rivals=0,rival=0;
  unsigned battleRows()const{return unsigned(rivals)+BATTLE_RIVAL_ROW+1;}
  // Valid custom theme slots (bit i: theme THEMES+i), kept current by the
  // sketch; Theme cycles through the built-ins and then these.
  uint8_t customThemes=0;
  bool splashPicture=false;  // one is stored: Splash screen offers it
  // The effect set (effect_set.h), kept current by the sketch; Best effect
  // cycles through Random, these and Off.
  EffectSet::Mask offeredEffects=EffectSet::DEFAULT_MASK;
  WearCheck::Session wear;
  // Training opens armed on the drill played last: `run` is its open set, and
  // every launch counts while Page::Training is up. Drills lists them all,
  // Targets sets what the open one asks for; both keep the set until another
  // drill or other targets are chosen. The sketch keeps the player's setup in
  // NVS.
  Training::Setup training;
  uint8_t drillRow=0,targetRow=0;
  uint8_t drillsOpened=0;  // which drill a pull was made for (Training::Window)
  Training::Run run;
  unsigned drillAt()const{return Training::drillIndex(training.last);}
  // A new set of the drill, as the player has it set up now.
  void beginSet() {
    const Training::Drill &d=Training::drill(drillAt());
    run.open(d,training.target(d),training.launches,training.ranked(d));
  }
  void openDrill(unsigned index){training.open(Training::drill(index));++drillsOpened;beginSet();page=Page::Training;}
  // The Targets page: a row for each target the drill has, the launches a
  // set, Reset once something is not as it came, then Done.
  enum class TargetRow:uint8_t {Tilt,Power,Match,Launches,Reset,Done};
  static constexpr unsigned TARGET_ROWS=6;
  unsigned targetRows(TargetRow (&rows)[TARGET_ROWS])const {
    const Training::Drill &d=Training::drill(drillAt());unsigned n=0;
    if(d.target.tilt.scored())rows[n++]=TargetRow::Tilt;
    if(d.target.power.scored())rows[n++]=TargetRow::Power;
    if(d.target.match)rows[n++]=TargetRow::Match;
    rows[n++]=TargetRow::Launches;
    if(training.changed(d))rows[n++]=TargetRow::Reset;
    rows[n++]=TargetRow::Done;
    return n;
  }
  // The open set goes on unless its targets, or the launches a set, moved.
  bool setGoesOn()const{return run.target()==training.target(Training::drill(drillAt())) && run.reps()==training.launches;}
  // Back to the launch page.
  void leaveTargets(){if(setGoesOn())page=Page::Training;else openDrill(drillAt());}
  // A on a target: its next choice; hold A: the one before.
  void turnTarget(bool back) {
    const Training::Drill &d=Training::drill(drillAt());
    TargetRow rows[TARGET_ROWS];const unsigned count=targetRows(rows);
    switch(rows[targetRow<count?targetRow:0]) {
      case TargetRow::Tilt:training.stepTilt(d,back);break;
      case TargetRow::Power:training.stepPower(d,back);break;
      case TargetRow::Match:training.stepMatch(d,back);break;
      case TargetRow::Launches:training.stepLaunches(back);break;
      // Its row goes with the change: the cursor is then on Done.
      case TargetRow::Reset:if(!back)training.reset(d);break;
      case TargetRow::Done:if(!back)leaveTargets();break;
    }
  }
  // A launch, or a pull Min RPM hid, while Training is up: after a finished
  // set it opens the next one, so no launch ever waits for a press.
  Training::Run::Verdict trainingLaunch(const Training::Launch &launch,uint32_t now){if(run.finished())beginSet();return run.launch(launch,now);}
  void trainingUnderMin(){if(run.finished())beginSet();run.underMin();}
  void askBluetooth(){enableFrom=page;page=Page::EnableBluetooth;}
  bool autoRecap()const{return page==Page::Main;}
  Effect tapA() {
    switch(page) {
      case Page::Main:return Effect::Recap;
      case Page::Analysis:return Effect::AnalysisReplay;
      case Page::Menu:
        switch(menu) {
          case HISTORY_ROW:page=Page::History;history=0;break;
          // At once: it keeps every launch, and Main says it is ready.
          case NEW_SESSION_ROW:page=Page::Main;return Effect::NewSession;
          case TOURNAMENT_ROW:page=Page::Tournament;return Effect::Tournament;
          case BATTLES_ROW:page=Page::Battles;battleRow=0;break;
          case TRAINING_ROW:openDrill(drillAt());break;
          case WEAR_ROW:page=Page::WearCheck;wear.reset();break;
          case ANALYSIS_ROW:page=Page::Analysis;break;
          case SETTINGS_ROW:page=Page::Settings;break;
          default:page=Page::Main;break;
        }break;
      case Page::History:history=uint8_t((history+1)%HISTORY_VIEWS);return Effect::HistoryView;
      case Page::Battery:toSettings(Setting::About);break;
      case Page::Settings:
        if(setting==unsigned(Setting::WipeAll)){page=Page::Wipe;return Effect::BeginWipe;}
        if(setting==unsigned(Setting::About)){page=Page::Battery;break;}
        if(setting==unsigned(Setting::Bluetooth)){page=Page::Bluetooth;bluetoothRow=0;break;}
        if(editable(setting)){page=Page::Edit;return Effect::BeginEdit;}
        page=Page::Menu;break;
      case Page::Edit:return Effect::Apply;
      // Changes nothing: says again how to leave (B would show the RPM).
      case Page::Tournament:return Effect::TournamentHint;
      case Page::Wipe:return Effect::ConfirmWipe;
      // Takes back the last pull; on the result, checks again.
      case Page::WearCheck:if(wear.complete())wear.reset();else wear.undo();break;
      case Page::Bluetooth:
        // Turning it off is immediate; turning it on first says it is experimental.
        // With it off there is no pass to register either: that row asks as well.
        if(bluetoothRow==0 && bluetoothOn)return Effect::ToggleBluetooth;
        if(bluetoothRow<2 && !bluetoothOn)askBluetooth();
        else if(bluetoothRow==1)page=Page::BeybladeX;
        else if(bluetoothRow==2){page=Page::ForgetPhones;forgetChosen=false;}
        else toSettings(Setting::Bluetooth);
        break;
      case Page::BeybladeX:break;  // A is the pass's button here: held, not tapped
      case Page::ForgetPhones:page=Page::Bluetooth;return forgetChosen?Effect::ForgetPhones:Effect::None;
      case Page::EnableBluetooth:page=enableFrom;return bluetoothOn?Effect::None:Effect::ToggleBluetooth;
      case Page::Battles:
        if(battleRow>=battleRows())battleRow=0;
        if(battleRow==BATTLE_AUTO_ROW) {
          // Battles are found over Bluetooth: with it off, this row leads to turning it on.
          if(!bluetoothOn){askBluetooth();break;}
          return Effect::ToggleBattles;
        }
        if(battleRow==BATTLE_MATCH_ROW)return Effect::LongerMatch;
        if(battleRow<BATTLE_RIVAL_ROW+rivals){rival=uint8_t(battleRow-BATTLE_RIVAL_ROW);page=Page::Rival;}
        else page=Page::Menu;
        break;
      case Page::Rival:page=Page::Battles;break;
      case Page::Training:
        switch(run.phase()) {
          case Training::Run::Phase::Ready:targetRow=0;page=Page::Targets;break;
          case Training::Run::Phase::Result:run.advance();break;
          case Training::Run::Phase::Summary:if(run.settled())openDrill(Training::nextDrill(drillAt()));break;
        }
        break;
      case Page::Drills:
        // The open drill again: back to its set, or its next one after a
        // finished set, which a launch made on the summary already belongs to.
        if(drillRow!=drillAt()){openDrill(drillRow);break;}
        if(run.finished())beginSet();
        page=Page::Training;
        break;
      case Page::Targets:turnTarget(false);break;
      case Page::HistoryMenu:case Page::NewSession:case Page::About:break;
    }
    return Effect::None;
  }
  Effect tapB() {
    switch(page) {
      case Page::Main:page=Page::Menu;menu=0;break;
      case Page::Analysis:return Effect::AnalysisStop;
      case Page::Menu:menu=(menu+1)%MENU_COUNT;break;
      case Page::History:return Effect::Older;
      case Page::Settings:setting=uint8_t(nextRow(setting));break;
      case Page::Edit:
        if(!editable(setting))return Effect::None;
        draft=nextValue(draft);return Effect::Preview;
      case Page::Tournament:return Effect::Tournament;
      case Page::Battery:break;
      case Page::Wipe:return Effect::CancelWipe;
      case Page::WearCheck:break;
      case Page::Bluetooth:bluetoothRow=(bluetoothRow+1)%4;break;
      case Page::BeybladeX:page=Page::Bluetooth;break;
      case Page::ForgetPhones:forgetChosen=!forgetChosen;break;
      case Page::EnableBluetooth:page=enableFrom;break;
      case Page::Battles:battleRow=uint8_t((battleRow+1)%battleRows());break;
      case Page::Rival:break;
      case Page::Training:drillRow=uint8_t(drillAt());page=Page::Drills;break;
      case Page::Drills:drillRow=uint8_t((drillRow+1)%Training::DRILL_COUNT);break;
      case Page::Targets:{TargetRow rows[TARGET_ROWS];targetRow=uint8_t((targetRow+1)%targetRows(rows));}break;
      case Page::HistoryMenu:case Page::NewSession:case Page::About:break;
    }
    return Effect::None;
  }
  Effect holdB(bool recap=false) {
    switch(page) {
      case Page::Edit:page=Page::Settings;return Effect::CancelEdit;
      case Page::Battery:toSettings(Setting::About);break;
      case Page::Bluetooth:toSettings(Setting::Bluetooth);break;
      case Page::History:case Page::Settings:case Page::WearCheck:case Page::Battles:
      case Page::HistoryMenu:case Page::NewSession:case Page::About:page=Page::Menu;break;
      case Page::Rival:page=Page::Battles;break;
      case Page::Training:run.close();page=Page::Menu;break;
      case Page::Drills:page=Page::Training;break;
      case Page::Targets:leaveTargets();break;
      case Page::ForgetPhones:case Page::BeybladeX:page=Page::Bluetooth;break;
      case Page::EnableBluetooth:page=enableFrom;break;
      case Page::Menu:page=Page::Main;break;
      case Page::Main:page=Page::Analysis;break;
      case Page::Analysis:page=Page::Main;break;
      case Page::Tournament:break;
      case Page::Wipe:return Effect::CancelWipe;
    }
    return Effect::None;
  }
  Effect holdA(bool recap=false) {
    if(page==Page::Tournament){page=Page::Main;return Effect::Tournament;}
    if(page==Page::Main && !recap){page=Page::Tournament;return Effect::Tournament;}
    if(page==Page::Targets)turnTarget(true);
    if(page==Page::Battles && battleRow==BATTLE_MATCH_ROW)return Effect::ShorterMatch;
    if(page==Page::Settings){setting=uint8_t(nextPage(setting));return Effect::None;}
    if(page==Page::Edit && editable(setting)){draft=previousValue(draft);return Effect::Preview;}
    return Effect::None;
  }
  // The highlighted setting's option after `value`, as B steps through them.
  uint8_t nextValue(uint8_t value)const {
    switch(Setting(setting)) {
      case Setting::Sleep:return value>=10?1:uint8_t(value+1);
      case Setting::Rpm:case Setting::Flip:case Setting::Sensor:case Setting::Mount:case Setting::ShakeWake:
      case Setting::BatteryIcon:case Setting::Bluetooth:return !value;
      case Setting::Brightness:return value>=100?10:uint8_t(value+10);
      case Setting::MinRpm:return MinRpm::next(value);
      case Setting::Theme:
        do value=uint8_t((value+1)%Appearance::ALL_THEMES);
        while(value>=Appearance::THEMES && !((customThemes>>(value-Appearance::THEMES))&1u));
        return value;
      case Setting::BestEffect:return uint8_t(EffectSet::next(Appearance::Effect(value),offeredEffects));
      case Setting::Celebrate:case Setting::Compass:case Setting::Sound:return uint8_t((value+1)%3);
      // Custom once the player has sent a picture.
      case Setting::Splash:return uint8_t((value+1)%(splashPicture?3:2));
      case Setting::WipeAll:case Setting::About:break;
    }
    return value;
  }
  // The option before it, for hold A (1.0.0): one step past the one wanted
  // used to take a whole lap. Found by going round, so it is always the exact
  // reverse of B. A value B never reaches (a theme since removed) has none
  // before it, and stays.
  uint8_t previousValue(uint8_t value)const {
    uint8_t at=value;
    for(unsigned i=0;i<256;++i){const uint8_t next=nextValue(at);if(next==value)return at;at=next;}
    return value;
  }
private:
  void toSettings(Setting row){page=Page::Settings;setting=uint8_t(row);}
};
// A button's press, from the pass it goes down to the one it comes up. It
// belongs to the screen it went down on (press_aim.h): once that is not what
// the buttons act on, the rest of it does nothing. Nor does its release after
// its hold has acted.
// What a hold does shows once a press is longer than a tap (1.0.0): before,
// every tap flashed the hold's label over the footer.
static constexpr uint32_t HOLD_SHOWS_MS=250;
struct Gesture {
  bool consumed=false;
  uint32_t owner=0;  // 0: nobody's, as for a press that only wakes the screen
  void press(uint32_t screen){owner=screen;consumed=!screen;}
  // Before anything acts on it, with the screen the buttons act on now.
  void aim(uint32_t screen){if(owner!=screen){consumed=true;owner=0;}}
  // Down long enough for its hold to show, and not acted on yet.
  bool showsHold(bool pressed,uint32_t heldMs)const{return pressed && !consumed && heldMs>=HOLD_SHOWS_MS;}
  bool hold(bool due){const bool acts=due && !consumed;if(due)consumed=true;return acts;}
  bool click(bool clicked)const{return clicked && !consumed;}
};
// Saved navigation layouts. 0.10: five settings, setting in 3 bits.
// 0.11: seven settings, setting in 3 bits, view at bit 12. 0.12: eight
// settings in 4 bits (9-12), view at bit 13. 0.13 adds Mount; distinguish
// its schema so the old Back row still opens Back instead of the new editor.
// Adding Wipe uses another schema and never resumes a destructive dialog.
// 0.15 inserts Celebrate after Best effect: older rows from Sound on move
// down one. 0.20.2 adds Shake to wake as value 10: Wipe all and Back move
// down one. 0.20.3 inserts Wear check at menu row 5: an older Back row (5)
// moves down one. Wear check itself wakes on its menu row, so no page value
// after Wipe is ever saved. 0.20.7 inserts Mic RPM at menu row 6: an older Back
// row moves down one again, and that page too wakes on its menu row. 0.20.8
// adds About (12) and Battery icon (13): the Settings Back row moves to 14,
// and About wakes on its Settings row. 0.20.9 adds Bluetooth to the Menu,
// which wakes on its row, and puts the Menu in a new order: an older state's
// row is found by what it was (MENU_ROWS_0208). Bluetooth is value 14 without
// a Settings row: Back moves to 15. Nine menu rows need a fourth bit, bit 14
// of that layout's magic (0x4e62, WAKE18: the Bluetooth prototype's builds
// used 0x4e60 and 0x4e61 for other layouts, which are not read). 0.21.0 adds
// Min RPM (15): Back moves to 16, which needs a fifth setting bit, bit 15
// (0x4e63, WAKE19, in the Min RPM builds before Battles). Battles is then
// inserted at menu row 3 under a new magic (0x4e64): a WAKE18 or WAKE19
// state's row is found by what it was (MENU_ROWS_0209). The Battles pages
// wake on their menu row. Settings rows are found by their value, so the
// 0.21.0 page order needs nothing else; older firmware rejects 0x4e64.
// 0.22.0 inserts Training at menu row 4 under a new magic (0x4e65): a 0.21.0
// state's row (WAKE20) is found by what it was (MENU_ROWS_0210). The Training
// pages wake on their menu row; older firmware rejects 0x4e65.
// 1.0.0 reorders the Menu to nine rows under a new magic (0x4e67; 0x4e66 were
// its unpublished Bey Compass builds): an eleven-row state's row is found by
// what it was (MENU_ROWS_0220). Bluetooth and About are Settings rows, where
// their pages wake; a state saved on the History list wakes on the launches,
// and one saved on New session on its Menu row. 1.1.0 adds Splash screen (17)
// under a new magic (0x4e68): Back moves to 18.
static constexpr uint32_t LEGACY_WAKE_MAGIC=0x4e560000,WAKE7_MAGIC=0x4e570000,
  WAKE8_MAGIC=0x4e580000,WAKE9_MAGIC=0x4e590000,WAKE10_MAGIC=0x4e5a0000,WAKE11_MAGIC=0x4e5b0000,
  WAKE12_MAGIC=0x4e5c0000,WAKE13_MAGIC=0x4e5d0000,WAKE14_MAGIC=0x4e5e0000,WAKE15_MAGIC=0x4e5f0000,WAKE18_MAGIC=0x4e620000,
  WAKE19_MAGIC=0x4e630000,WAKE20_MAGIC=0x4e640000,WAKE21_MAGIC=0x4e650000,WAKE22_MAGIC=0x4e660000,WAKE23_MAGIC=0x4e670000,WAKE_MAGIC=0x4e680000;
inline uint32_t encodeWake(State state,uint8_t tournamentView) {
  if(state.page==Page::Analysis)state.page=Page::Main;
  if(state.page==Page::Edit || state.page==Page::Wipe)state.page=Page::Settings;
  if(state.page==Page::WearCheck){state.page=Page::Menu;state.menu=WEAR_ROW;}
  if(state.page==Page::Bluetooth || state.page==Page::ForgetPhones || state.page==Page::EnableBluetooth || state.page==Page::BeybladeX){state.page=Page::Settings;state.setting=uint8_t(Setting::Bluetooth);}
  if(state.page==Page::Battles || state.page==Page::Rival){state.page=Page::Menu;state.menu=BATTLES_ROW;}
  if(state.page==Page::Training || state.page==Page::Drills || state.page==Page::Targets){state.page=Page::Menu;state.menu=TRAINING_ROW;}
  return WAKE_MAGIC|uint32_t(state.page)|(uint32_t(state.menu&7)<<4)|(uint32_t(state.menu>>3)<<14)|
    (uint32_t(state.history)<<7)|(uint32_t(state.setting&15)<<9)|(uint32_t(state.setting>>4)<<15)|(uint32_t(tournamentView)<<13);
}
// The restart that applies Bluetooth is the only one that saves where the
// player was, and only from the Bluetooth page: back to that page, where a
// phone pairs and Beyblade X is, not to the Settings row a sleep wakes on.
inline void afterRestart(State &state){if(state.page==Page::Settings && state.setting==unsigned(Setting::Bluetooth))state.page=Page::Bluetooth;}
inline bool decodeWake(uint32_t value,State &out,uint8_t &tournamentView) {
  State state;state.page=Page(value&15);state.history=(value>>7)&3;
  // WAKE22 and WAKE21 have the eleven-row Menu. WAKE21's Settings Back was
  // 16: that ID now opens Bey Compass, and it must still land on Back.
  const uint32_t magic16=value&0xffff0000;
  const bool splashless=magic16==WAKE23_MAGIC,current=magic16==WAKE_MAGIC || splashless,elevenRows=magic16==WAKE22_MAGIC || magic16==WAKE21_MAGIC,tenRows=magic16==WAKE20_MAGIC,minRpmRows=magic16==WAKE19_MAGIC,
    nineRows=minRpmRows || (value&0xffff8000)==WAKE18_MAGIC,fiveSettingBits=current || elevenRows || tenRows || minRpmRows;
  state.menu=((value>>4)&7)|(current || elevenRows || tenRows || nineRows?((value>>14)&1)<<3:0);
  // Each layout's Back row is the one after its last setting.
  unsigned setting=0,back=0;
  const auto wideMagic=current || elevenRows?WAKE_MAGIC:tenRows?WAKE20_MAGIC:minRpmRows?WAKE19_MAGIC:nineRows?WAKE18_MAGIC:value&0xffffc000;
  if(wideMagic==WAKE_MAGIC || wideMagic==WAKE20_MAGIC || wideMagic==WAKE19_MAGIC || wideMagic==WAKE18_MAGIC || wideMagic==WAKE15_MAGIC || wideMagic==WAKE14_MAGIC || wideMagic==WAKE13_MAGIC || wideMagic==WAKE12_MAGIC || wideMagic==WAKE11_MAGIC || wideMagic==WAKE10_MAGIC || wideMagic==WAKE9_MAGIC || wideMagic==WAKE8_MAGIC) {
    setting=((value>>9)&15)|(fiveSettingBits?((value>>15)&1)<<4:0);tournamentView=(value>>13)&1;
    back=wideMagic==WAKE8_MAGIC?8:wideMagic==WAKE9_MAGIC?9:wideMagic==WAKE10_MAGIC?10:wideMagic==WAKE11_MAGIC?11:
      splashless || magic16==WAKE22_MAGIC?17:current?SETTING_COUNT:fiveSettingBits?16:wideMagic==WAKE18_MAGIC?15:wideMagic==WAKE15_MAGIC?14:12;  // 12: Back in 0.20.2-0.20.7 (WAKE12-WAKE14)
  }
  else {
    const auto magic=value&0xffffe000;
    if(magic!=WAKE7_MAGIC && magic!=LEGACY_WAKE_MAGIC)return false;
    back=magic==LEGACY_WAKE_MAGIC?5:7;
    setting=(value>>9)&7;tournamentView=(value>>12)&1;
  }
  if(setting>back)return false;
  if(setting==back)setting=SETTING_COUNT;
  else if(wideMagic!=WAKE_MAGIC && wideMagic!=WAKE20_MAGIC && wideMagic!=WAKE19_MAGIC && wideMagic!=WAKE18_MAGIC && wideMagic!=WAKE15_MAGIC && wideMagic!=WAKE14_MAGIC && wideMagic!=WAKE13_MAGIC && wideMagic!=WAKE12_MAGIC) {
    // In the 0.15-0.20.1 numbering (WAKE11): Celebrate is 7, Wipe all 10.
    if(wideMagic!=WAKE11_MAGIC && setting>=7)++setting;
    if(setting==10)setting=unsigned(Setting::WipeAll);
  }
  state.setting=uint8_t(setting);
  const unsigned rows=current?MENU_COUNT:elevenRows?11:tenRows?10:nineRows?9:wideMagic==WAKE15_MAGIC || wideMagic==WAKE14_MAGIC?8:wideMagic==WAKE13_MAGIC?7:6;
  if(uint8_t(state.page)>uint8_t(Page::Wipe) || state.page==Page::Edit || state.page==Page::Wipe ||
     state.menu>=rows || state.setting>SETTING_COUNT)return false;
  // Each older layout's last row was Back; its other rows are where they are now.
  if(elevenRows)state.menu=uint8_t(MENU_ROWS_0220[state.menu]);
  else if(tenRows)state.menu=uint8_t(MENU_ROWS_0210[state.menu]);
  else if(nineRows)state.menu=uint8_t(MENU_ROWS_0209[state.menu]);
  else if(!current)state.menu=state.menu==rows-1?uint8_t(BACK_ROW):uint8_t(MENU_ROWS_0208[state.menu]);
  // The pages 1.0.0 no longer has (the History list's own Back row was 3).
  if(state.history>=HISTORY_VIEWS)state.history=0;
  if(state.page==Page::HistoryMenu){state.page=Page::History;state.history=0;}  // its row was only highlighted
  if(state.page==Page::NewSession){state.page=Page::Menu;state.menu=NEW_SESSION_ROW;}
  out=state;return true;
}
}

#include "controls.h"
#include <cassert>
#include <iostream>
using namespace Controls;
int main() {
  State s;assert(s.autoRecap() && s.tapA()==Effect::Recap);
  assert(s.holdB(true)==Effect::None && s.page==Page::Analysis);
  assert(!s.autoRecap() && s.tapA()==Effect::AnalysisReplay);
  assert(s.tapB()==Effect::AnalysisStop && s.holdA()==Effect::None && s.page==Page::Analysis);
  assert(s.holdB()==Effect::None && s.page==Page::Main);
  s.tapB();assert(s.page==Page::Menu && s.menu==0 && !s.autoRecap());
  // History opens the launches at once (1.0.0; a list of its views came
  // first): A steps through the views, B goes back in time, hold B leaves.
  s.menu=HISTORY_ROW;assert(s.tapA()==Effect::None && s.page==Page::History && s.history==0);
  for(unsigned view=0;view<HISTORY_VIEWS;++view) {
    assert(s.history==view && s.tapB()==Effect::Older && s.holdA()==Effect::None && s.history==view);
    assert(s.tapA()==Effect::HistoryView && s.page==Page::History);
  }
  assert(s.history==0);s.tapA();
  assert(s.holdB()==Effect::None && s.page==Page::Menu && s.menu==HISTORY_ROW);
  s.tapA();assert(s.history==0);s.holdB();
  // New session starts at one press and lands on Main, where "New session
  // ready" shows. Before 1.0.0 it asked first, then returned to the Menu.
  s.menu=NEW_SESSION_ROW;assert(s.tapA()==Effect::NewSession && s.page==Page::Main);
  s.page=Page::Menu;
  // The Menu's order (1.0.0), and B walks it top to bottom. Presses from Main,
  // the opening B included: Training 2, the launches 3, New session 4, Settings 5.
  static_assert(TRAINING_ROW==0 && HISTORY_ROW==1 && NEW_SESSION_ROW==2 && SETTINGS_ROW==3 && BATTLES_ROW==4 && TOURNAMENT_ROW==5 &&
                ANALYSIS_ROW==6 && WEAR_ROW==7 && BACK_ROW==8 && MENU_COUNT==9);
  static_assert(MENU_GROUPS==((1u<<BATTLES_ROW)|(1u<<BACK_ROW)));
  {State m;m.page=Page::Menu;for(unsigned row=0;row<MENU_COUNT;++row){assert(m.menu==row);m.tapB();}assert(m.menu==0);}
  auto presses=[](State &m,uint8_t row){unsigned n=1;m.tapB();while(m.menu!=row){m.tapB();++n;}m.tapA();return n+1;};
  {State m;assert(presses(m,TRAINING_ROW)==2 && m.page==Page::Training);}
  {State m;assert(presses(m,HISTORY_ROW)==3 && m.page==Page::History);}
  {State m;assert(presses(m,NEW_SESSION_ROW)==4 && m.page==Page::Main);}
  // A new unit's Settings open on Brightness, with Sound under it.
  {State m;assert(presses(m,SETTINGS_ROW)==5 && m.page==Page::Settings && m.setting==unsigned(Setting::Brightness));
   m.tapB();assert(m.setting==unsigned(Setting::Sound) && m.tapA()==Effect::BeginEdit);}
  s.menu=SETTINGS_ROW;s.tapA();assert(s.page==Page::Settings);
  // Every row but Wipe all and About has an editor, Battery icon (0.20.8) too.
  assert(!editable(unsigned(Setting::WipeAll)) && !editable(unsigned(Setting::About)) && editable(unsigned(Setting::BatteryIcon)));
  assert(!editable(SETTING_COUNT));
  // The corner battery shows on the Menu, Battles and Settings pages only, not Main (owner, 2026-11-05).
  for(unsigned page=0;page<=unsigned(Page::Targets);++page) {
    const Page p=Page(page);
    const bool menus=p==Page::Menu || p==Page::Settings || p==Page::Edit || p==Page::Battles ||
      p==Page::Drills || p==Page::Targets;
    assert(showsCornerBattery(p)==menus);
  }
  assert(!showsCornerBattery(Page::Main) && !showsCornerBattery(Page::History) && !showsCornerBattery(Page::Battery));
  // Main shows it while the unit charges, and only Main adds that (owner, 2026-11-11).
  for(unsigned page=0;page<=unsigned(Page::Targets);++page)assert(showsChargingBattery(Page(page))==(Page(page)==Page::Main));
  // Main shows it while charging, and from 10% down on battery (1.0.0).
  assert(mainShowsBattery(true,80) && mainShowsBattery(false,10) && mainShowsBattery(false,0) && !mainShowsBattery(false,11) && !mainShowsBattery(false,-1));
  for(unsigned row=0;row<SETTING_COUNT;++row) {
    // Bluetooth's row opens its page; HIL alone reaches its editor.
    if(!editable(row) || row==unsigned(Setting::Bluetooth))continue;
    s.setting=row;assert(s.tapA()==Effect::BeginEdit && s.page==Page::Edit);
    assert(s.tapA()==Effect::Apply && s.page==Page::Edit); // Backend must confirm success.
    assert(s.holdB()==Effect::CancelEdit && s.page==Page::Settings);
  }
  s.page=Page::Settings;s.setting=unsigned(Setting::WipeAll);
  assert(s.tapA()==Effect::BeginWipe && s.page==Page::Wipe);
  assert(s.tapA()==Effect::ConfirmWipe && s.holdA()==Effect::None);
  assert(s.tapB()==Effect::CancelWipe && s.holdB()==Effect::CancelWipe);
  s.page=Page::Settings; // The sketch consumes CancelWipe before navigating.
  // Settings (1.0.0): three full pages by use, Back under the last one's rows. B walks every row once; hold A
  // turns the page, to its first row, from any row of the page before.
  {
    static_assert(SETTINGS_PAGES==3 && PAGE_ROWS==6);
    const Setting firsts[]={Setting::Brightness,Setting::Flip,Setting::Rpm};
    unsigned row=unsigned(ORDER[0]),seen=0,mask=0;
    do{assert(position(row)==seen);mask|=1u<<row;row=nextRow(row);++seen;}while(row!=unsigned(ORDER[0]) && seen<40);
    assert(seen==ROWS+1 && mask==(1u<<(SETTING_COUNT+1))-1);
    State p;p.page=Page::Settings;
    for(unsigned at=0;at<=ROWS;++at) {
      p.setting=uint8_t(rowAt(at));
      assert(p.holdA()==Effect::None && p.page==Page::Settings && p.setting==unsigned(firsts[(std::min(at/PAGE_ROWS,2u)+1)%3]));  // Back is on the last page
    }
    assert(position(SETTING_COUNT)==ROWS && nextRow(SETTING_COUNT)==unsigned(Setting::Brightness));
    assert(position(unsigned(Setting::WipeAll))==ROWS-1);
  }
  // The Device row (Setting::About) opens the Device page, which edits
  // nothing: A or hold B returns to its row, B does nothing there.
  s.setting=unsigned(Setting::About);
  assert(s.tapA()==Effect::None && s.page==Page::Battery && !s.autoRecap());
  assert(s.tapB()==Effect::None && s.holdA()==Effect::None && s.page==Page::Battery);
  assert(s.tapA()==Effect::None && s.page==Page::Settings && s.setting==unsigned(Setting::About));
  s.tapA();assert(s.holdB()==Effect::None && s.page==Page::Settings && s.setting==unsigned(Setting::About));
  s.setting=SETTING_COUNT;s.tapA();assert(s.page==Page::Menu);
  s.menu=WEAR_ROW;s.tapA();assert(s.page==Page::WearCheck && !s.autoRecap() && s.wear.totalAccepted()==0);
  assert(s.wear.observePull(1,true,3250,WearCheck::Tilt(true,1.0f,0.0f,0.0f))==WearCheck::Outcome::Accepted && s.wear.totalAccepted()==1);
  assert(s.tapB()==Effect::None && s.page==Page::WearCheck && s.wear.totalAccepted()==1);
  // A takes back the last pull, not the whole check (test_wear_check.cpp).
  assert(s.wear.observePull(2,true,3260,WearCheck::Tilt(true,1.0f,0.0f,0.0f))==WearCheck::Outcome::Accepted && s.wear.totalAccepted()==2);
  assert(s.tapA()==Effect::None && s.page==Page::WearCheck && s.wear.totalAccepted()==1);
  assert(s.holdB()==Effect::None && s.page==Page::Menu && s.menu==WEAR_ROW);
  s.menu=BACK_ROW;s.tapA();assert(s.page==Page::Main);s.page=Page::Menu;s.menu=WEAR_ROW;
  s.holdB();assert(s.page==Page::Main);
  assert(s.holdA(true)==Effect::None && s.page==Page::Main);
  assert(s.holdA()==Effect::Tournament && s.page==Page::Tournament && !s.autoRecap());
  assert(s.tapA()==Effect::TournamentHint && s.holdB()==Effect::None && s.page==Page::Tournament);
  assert(s.tapB()==Effect::Tournament && s.page==Page::Tournament);
  assert(s.holdA()==Effect::Tournament && s.page==Page::Main);
  // Best effect cycles Random, the offered effects (the default set: the 16
  // of 0.16) and Off.
  for(unsigned row=0;row<SETTING_COUNT;++row) {
    if(!editable(row))continue;
    const bool minRpm=row==unsigned(Setting::MinRpm);
    s.page=Page::Edit;s.setting=row;s.draft=row==0?3:row==2?40:minRpm?MinRpm::DEFAULT_STEPS:0;
    const unsigned original=s.draft,cycle=row==0 || row==2?10:row==5?Appearance::THEMES:row==6?EffectSet::count(s.offeredEffects)+2:row==7 || row==8 || row==unsigned(Setting::Compass)?3:
      minRpm?MinRpm::MAX_STEPS-MinRpm::MIN_STEPS+1:2;
    for(unsigned i=0;i<cycle;++i)assert(s.tapB()==Effect::Preview);
    assert(s.draft==original);
    // Hold A is the exact reverse of B, from every value, all the way round.
    for(unsigned i=0;i<cycle;++i) {
      const uint8_t at=s.draft;s.tapB();
      assert(s.holdA()==Effect::Preview && s.page==Page::Edit && s.draft==at);
      s.holdA();
    }
    assert(s.draft==original);
  }
  // Every theme is reachable exactly once from every saved starting choice.
  for(unsigned start=0;start<Appearance::THEMES;++start) {
    s.page=Page::Edit;s.setting=unsigned(Setting::Theme);s.draft=start;
    unsigned visited=0;
    for(unsigned i=0;i<Appearance::THEMES;++i){visited|=1u<<s.draft;assert(s.tapB()==Effect::Preview);}
    assert(s.draft==start && visited==(1u<<Appearance::THEMES)-1);
  }
  // A custom theme is stepped back over too, and a removed one stays put.
  s.setting=unsigned(Setting::Theme);s.customThemes=0b101;s.draft=0;
  s.holdA();assert(s.draft==Appearance::THEMES+2);s.holdA();assert(s.draft==Appearance::THEMES);s.holdA();assert(s.draft==Appearance::THEMES-1);
  s.draft=Appearance::THEMES+1;s.holdA();assert(s.draft==Appearance::THEMES+1);
  s.customThemes=0;
  // Splash screen: Off and LaunchLab, and Custom once a picture is stored.
  static_assert(unsigned(Setting::Splash)==17);  // the protocol's id
  s.setting=unsigned(Setting::Splash);s.draft=0;
  s.tapB();assert(s.draft==1);s.tapB();assert(s.draft==0);s.holdA();assert(s.draft==1);
  s.splashPicture=true;s.tapB();assert(s.draft==2);s.tapB();assert(s.draft==0);s.holdA();assert(s.draft==2);
  // The picture went while its choice was open: B leads back to what there is.
  s.splashPicture=false;s.tapB();assert(s.draft<2);
  // Hold/release must never execute both actions, including a synthetic
  // library release click and a new short press immediately afterwards.
  {
    Gesture hold;hold.press(7);assert(!hold.hold(false) && !hold.click(false));
    assert(!hold.showsHold(true,0) && !hold.showsHold(true,HOLD_SHOWS_MS-1) && hold.showsHold(true,HOLD_SHOWS_MS));
    assert(!hold.showsHold(false,HOLD_SHOWS_MS));              // released: a tap never showed it
    assert(hold.hold(true) && !hold.showsHold(true,2000));      // acted on: nothing left to show
  }
  Gesture gesture;gesture.press(7);assert(!gesture.click(false));
  assert(gesture.click(true));
  gesture.press(7);assert(gesture.hold(true));
  assert(!gesture.click(true));gesture.press(7);
  assert(gesture.click(true));
  // A press is its own screen's: once that is not on top the rest of it does
  // nothing, also when it comes back. A press on none does nothing at all.
  gesture.press(7);gesture.aim(7);assert(gesture.showsHold(true,HOLD_SHOWS_MS));
  gesture.aim(8);assert(!gesture.showsHold(true,HOLD_SHOWS_MS) && !gesture.hold(true) && !gesture.click(true));
  gesture.aim(7);assert(!gesture.click(true));
  gesture.press(8);gesture.aim(8);assert(gesture.click(true));
  gesture.press(0);assert(!gesture.showsHold(true,HOLD_SHOWS_MS) && !gesture.hold(true) && !gesture.click(true));
  for(unsigned page=0;page<=unsigned(Page::Targets);++page)
    for(unsigned menu=0;menu<MENU_COUNT;++menu)for(unsigned setting=0;setting<=SETTING_COUNT;++setting)for(uint8_t view=0;view<2;++view) {
      State before;before.page=Page(page);before.menu=menu;before.setting=setting;before.history=2;
      State after;uint8_t saved=99;
      // Wear check, the Battles pages and Training's wake on their Menu rows
      // (a fresh check, no drill open), Analysis on Main (the mic off) and the
      // Bluetooth pages on their Settings row: no page value beyond Wipe is
      // ever saved. The three pages 1.0.0 retired are never open; a record of
      // one still opens what took its place.
      const Page p=before.page;
      const bool wear=p==Page::WearCheck,analysis=p==Page::Analysis,battles=p==Page::Battles || p==Page::Rival;
      const bool bluetooth=p==Page::Bluetooth || p==Page::ForgetPhones || p==Page::EnableBluetooth || p==Page::BeybladeX;
      const bool training=p==Page::Training || p==Page::Drills || p==Page::Targets,session=p==Page::NewSession;
      if(p==Page::About){assert(!decodeWake(encodeWake(before,view),after,saved));continue;}
      assert(decodeWake(encodeWake(before,view),after,saved));
      assert(after.page==(p==Page::Edit || p==Page::Wipe || bluetooth?Page::Settings:analysis?Page::Main:
        wear || battles || training || session?Page::Menu:p==Page::HistoryMenu?Page::History:p));
      assert(after.menu==(wear?WEAR_ROW:battles?BATTLES_ROW:training?TRAINING_ROW:session?NEW_SESSION_ROW:menu) && after.history==(p==Page::HistoryMenu?0:2) && saved==view);
      assert(!after.run.active());
      assert(after.setting==(bluetooth?unsigned(Setting::Bluetooth):setting));
    }
  State out;uint8_t view=0;
  // Older menus were in the order their rows were added: History, New session,
  // Battery, Settings, Tournament, then String wear check (0.20.3) and Mic RPM
  // (0.20.7), with Back last. A saved row wakes on the same thing in today's
  // order; Battery, now the Device page, is under Settings.
  const uint8_t was[]={HISTORY_ROW,NEW_SESSION_ROW,SETTINGS_ROW,SETTINGS_ROW,TOURNAMENT_ROW,WEAR_ROW,ANALYSIS_ROW};
  // 0.20.2 and earlier: six rows, Back at 5.
  for(uint32_t magic:{WAKE12_MAGIC,WAKE11_MAGIC,WAKE10_MAGIC,WAKE9_MAGIC,WAKE8_MAGIC,WAKE7_MAGIC,LEGACY_WAKE_MAGIC}) {
    for(unsigned row=0;row<5;++row)assert(decodeWake(magic|uint32_t(Page::Menu)|(row<<4),out,view) && out.page==Page::Menu && out.menu==was[row]);
    assert(decodeWake(magic|uint32_t(Page::Menu)|(5u<<4),out,view) && out.menu==BACK_ROW);
    assert(!decodeWake(magic|uint32_t(Page::Menu)|(6u<<4),out,view));
  }
  // 0.20.3-0.20.5 (WAKE13): seven rows, Back at 6.
  for(unsigned row=0;row<6;++row)assert(decodeWake(WAKE13_MAGIC|uint32_t(Page::Menu)|(row<<4),out,view) && out.menu==was[row]);
  assert(decodeWake(WAKE13_MAGIC|uint32_t(Page::Menu)|(6u<<4),out,view) && out.menu==BACK_ROW);
  assert(!decodeWake(WAKE13_MAGIC|uint32_t(Page::Menu)|(7u<<4),out,view));
  assert(decodeWake(WAKE13_MAGIC|uint32_t(Page::Settings)|(10u<<9),out,view) && out.setting==10);
  // 0.20.7 (WAKE14) and 0.20.8 (WAKE15): eight rows, Back at 7.
  for(uint32_t magic:{WAKE14_MAGIC,WAKE15_MAGIC}) {
    for(unsigned row=0;row<7;++row)assert(decodeWake(magic|uint32_t(Page::Menu)|(row<<4),out,view) && out.menu==was[row]);
    assert(decodeWake(magic|uint32_t(Page::Menu)|(7u<<4),out,view) && out.menu==BACK_ROW);
  }
  // 0.20.9-0.20.11 (WAKE18) and the Min RPM builds (WAKE19): nine rows in the
  // grouped order, without Battles. A saved row wakes on the same thing;
  // Device and Bluetooth are under Settings since 1.0.0.
  {
    const uint8_t nine[]={HISTORY_ROW,NEW_SESSION_ROW,TOURNAMENT_ROW,WEAR_ROW,ANALYSIS_ROW,SETTINGS_ROW,SETTINGS_ROW,SETTINGS_ROW,BACK_ROW};
    for(uint32_t magic:{WAKE18_MAGIC,WAKE19_MAGIC}) {
      for(unsigned row=0;row<9;++row)
        assert(decodeWake(magic|uint32_t(Page::Menu)|((row&7)<<4)|((row>>3)<<14),out,view) && out.page==Page::Menu && out.menu==nine[row]);
      assert(!decodeWake(magic|0x4000u|(1u<<4)|uint32_t(Page::Menu),out,view));  // its row 9 did not exist
      assert(decodeWake(magic|uint32_t(Page::Tournament)|(1u<<13),out,view) && out.page==Page::Tournament && view==1);
      assert(!decodeWake(magic|uint32_t(Page::Bluetooth),out,view) && !decodeWake(magic|uint32_t(Page::Wipe),out,view));
    }
    // The Min RPM builds' settings are today's, with the fifth bit.
    assert(decodeWake(WAKE19_MAGIC|uint32_t(Page::Settings)|(15u<<9),out,view) && out.setting==unsigned(Setting::MinRpm));
    assert(decodeWake(WAKE19_MAGIC|uint32_t(Page::Settings)|0x8000u,out,view) && out.setting==SETTING_COUNT);
    assert(!decodeWake(WAKE19_MAGIC|0x8000u|(1u<<9)|uint32_t(Page::Settings),out,view));
    static_assert(WAKE18_MAGIC==0x4e620000 && WAKE19_MAGIC==0x4e630000 && WAKE20_MAGIC==0x4e640000 && WAKE21_MAGIC==0x4e650000 && WAKE22_MAGIC==0x4e660000 && WAKE23_MAGIC==0x4e670000 && WAKE_MAGIC==0x4e680000);
  }
  // 0.21.0 (WAKE20): ten rows, with Battles and before Training. A saved row
  // wakes on the same thing. Its settings are today's.
  {
    const uint8_t ten[]={HISTORY_ROW,NEW_SESSION_ROW,TOURNAMENT_ROW,BATTLES_ROW,WEAR_ROW,ANALYSIS_ROW,SETTINGS_ROW,SETTINGS_ROW,SETTINGS_ROW,BACK_ROW};
    for(unsigned row=0;row<10;++row)
      assert(decodeWake(WAKE20_MAGIC|uint32_t(Page::Menu)|((row&7)<<4)|((row>>3)<<14),out,view) && out.page==Page::Menu && out.menu==ten[row]);
    assert(!decodeWake(WAKE20_MAGIC|0x4000u|(2u<<4)|uint32_t(Page::Menu),out,view));  // its row 10 did not exist
    assert(decodeWake(WAKE20_MAGIC|uint32_t(Page::Tournament)|(1u<<13),out,view) && out.page==Page::Tournament && view==1);
    assert(decodeWake(WAKE20_MAGIC|uint32_t(Page::Settings)|(15u<<9),out,view) && out.setting==unsigned(Setting::MinRpm));
    assert(decodeWake(WAKE20_MAGIC|uint32_t(Page::Settings)|0x8000u,out,view) && out.setting==SETTING_COUNT);
    assert(!decodeWake(WAKE20_MAGIC|uint32_t(Page::Bluetooth),out,view) && !decodeWake(WAKE20_MAGIC|uint32_t(Page::Wipe),out,view));
  }
  // 0.22.0-0.22.2 (WAKE21) and the Bey Compass builds (WAKE22): eleven rows,
  // with Training. The numbers are the ones those releases wrote.
  for(uint32_t magic:{WAKE21_MAGIC,WAKE22_MAGIC}) {
    const uint8_t eleven[]={HISTORY_ROW,NEW_SESSION_ROW,TOURNAMENT_ROW,BATTLES_ROW,TRAINING_ROW,WEAR_ROW,ANALYSIS_ROW,SETTINGS_ROW,SETTINGS_ROW,SETTINGS_ROW,BACK_ROW};
    for(unsigned row=0;row<11;++row)
      assert(decodeWake(magic|1u|((row&7)<<4)|((row>>3)<<14),out,view) && out.page==Page::Menu && out.menu==eleven[row]);
    assert(!decodeWake(magic|0x4000u|(3u<<4)|1u,out,view));  // its row 11 did not exist
    // The History list (page 2) opens the launches, whichever row it stood on:
    // the row was only highlighted, not opened. New session (7) is its Menu row; Device (4) and an
    // open history page (3) are themselves.
    for(unsigned history=0;history<4;++history)
      assert(decodeWake(magic|2u|(history<<7),out,view) && out.page==Page::History && out.history==0);
    assert(decodeWake(magic|3u|(2u<<7),out,view) && out.page==Page::History && out.history==2);
    assert(decodeWake(magic|7u|(1u<<4),out,view) && out.page==Page::Menu && out.menu==NEW_SESSION_ROW);
    assert(decodeWake(magic|4u|(7u<<4),out,view) && out.page==Page::Battery);
    assert(decodeWake(magic|8u|(1u<<13),out,view) && out.page==Page::Tournament && view==1);
  }
  // Today's own rows are saved as they are.
  for(uint32_t magic:{WAKE23_MAGIC,WAKE_MAGIC}) {
    for(unsigned row=0;row<8;++row)assert(decodeWake(magic|uint32_t(Page::Menu)|(row<<4),out,view) && out.menu==row);
    assert(decodeWake(magic|0x4000u|uint32_t(Page::Menu),out,view) && out.menu==BACK_ROW);
    assert(decodeWake(magic|uint32_t(Page::Tournament)|(1u<<13),out,view) && out.page==Page::Tournament && view==1);
  }
  // 0.20.7 (WAKE14): Settings Back at 12, where About is now: it still opens Back.
  assert(decodeWake(WAKE14_MAGIC|uint32_t(Page::Settings)|(12u<<9)|(1u<<13),out,view) && out.setting==SETTING_COUNT && view==1);
  assert(decodeWake(WAKE14_MAGIC|uint32_t(Page::Settings)|(11u<<9),out,view) && out.setting==unsigned(Setting::WipeAll));
  // 0.20.8 (WAKE15): About and Battery icon, Back at 14.
  assert(decodeWake(WAKE15_MAGIC|uint32_t(Page::Settings)|(12u<<9),out,view) && out.setting==unsigned(Setting::About));
  assert(decodeWake(WAKE15_MAGIC|uint32_t(Page::Settings)|(13u<<9),out,view) && out.setting==unsigned(Setting::BatteryIcon));
  assert(decodeWake(WAKE15_MAGIC|uint32_t(Page::Settings)|(14u<<9)|(1u<<13),out,view) && out.setting==SETTING_COUNT && view==1);
  assert(!decodeWake(WAKE15_MAGIC|uint32_t(Page::Settings)|(15u<<9),out,view));
  assert(!decodeWake(WAKE15_MAGIC|0x4000u|uint32_t(Page::Menu),out,view));
  // 0.20.9 (WAKE18): the same Settings values, Back at 15.
  assert(decodeWake(WAKE18_MAGIC|uint32_t(Page::Settings)|(12u<<9),out,view) && out.setting==unsigned(Setting::About));
  assert(decodeWake(WAKE18_MAGIC|uint32_t(Page::Settings)|(13u<<9),out,view) && out.setting==unsigned(Setting::BatteryIcon));
  assert(decodeWake(WAKE18_MAGIC|uint32_t(Page::Settings)|(14u<<9),out,view) && out.setting==unsigned(Setting::Bluetooth));
  assert(decodeWake(WAKE18_MAGIC|uint32_t(Page::Settings)|(15u<<9),out,view) && out.setting==SETTING_COUNT);
  assert(decodeWake(WAKE18_MAGIC|0x4000u|uint32_t(Page::Menu),out,view) && out.menu==BACK_ROW);
  assert(!decodeWake(WAKE18_MAGIC|0x8000u,out,view));  // its magic's own bit
  // The previous Back row (16) becomes Compass only in the new layout.
  {
    State row;row.page=Page::Settings;row.setting=unsigned(Setting::MinRpm);
    const uint32_t code=encodeWake(row,0);assert(!(code&0x8000u) && ((code>>9)&15)==15);
    assert(decodeWake(code,out,view) && out.setting==unsigned(Setting::MinRpm));
    row.setting=SETTING_COUNT;assert(encodeWake(row,0)&0x8000u);
    assert(decodeWake(encodeWake(row,0),out,view) && out.setting==SETTING_COUNT);
    assert(decodeWake(WAKE21_MAGIC|0x8000u|uint32_t(Page::Settings),out,view) && out.setting==SETTING_COUNT);
    assert(!decodeWake(WAKE21_MAGIC|0x8000u|(1u<<9)|uint32_t(Page::Settings),out,view));
    assert(decodeWake(WAKE_MAGIC|0x8000u|uint32_t(Page::Settings),out,view) && out.setting==unsigned(Setting::Compass));
    // 1.0.0 and 1.0.1 (WAKE23): Back at 17, where Splash screen is now. It still opens Back.
    assert(decodeWake(WAKE23_MAGIC|0x8000u|uint32_t(Page::Settings),out,view) && out.setting==unsigned(Setting::Compass));
    assert(decodeWake(WAKE23_MAGIC|0x8000u|(1u<<9)|uint32_t(Page::Settings),out,view) && out.setting==SETTING_COUNT);
    assert(!decodeWake(WAKE23_MAGIC|0x8000u|(2u<<9)|uint32_t(Page::Settings),out,view));
    assert(decodeWake(WAKE_MAGIC|0x8000u|(1u<<9)|uint32_t(Page::Settings),out,view) && out.setting==unsigned(Setting::Splash));
    assert(decodeWake(WAKE_MAGIC|0x8000u|(2u<<9)|uint32_t(Page::Settings),out,view) && out.setting==SETTING_COUNT);
    assert(!decodeWake(WAKE_MAGIC|0x8000u|(3u<<9)|uint32_t(Page::Settings),out,view));
  }
  // Nine menu rows: Back, row 8, takes bit 14.
  {
    State menu;menu.page=Page::Menu;uint8_t saved=0;
    menu.menu=BACK_ROW;assert(encodeWake(menu,0)&0x4000u);
    assert(decodeWake(encodeWake(menu,0),out,saved) && out.page==Page::Menu && out.menu==BACK_ROW);
    menu.menu=7;assert(!(encodeWake(menu,0)&0x4000u) && decodeWake(encodeWake(menu,0),out,saved) && out.menu==7);
    assert(!decodeWake(WAKE_MAGIC|0x4000u|(1u<<4),out,saved)); // Row 9 does not exist.
    assert(!decodeWake(WAKE18_MAGIC|0x8000u,out,saved));
    // The Bluetooth prototype's own layouts (0.20.5-sticks3-ble) are not read.
    assert(!decodeWake(0x4e600000u|uint32_t(Page::Menu),out,saved) && !decodeWake(0x4e610000u|uint32_t(Page::Menu),out,saved));
  }
  // The Bluetooth page: from its Settings row; B walks On/Off, Beyblade X, Forget phones, Back.
  // Off, A on its row asks first (it is experimental): A turns it on, B or hold
  // B goes back. On, A turns it off at one press. Hold B returns; Forget takes
  // a choice, and comes back here.
  {
    State p;p.page=Page::Settings;p.setting=unsigned(Setting::Bluetooth);uint8_t saved=0;
    auto wakes=[&]{return decodeWake(encodeWake(p,0),out,saved) && out.page==Page::Settings && out.setting==unsigned(Setting::Bluetooth);};
    assert(p.tapA()==Effect::None && p.page==Page::Bluetooth && p.bluetoothRow==0 && !p.autoRecap());
    assert(p.tapA()==Effect::None && p.page==Page::EnableBluetooth && !p.autoRecap());
    assert(wakes());
    assert(p.tapB()==Effect::None && p.page==Page::Bluetooth && p.bluetoothRow==0); // B goes back.
    p.tapA();assert(p.holdA()==Effect::None && p.page==Page::EnableBluetooth); // A held is not an answer.
    assert(p.holdB()==Effect::None && p.page==Page::Bluetooth); // Hold B never turns it on.
    // Beyblade X needs it, so its row asks as well.
    p.tapB();assert(p.bluetoothRow==1 && p.tapA()==Effect::None && p.page==Page::EnableBluetooth);
    assert(p.tapB()==Effect::None && p.page==Page::Bluetooth && p.bluetoothRow==1);p.bluetoothRow=0;
    p.tapA();assert(p.tapA()==Effect::ToggleBluetooth && p.page==Page::Bluetooth);
    // The restart that applies it comes back to this page; a sleep wakes on the Settings row.
    assert(decodeWake(encodeWake(p,0),out,saved));afterRestart(out);
    assert(out.page==Page::Bluetooth && out.bluetoothRow==0 && out.holdB()==Effect::None && out.page==Page::Settings && out.setting==unsigned(Setting::Bluetooth));
    for(uint8_t row=0;row<MENU_COUNT;++row){State q;q.page=Page::Menu;q.menu=row;afterRestart(q);assert(q.page==Page::Menu && q.menu==row);}
    for(unsigned row=0;row<=SETTING_COUNT;++row)if(row!=unsigned(Setting::Bluetooth)){State q;q.page=Page::Settings;q.setting=uint8_t(row);afterRestart(q);assert(q.page==Page::Settings && q.setting==row);}
    {State q;afterRestart(q);assert(q.page==Page::Main);}
    p.bluetoothOn=true; // The sketch keeps it current.
    assert(p.tapA()==Effect::ToggleBluetooth && p.page==Page::Bluetooth); // Off needs no notice.
    // Already on (the phone cannot do this, but a stale page could): no second toggle.
    p.page=Page::EnableBluetooth;assert(p.tapA()==Effect::None && p.page==Page::Bluetooth);
    assert(!decodeWake(WAKE_MAGIC|uint32_t(Page::Bluetooth),out,saved) && !decodeWake(WAKE_MAGIC|uint32_t(Page::ForgetPhones),out,saved));
    assert(wakes());
    // Beyblade X: A is the pass's button there, so a tap changes nothing; B
    // or hold B goes back to its row. It wakes on the Bluetooth Settings row.
    assert(p.tapB()==Effect::None && p.bluetoothRow==1);
    assert(p.tapA()==Effect::None && p.page==Page::BeybladeX && !p.autoRecap());
    assert(p.tapA()==Effect::None && p.page==Page::BeybladeX && p.holdA()==Effect::None && p.page==Page::BeybladeX);
    assert(wakes());
    assert(p.tapB()==Effect::None && p.page==Page::Bluetooth && p.bluetoothRow==1);
    p.tapA();assert(p.holdB()==Effect::None && p.page==Page::Bluetooth && p.bluetoothRow==1);
    assert(p.tapB()==Effect::None && p.bluetoothRow==2);
    assert(p.tapA()==Effect::None && p.page==Page::ForgetPhones && !p.forgetChosen);
    assert(wakes());
    assert(p.tapA()==Effect::None && p.page==Page::Bluetooth); // Cancel by default.
    p.tapA();assert(p.tapB()==Effect::None && p.forgetChosen);
    assert(p.holdB()==Effect::None && p.page==Page::Bluetooth); // Hold B never forgets.
    p.tapA();assert(!p.forgetChosen);p.tapB();
    assert(p.tapA()==Effect::ForgetPhones && p.page==Page::Bluetooth);
    assert(p.tapB()==Effect::None && p.bluetoothRow==3);
    assert(p.tapA()==Effect::None && p.page==Page::Settings && p.setting==unsigned(Setting::Bluetooth));
    p.tapA();assert(p.holdB()==Effect::None && p.page==Page::Settings && p.setting==unsigned(Setting::Bluetooth));
    static_assert(unsigned(Setting::Bluetooth)==14); // the protocol's id
  }
  // The Battles page: from its menu row; B walks Auto battles, the match
  // length, each rival and Back. A on the first row turns Auto battles on or
  // off, or with Bluetooth off leads to turning that on; A on the second
  // switches the match length; A on a rival opens its record.
  {
    State p;p.page=Page::Menu;p.menu=BATTLES_ROW;uint8_t saved=0;
    assert(p.tapA()==Effect::None && p.page==Page::Battles && p.battleRow==0 && !p.autoRecap() && p.battleRows()==3);
    // No rival yet, Bluetooth off: the notice it shows before turning on. Both answers come back here.
    assert(p.tapA()==Effect::None && p.page==Page::EnableBluetooth);
    assert(p.tapB()==Effect::None && p.page==Page::Battles && p.battleRow==0);
    p.tapA();assert(p.holdB()==Effect::None && p.page==Page::Battles);
    p.tapA();assert(p.tapA()==Effect::ToggleBluetooth && p.page==Page::Battles);
    p.bluetoothOn=true;
    assert(p.tapA()==Effect::ToggleBattles && p.page==Page::Battles);
    assert(decodeWake(encodeWake(p,0),out,saved) && out.page==Page::Menu && out.menu==BATTLES_ROW);
    // The match length, with Bluetooth on or off: a setting of its own. A is a
    // point more, hold A one fewer, and hold A does nothing on the other rows.
    assert(p.holdA()==Effect::None && p.battleRow==0);
    assert(p.tapB()==Effect::None && p.battleRow==State::BATTLE_MATCH_ROW);
    assert(p.tapA()==Effect::LongerMatch && p.page==Page::Battles && p.battleRow==State::BATTLE_MATCH_ROW);
    assert(p.holdA()==Effect::ShorterMatch && p.page==Page::Battles && p.battleRow==State::BATTLE_MATCH_ROW);
    p.bluetoothOn=false;assert(p.tapA()==Effect::LongerMatch && p.holdA()==Effect::ShorterMatch && p.page==Page::Battles);p.bluetoothOn=true;
    assert(p.tapB()==Effect::None && p.battleRow==2 && p.holdA()==Effect::None && p.tapA()==Effect::None && p.page==Page::Menu);  // Back
    // Three rivals: rows 2 to 4 open them, row 5 is Back, and B comes round again.
    p.page=Page::Battles;p.battleRow=State::BATTLE_MATCH_ROW;p.rivals=3;assert(p.battleRows()==6);
    for(unsigned row=2;row<=4;++row) {
      assert(p.tapB()==Effect::None && p.battleRow==row);
      assert(p.tapA()==Effect::None && p.page==Page::Rival && p.rival==row-2 && !p.autoRecap());
      assert(p.tapB()==Effect::None && p.holdA()==Effect::None && p.page==Page::Rival);
      assert(decodeWake(encodeWake(p,0),out,saved) && out.page==Page::Menu && out.menu==BATTLES_ROW);
      if(row&1)assert(p.tapA()==Effect::None);else assert(p.holdB()==Effect::None);
      assert(p.page==Page::Battles && p.battleRow==row);
    }
    p.tapB();assert(p.battleRow==5);p.tapB();assert(p.battleRow==0);
    for(unsigned i=0;i<5;++i)p.tapB();
    assert(p.tapA()==Effect::None && p.page==Page::Menu && p.menu==BATTLES_ROW);
    p.tapA();assert(p.holdB()==Effect::None && p.page==Page::Menu);
    // A rival replaced while its row was selected: the row is still inside the list.
    p.page=Page::Battles;p.battleRow=5;p.rivals=1;assert(p.tapA()==Effect::ToggleBattles && p.battleRow==0);
    p.battleRow=3;p.tapB();assert(p.battleRow==0);
    // Their page values are past the saved layout's four bits: never written.
    static_assert(unsigned(Page::Battles)>15 && unsigned(Page::Rival)>15);
  }
  // 0.20.2 shares this settings numbering.
  assert(decodeWake(WAKE12_MAGIC|uint32_t(Page::Settings)|(10u<<9),out,view) && out.setting==unsigned(Setting::ShakeWake));
  assert(decodeWake(WAKE12_MAGIC|uint32_t(Page::Settings)|(12u<<9)|(1u<<13),out,view) && out.setting==SETTING_COUNT && view==1);
  assert(decodeWake(LEGACY_WAKE_MAGIC|uint32_t(Page::Settings)|(5u<<9),out,view) && out.setting==SETTING_COUNT);
  // 0.11 layout: seven settings, Back at row 7, view at bit 12.
  assert(decodeWake(WAKE7_MAGIC|uint32_t(Page::Settings)|(7u<<9)|(1u<<12),out,view) && out.setting==SETTING_COUNT && view==1);
  assert(decodeWake(WAKE7_MAGIC|uint32_t(Page::Settings)|(6u<<9),out,view) && out.setting==6 && view==0);
  // 0.12 Back must stay Back after inserting Mount at row 8.
  assert(decodeWake(WAKE8_MAGIC|uint32_t(Page::Settings)|(8u<<9)|(1u<<13),out,view) && out.setting==SETTING_COUNT && view==1);
  // Rows from Sound on moved down one when Celebrate was inserted after Best effect.
  assert(decodeWake(WAKE8_MAGIC|uint32_t(Page::Settings)|(7u<<9),out,view) && out.setting==unsigned(Setting::Sound) && view==0);
  assert(decodeWake(WAKE8_MAGIC|uint32_t(Page::Settings)|(6u<<9),out,view) && out.setting==unsigned(Setting::BestEffect));
  assert(decodeWake(WAKE_MAGIC|uint32_t(Page::Settings)|(9u<<9),out,view) && out.setting==unsigned(Setting::Mount));
  assert(decodeWake(WAKE_MAGIC|uint32_t(Page::Settings)|(7u<<9),out,view) && out.setting==unsigned(Setting::Celebrate));
  assert(decodeWake(WAKE9_MAGIC|uint32_t(Page::Settings)|(9u<<9)|(1u<<13),out,view) && out.setting==SETTING_COUNT && view==1);
  assert(decodeWake(WAKE9_MAGIC|uint32_t(Page::Settings)|(8u<<9),out,view) && out.setting==unsigned(Setting::Mount));
  // Before Bluetooth: Wipe all at row 11 and Back at row 12; rows before them keep their numbers.
  assert(decodeWake(WAKE13_MAGIC|uint32_t(Page::Settings)|(10u<<9),out,view) && out.setting==unsigned(Setting::ShakeWake));
  assert(decodeWake(WAKE13_MAGIC|uint32_t(Page::Settings)|(11u<<9),out,view) && out.setting==unsigned(Setting::WipeAll));
  assert(decodeWake(WAKE13_MAGIC|uint32_t(Page::Settings)|(12u<<9),out,view) && out.setting==SETTING_COUNT);
  assert(decodeWake(WAKE12_MAGIC|uint32_t(Page::Settings)|(11u<<9),out,view) && out.setting==unsigned(Setting::WipeAll));
  // 0.13.9-0.14: Wipe all at row 9 and Back at row 10.
  assert(decodeWake(WAKE10_MAGIC|uint32_t(Page::Settings)|(7u<<9),out,view) && out.setting==unsigned(Setting::Sound));
  assert(decodeWake(WAKE10_MAGIC|uint32_t(Page::Settings)|(8u<<9),out,view) && out.setting==unsigned(Setting::Mount));
  assert(decodeWake(WAKE10_MAGIC|uint32_t(Page::Settings)|(9u<<9),out,view) && out.setting==unsigned(Setting::WipeAll));
  assert(decodeWake(WAKE10_MAGIC|uint32_t(Page::Settings)|(10u<<9)|(1u<<13),out,view) && out.setting==SETTING_COUNT && view==1);
  assert(decodeWake(WAKE10_MAGIC|uint32_t(Page::Settings)|(5u<<9),out,view) && out.setting==unsigned(Setting::Theme));
  for(uint32_t corrupt:{0u,WAKE_MAGIC|15u,WAKE_MAGIC|uint32_t(Page::Edit),WAKE13_MAGIC|(7u<<4),LEGACY_WAKE_MAGIC|(7u<<9),
                        WAKE14_MAGIC|0x4000u,WAKE14_MAGIC|(13u<<9),WAKE11_MAGIC|(12u<<9),WAKE10_MAGIC|(11u<<9),WAKE8_MAGIC|(9u<<9),WAKE9_MAGIC|(10u<<9),
                        WAKE_MAGIC|uint32_t(Page::Wipe),WAKE9_MAGIC|uint32_t(Page::Wipe),WAKE7_MAGIC|0x2000u,
                        WAKE_MAGIC|uint32_t(Page::WearCheck),WAKE12_MAGIC|uint32_t(Page::WearCheck),WAKE12_MAGIC|(7u<<4),
                        WAKE_MAGIC|uint32_t(Page::About),WAKE14_MAGIC|uint32_t(Page::Analysis)})
    assert(!decodeWake(corrupt,out,view));
  std::cout<<"PASS: consistent actions, visible menu/back, deliberate sessions, staged settings, tournament lock, hold release, wake round trips and corruption\n";
}

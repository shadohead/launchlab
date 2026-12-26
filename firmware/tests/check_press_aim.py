#!/usr/bin/env python3
"""A press answers only the screen it went down on, until it is up (press_aim.h).

Runs the sketch's own pieces of loop() in their order, with M5Unified's real
button class, the real Bluetooth link (fakes/ble_stack_fake.h), the real
battle session and the real pages: a pairing request or a battle card that
turns up under a finger takes nothing from it, a press whose screen has gone
does nothing to the page under it, a phone is never paired without the
player's say nor its number drawn over Wipe all, and a battle's result starts
its time on screen when it is on the screen.
"""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'LaunchLabMini/LaunchLabMini.ino').read_text()


def block(signature):
    start = source.index(signature)
    while source.index(';', start) < source.index('{', start):  # a forward declaration
        start = source.index(signature, start + 1)
    cursor = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[cursor] == '{') - (source[cursor] == '}')
        cursor += 1
    return source[start:cursor] + '\n'


def between(text, first, last):
    start = text.index(first)
    return text[start:text.index(last, start)]


loop = block('void loop()')
draw = block('LOOP_HELPER static bool draw(')
# loop()'s Bluetooth part, its buttons and its redraw; draw()'s overlay and
# what it notes once the frame is on the panel.
RADIO = between(loop, '  // B down: the player is leaving', '  restartForBluetooth(')
# Whose each press is, as it goes down.
READ = between(loop, '  if(buttonsFresh)readPresses(millis());', '  Snapshot s=acquisition.snapshot();')
BUTTONS = between(loop, '  if(BleCommands::answerPairing(buttonsFresh)){}', '  if(wipeBlocked)return;')
# Nothing may come between the last word on a phone's number and the frame.
REDRAW = between(loop, '  BleCommands::gatePairing(s);', '  periodicStatus(now,s);')
CARD = between(draw, '  const Battle::Rival *battleRival=', '  if(!tournamentMode && diagnostics)')
PAIRING = between(draw, '  uint32_t pairingNumber=0;', '  // An internal canvas')
ON_PANEL = between(draw, '  // On the panel now:', '  if(!tournamentMode && !diagnostics && !historyPage && launchFeedback.shown()')
assert draw.index('frameRows.present(') < draw.index('  // On the panel now:'), 'noted before the frame was pushed'

code = r'''
#include "ble_stack_fake.h"
#include "ble_link.h"
#include "battle_radio_fake.h"
#include "controls.h"
#include "launch_feedback.h"
#include "dark_display.h"
#include "settings_save.h"
#include "analog_tachometer.h"
#include "press_aim.h"
#include "wipe_confirmation.h"
#include "Button_Class.hpp"
#define M5UNIFIED_IMPLEMENTATION
#include "Button_Class.inl"
#include <cassert>
#include <iostream>
#define LOOP_HELPER
using Controls::Page;using View=Battle::Session::View;using Battle::Button;
static int64_t esp_timer_get_time(){return int64_t(clockMs)*1000;}
static uint32_t esp_random(){return 0x5a5a;}
struct Snapshot {AnalogTachometer::Phase phase=AnalogTachometer::Phase::Ready;uint64_t burstStartHostUs=0;float resultRpm=0;};
static struct {m5::Button_Class BtnA,BtnB;}M5;
static Controls::State controls;static Controls::Gesture gestureA,gestureB;
static LaunchFeedback launchFeedback;static DarkDisplay darkDisplay;static SettingsSave settingsSave;
static Battle::Book rivals;static Battle::Session battle;static uint32_t loggedRivals=0;
static bool tournamentMode=false,historyPage=false,diagnostics=false,dirty=false,stress=false,wipeBlocked=false,motionPending=false,
  calibrationCapturePending=false,bluetoothAtBoot=true,battlesOn=true;
static uint8_t battleMatchTo=Battle::MATCH_SHORT;
static struct {bool on=false;bool running()const{return on;}}analysis;
static void matchWonSound(){}
static void noteWearTap(const char *){}
static uint32_t lastDraw=0;
// Wipe all, up to the erase itself.
static WipeConfirmation wipeConfirmation;static bool wipeFailed=false,wipeComplete=false,erased=false;
static struct {void cancel(){}}restoreRx;
static void commitWipe(const Snapshot &){erased=true;}
static void restartAfterWipe(){}
static void beginWipe();static void cancelWipe();static void pollWipe(uint32_t,bool,const Snapshot &);
// What the presses did to the pages, besides moving between them.
static unsigned effects=0;
static void syncNavigation(){tournamentMode=controls.page==Page::Tournament;historyPage=controls.page!=Page::Main && !tournamentMode;dirty=true;}
static void navigate(Controls::Effect e,Page){effects+=e!=Controls::Effect::None;if(controls.page==Page::Main && e==Controls::Effect::Recap)launchFeedback.toggle(millis(),true);
  if(e==Controls::Effect::BeginWipe)beginWipe();
  if(e==Controls::Effect::ConfirmWipe && wipeConfirmation.confirm(millis()))dirty=true;
  if(e==Controls::Effect::CancelWipe)cancelWipe();
  syncNavigation();}
// The Beyblade X page's button, and what an app is told of it.
namespace BattlePassFeed {
static bool button=false;static uint32_t shownKey=0,passLastSync=0;static std::vector<bool> told;
static void tick(uint32_t){}static int shots(){return 0;}static uint32_t waiting(){return 0;}
static void sendStatus(bool,int){told.push_back(button);}
''' + block('LOOP_HELPER static void tickButton(') + r'''}
static struct {bool shown=false;bool open()const{return shown;}void holdB(){}}spinBrowser;
static struct {uint32_t number=0;}latestMotion;
static PressAim pressAim;
#include "splash_fake.h"
static uint32_t screenOnTop();static uint32_t screenOnTop(bool pairing,uint32_t number);
static struct {bool warned()const{return false;}}emptyBattery;
static struct {void invalidate(){}}analysisCache;
''' + block('namespace BattleFeed {\n') + ''.join(block(f'static void {name}()') for name in ('buttonA', 'buttonB', 'holdA', 'holdB', 'beginWipe', 'cancelWipe')) + block('static void pollWipe(') + r'''
namespace BleCommands {
static void tickLiveOrientation(uint32_t,const Snapshot &){}
''' + block('LOOP_HELPER static bool answerPairing(') + block('LOOP_HELPER static void gatePairing(') + '}\n' + block('static bool displayDark(') + block('static void readPresses(') + block('static unsigned pageStep(') + block('static uint32_t screenOnTop(bool') + block('static uint32_t screenOnTop()') + r'''
// The frame: what the panel shows after it, and whether the push went through.
static bool drawFails=false,panelAutomatic=false;static uint32_t panelNumber=0;static View panelCard=View::None;static unsigned frames=0;
namespace ControlsUI {static void comparison(int,uint32_t number,bool automatic){panelNumber=number;panelAutomatic=automatic;}static void batteryEmpty(int,bool){}}
static bool draw(const Snapshot &) {
  if(drawFails)return false;
  const int view=0;const bool restarting=false;panelNumber=0;++frames;
''' + CARD + PAIRING + ON_PANEL + r'''
  panelCard=panelNumber?View::None:battleCard;
  return true;
}
// One pass of loop(). `early` is what the host task does between the button
// read and the link's turn, `late` what it does before the buttons are looked
// at, `after` once they have been.
static Snapshot snap;static bool downA=false,downB=false;
static std::function<void()> early,late,after;
static void pass(uint32_t ms=10) {
  clockMs+=ms;
  M5.BtnA.setRawState(millis(),downA);M5.BtnB.setRawState(millis(),downB);const bool buttonsFresh=true;
''' + READ + r'''
  const Snapshot s=snap;
  if(early){auto f=early;early=nullptr;f();}
''' + RADIO + r'''
  if(late){auto f=late;late=nullptr;f();}
''' + BUTTONS + r'''
  if(after){auto f=after;after=nullptr;f();}
  const uint32_t now=millis();darkDisplay.tick(now);darkDisplay.panelAsleep=displayDark(now);  // tickDisplayPower
  static uint32_t lastEffectFrame=0;static bool effectWasMoving=false;constexpr bool labDraw=true,effectMoving=false;
''' + REDRAW + r'''
  (void)lastEffectFrame;(void)effectWasMoving;
}
static void run(uint32_t ms){for(uint32_t end=clockMs+ms;clockMs<end;)pass();}
static bool &down(char k){return k=='a'?downA:downB;}
static void press(char k){down(k)=true;pass();pass();}
static void release(char k){down(k)=false;pass();pass();}
static void tap(char k,uint32_t ms=60){press(k);run(ms);release(k);}

static BLEServer &server(){return *BleLink::server;}
static void ask() {
  ble_gap_event e;e.type=BLE_GAP_EVENT_PASSKEY_ACTION;e.passkey.params.action=BLE_SM_IOACT_NUMCMP;e.passkey.params.numcmp=123456;gapCallback(&e,&server());
}
using Answers=std::vector<int>;
static Answers &answered=FakeBle::answered;
static void reset(Page page=Page::Main) {
  server().drop();downA=downB=false;early=late=after=nullptr;run(2500);
  controls={};controls.bluetoothOn=true;controls.page=page;launchFeedback={};darkDisplay={};snap={};BleLink::securityLink={};
  battle=Battle::Session();battle.begin(0x11110001);rivals=Battle::Book();BattleRadio::reset();pressAim={};
  wipeConfirmation={};erased=false;BleLink::passSubscribed=false;BattlePassFeed::told.clear();
  spinBrowser.shown=analysis.on=false;latestMotion.number=0;
  drawFails=false;syncNavigation();run(1000);
  FakeBle::bonds=0;answered.clear();effects=0;server().connect();pass();
}
static const uint32_t RIVAL=0x22220002;
static void hear(const Battle::LaunchFrame &f){uint8_t b[Battle::LAUNCH_BYTES];f.encode(b);BattleRadio::push(b,sizeof(b),-43,millis());}
// A pull here and one there, up to the frame that makes it a battle.
static Battle::LaunchFrame almostBattle() {
  Snapshot pull;pull.resultRpm=6420;pull.burstStartHostUs=uint64_t(clockMs-600)*1000;BattleFeed::launched(pull);
  Battle::LaunchFrame f;f.id=RIVAL;f.tag=0x2002;f.rpm=5980;
  for(unsigned i=0;i<60 && !battle.frame(millis(),rivals).peer;++i){f.age=uint16_t(60+i*10);hear(f);run(100);}
  assert(battle.frame(millis(),rivals).peer==RIVAL && !battle.inBattle());
  f.age=uint16_t(f.age+10);f.peer=battle.id();f.peerTag=battle.tag();return f;
}
static Battle::LaunchFrame inBattle(){auto f=almostBattle();hear(f);run(1000);assert(battle.view()==View::Versus && panelCard==View::Versus);return f;}
static unsigned revision(){return rivals.find(RIVAL)->claim.rev;}
static unsigned failures=0;
static void check(bool ok,const char *what){if(!ok){++failures;std::cerr<<"FAIL: "<<what<<'\n';}}

// ---- A phone is paired only by the player.
static void leavingTheBluetoothPage() {
  // Hold B leaves the page, and the request arrives in that same pass.
  reset(Page::Bluetooth);
  downB=true;for(unsigned i=0;i<200 && controls.page==Page::Bluetooth;++i){late=nullptr;pass();if(controls.page!=Page::Bluetooth)ask();}
  check(controls.page==Page::Settings,"hold B leaves the Bluetooth page");
  release('b');run(BlePairing::AUTO_ACCEPT_MS+2000);
  check(answered.empty() && panelNumber==123456 && !panelAutomatic,"a request that came as the player left Bluetooth asks for A");
  tap('a');check(answered==Answers{1},"and A then pairs");
  // Left with no button down (a USB key): the request had come a moment before.
  reset(Page::Bluetooth);ask();run(1500);check(panelNumber==123456 && panelAutomatic,"on the page the first phone is let in by itself");
  controls.page=Page::Settings;syncNavigation();run(BlePairing::AUTO_ACCEPT_MS);
  check(answered.empty() && !panelAutomatic,"not once the page is closed, and the screen says A");
  // On the page and nothing pressed: as before.
  reset(Page::Bluetooth);ask();run(BlePairing::AUTO_ACCEPT_MS+500);check(answered==Answers{1} && !panelNumber,"the first phone on the page still needs no press");
}
static void lateReject() {
  // B goes down before the four seconds are over and comes up after them.
  reset(Page::Bluetooth);ask();run(BlePairing::AUTO_ACCEPT_MS-60);press('b');run(100);release('b');run(500);
  check(answered==Answers{0} && !controls.bluetoothRow,"B pressed in time rejects, however late it comes up");
  // A down as it is let in: that press was the number's, not the page's On/Off.
  reset(Page::Bluetooth);ask();run(BlePairing::AUTO_ACCEPT_MS-60);press('a');run(100);release('a');run(500);
  check(answered==Answers{1} && !effects && controls.page==Page::Bluetooth,"a press on the number does nothing to the page under it");
}
static void unseenRequest(char key) {
  const Answers none;
  // The click is read, and the request arrives before the buttons are looked at.
  reset();FakeBle::bonds=1;press(key);down(key)=false;pass();early=ask;pass();run(200);
  check(answered==none && panelNumber==123456,"a tap read before the request answers nothing");
  reset();FakeBle::bonds=1;press(key);down(key)=false;pass();late=ask;pass();run(200);
  check(answered==none && panelNumber==123456,"nor does one read in the pass it arrives in");
  // Down before the number was on screen, up after.
  reset();FakeBle::bonds=1;press(key);ask();run(200);check(panelNumber==123456,"the number is up under the finger");release(key);run(200);
  check(answered==none,"a press from before the number answers nothing");
  // Tapping on through menus: a press nobody could have read the number for.
  reset();FakeBle::bonds=1;ask();run(150);tap(key);run(100);check(answered==none,"nor does a tap a moment after it came up");
  run(1000);tap(key);check(answered==Answers{key=='a'},"a press of its own does");
  // The frame did not go through: still unseen.
  reset();FakeBle::bonds=1;drawFails=true;ask();run(1500);tap(key);check(answered==none,"unseen is unseen, however long ago it came");
  drawFails=false;dirty=true;run(1500);tap(key);check(answered==Answers{key=='a'},"seen, it takes the press");
}

// ---- A battle card is scored only by presses made on it.
static void cardUnderAFinger() {
  for(char key:{'a','b'})for(bool held:{false,true}) {
    // On the Battles page, on Match length. The rival is found as the button comes up (or its hold is due).
    reset(Page::Battles);controls.battleRow=Controls::State::BATTLE_MATCH_ROW;controls.rivals=1;
    const auto f=almostBattle();check(controls.page==Page::Battles,"still on the Battles page");effects=0;
    press(key);if(held)run(960);else down(key)=false;
    pass();early=[&]{hear(f);};pass();
    if(held){run(100);down(key)=false;}
    run(100);
    check(battle.inBattle() && controls.page==Page::Main && battle.view()==View::Versus && !revision(),"a press meant for the Battles page does not score the card");
    // The next one, on the card, does.
    run(800);tap(key);check(battle.view()==View::Pick && battle.pickOutcome()==(key=='a'?Battle::Outcome::Won:Battle::Outcome::Lost),"a press on the card does");
  }
  // On the main screen: A for the recap, as the card comes up.
  reset();{const auto f=almostBattle();press('a');hear(f);run(100);release('a');run(100);}
  check(battle.view()==View::Versus && !launchFeedback.shown(),"nor one from before the card on the main screen");
  // The rig's key presses have no button behind them, and count as sent.
  reset();inBattle();buttonB();check(battle.view()==View::Pick,"a USB key is the card's");
  // Back to the main screen by the player's own press: the card takes the next press at once.
  reset();inBattle();tap('a');check(battle.view()==View::Pick,"opened");tap('b',30);tap('b',30);tap('a',30);
  check(revision()==1 && battle.pickFinish()==Battle::Finish::Burst,"quick presses on the card's own steps all count");
}
static void resultWhilePicking() {
  // The rival's result replaces the picker: the presses meant for the picker do not change it.
  reset();auto f=inBattle();tap('a');check(battle.view()==View::Pick,"picking");
  f.claim.set(Battle::Outcome::Lost,Battle::Finish::Spin);hear(f);run(50);check(battle.view()==View::Result,"their result shows");
  tap('b');run(100);tap('a');check(battle.view()==View::Result && revision()==1,"B (Next) and A (Send), a moment too late, change nothing");
  run(800);tap('a');check(battle.view()==View::None,"A then puts it away");
}

// ---- A result's time starts when it can be seen.
static void coveredResult() {
  // The number of a phone covers it.
  reset();auto f=inBattle();FakeBle::bonds=1;ask();run(500);check(panelNumber==123456,"the number covers the card");
  f.claim.set(Battle::Outcome::Lost,Battle::Finish::Spin);hear(f);run(Battle::Session::RESULT_MS+4000);
  check(battle.view()==View::Result,"a result under a phone's number waits");
  tap('b');run(300);check(panelCard==View::Result,"and shows once the number has gone");
  run(Battle::Session::RESULT_MS-1000);check(battle.view()==View::Result,"for its whole time");
  run(2000);check(battle.view()==View::None && panelCard==View::None,"and then goes");
  // The phone keeps the screen dark.
  reset();f=inBattle();darkDisplay.set(true);
  f.claim.set(Battle::Outcome::Lost,Battle::Finish::Spin);hear(f);run(Battle::Session::RESULT_MS+4000);
  check(battle.view()==View::Result,"a result on a dark screen waits");
  tap('a');check(battle.view()==View::Result && panelCard==View::Result,"the press that lights it shows it, and nothing else");
  run(800);tap('b');check(battle.view()==View::Versus,"and Change is still there");
}

// ---- What is on top is what the buttons act on.
static void promptOverWipe() {
  // A on Wipe all, and the request arrives once that press has been looked at.
  for(const bool ofUsb:{false,true}) {
    reset(Page::Settings);controls.setting=unsigned(Controls::Setting::WipeAll);FakeBle::bonds=1;dirty=true;run(100);
    if(ofUsb){after=[]{ask();buttonA();};pass();} else {press('a');down('a')=false;pass();after=ask;pass();}
    if(controls.page!=Page::Wipe && !ofUsb){after=nullptr;run(50);}
    check(controls.page==Page::Wipe,"Wipe all is open");
    bool covered=false;const auto watch=[&](uint32_t ms){for(uint32_t end=clockMs+ms;clockMs<end;){pass();covered|=controls.page==Page::Wipe && panelNumber;}};
    const auto tapping=[&]{down('a')=true;watch(80);down('a')=false;watch(80);};
    watch(800);tapping();tapping();down('a')=true;watch(3300);down('a')=false;watch(50);
    check(!covered,"a phone's number never covers the warnings of Wipe all");
    check(!covered || !erased,"nor is everything erased under it");
    check(erased,"two taps and a hold, on warnings that show, still erase");
    check(answered==Answers{0},"the phone is refused, as on any request while Wipe is open");
  }
  // The same as an editor opens: the setting keeps the screen and the buttons.
  reset(Page::Settings);controls.setting=unsigned(Controls::Setting::Theme);FakeBle::bonds=1;press('a');down('a')=false;pass();after=ask;pass();
  check(controls.page==Page::Edit && !panelNumber,"nor an editor that is opening");run(100);check(answered==Answers{0} && !panelNumber,"where the phone is refused too");
}
static void ownerGone() {
  // The phone gives up while B or A is held on its number: the hold is not the page's.
  for(char key:{'a','b'}) {
    reset();FakeBle::bonds=1;ask();run(1500);press(key);run(300);server().drop();run(1000);release(key);run(100);
    check(controls.page==Page::Main && !effects,"a hold on a number that has gone does nothing to the page");
  }
  // A result's time is over with the button down on it.
  for(char key:{'a','b'})for(bool held:{false,true}) {
    reset();auto f=inBattle();f.claim.set(Battle::Outcome::Lost,Battle::Finish::Spin);hear(f);run(Battle::Session::RESULT_MS-150);
    check(panelCard==View::Result,"the result is up");effects=0;
    press(key);run(held?1200:250);check(battle.view()==View::None,"its time is over");release(key);run(100);
    check(controls.page==Page::Main && !effects && !launchFeedback.shown(),"a press on a result that has gone does nothing to the page");
  }
}
// The page under a press can go too (a USB key, the phone): the rest of the press is not the next page's.
static void ordinaryPresses() {
  for(bool held:{false,true}) {
    reset(Page::BeybladeX);press('b');controls.page=Page::Settings;syncNavigation();run(held?1100:100);release('b');
    check(controls.page==Page::Settings,"a press on a page that has gone does nothing to the next");
  }
  // As fast as ever: each tap acts in the pass that reads the button up, however
  // quickly the next one follows, and a hold acts at a second.
  reset();const auto quick=[&](char key,Page want){
    down(key)=true;for(unsigned i=0;i<4;++i)pass(5);
    down(key)=false;for(unsigned i=0;i<8 && !(key=='a'?M5.BtnA:M5.BtnB).wasClicked();++i)pass(5);
    check(controls.page==want && !(key=='a'?gestureA:gestureB).consumed,"a tap acts at once");};
  quick('b',Page::Menu);controls.menu=Controls::SETTINGS_ROW;quick('a',Page::Settings);
  controls.setting=unsigned(Controls::Setting::Bluetooth);quick('a',Page::Bluetooth);controls.bluetoothRow=1;quick('a',Page::BeybladeX);quick('b',Page::Bluetooth);
  const uint32_t since=clockMs;down('b')=true;while(controls.page==Page::Bluetooth && clockMs-since<2000)pass(5);
  check(controls.page==Page::Settings && clockMs-since>=1000 && clockMs-since<=1030,"a hold acts at one second");release('b');
  check(controls.page==Page::Settings,"and its release does nothing more");
}
static void unseenPicker() {
  // A pull freezes the screen on the card: what the first press opened has not been seen.
  reset();inBattle();snap.phase=AnalogTachometer::Phase::Launch;tap('a');check(battle.view()==View::Pick,"the card's own press counts");
  tap('a');check(!revision(),"a second one does not enter a result nobody has seen");
  snap.phase=AnalogTachometer::Phase::Ready;run(100);check(panelCard==View::Pick,"the picker shows");
  tap('b');tap('a');check(revision()==1 && rivals.find(RIVAL)->claim.finish==Battle::Finish(1),"and takes presses at once");
  // Nor a finish turned to, unseen.
  reset();inBattle();tap('a');snap.phase=AnalogTachometer::Phase::Launch;tap('b');tap('a');check(!revision(),"nor a finish nobody has seen");
}
static void passButton() {
  reset(Page::BeybladeX);BleLink::passSubscribed=true;FakeBle::bonds=1;ask();run(1500);
  check(panelNumber==123456,"a number over the Beyblade X page");
  tap('a');check(answered==Answers{1} && BattlePassFeed::told.empty(),"A on the number is not the pass's button");
  run(100);tap('a');check(BattlePassFeed::told==std::vector<bool>{true,false},"A on the page is");
}

static void coveredPassButton() {
  // Held on the page for as long as the player likes; a phone's number that comes up under it lets it go.
  reset(Page::BeybladeX);BleLink::passSubscribed=true;press('a');run(1500);
  check(BattlePassFeed::told==std::vector<bool>{true},"A held on the page is held for the app");
  FakeBle::bonds=1;ask();run(300);check(panelNumber==123456,"the number covers the page");
  check(BattlePassFeed::told==(std::vector<bool>{true,false}),"and the app hears A let go");
  server().drop();run(300);check(BattlePassFeed::told.size()==2,"not down again as the number goes");release('a');
}
// A result's time is over with a button down on it: the press is not the next screen's.
static void screensThatGiveWay() {
  for(const bool held:{false,true}) {
    // A Training result, back to the next launch's page: A there opens Targets.
    reset();controls.openDrill(0);syncNavigation();Training::Launch launch;launch.rpm=6000;launch.motion=true;
    controls.trainingLaunch(launch,millis());dirty=true;run(300);press('a');run(held?800:100);
    assert(controls.run.phase()==Training::Run::Phase::Result && controls.run.tick(millis()+Training::Run::RESULT_MS));dirty=true;
    run(300);release('a');run(100);
    check(controls.page==Page::Training,"a press on a Training result that has gone opens nothing");
    tap('a');check(controls.page==Page::Targets,"the next one is that page's");
    // A pull ends under it: the press for the page does not put its result away.
    reset();controls.openDrill(0);syncNavigation();dirty=true;run(300);press('a');controls.trainingLaunch(launch,millis());dirty=true;run(100);release('a');run(100);
    check(controls.page==Page::Training && controls.run.phase()==Training::Run::Phase::Result,"nor does one from before the result put it away");
    tap('a');check(controls.run.phase()==Training::Run::Phase::Ready,"a press on the result does");
    // The recap, back to the main screen: a tap would open it again, a hold Tournament.
    reset();launchFeedback.show(millis());dirty=true;run(300);press('a');run(held?800:100);launchFeedback.clear();dirty=true;run(300);release('a');run(100);
    check(controls.page==Page::Main && !launchFeedback.shown() && !effects,"nor does a press on a recap that has gone");
  }
  reset();launchFeedback.show(millis());dirty=true;run(300);tap('a');check(!launchFeedback.shown(),"a press on the recap puts it away");
  tap('a');check(launchFeedback.shown(),"and one on the main screen opens it");
  // The next pull's result takes the place of the last one's under the finger.
  reset();latestMotion.number=41;launchFeedback.show(millis());dirty=true;run(300);press('a');
  latestMotion.number=42;launchFeedback.show(millis());dirty=true;run(300);release('a');run(100);
  check(launchFeedback.shown(),"a press on one pull's recap does not put the next one's away");
  // The recap starts over once its tilt is in: the same one.
  press('a');launchFeedback.show(millis());dirty=true;run(100);release('a');run(100);check(!launchFeedback.shown(),"but its own replay arriving takes nothing from it");
  reset();controls.openDrill(0);syncNavigation();Training::Launch launch;launch.rpm=6000;launch.motion=true;
  controls.trainingLaunch(launch,millis());dirty=true;run(300);press('a');
  controls.trainingLaunch(launch,millis());dirty=true;run(300);assert(controls.run.count()==2);release('a');run(100);
  check(controls.run.phase()==Training::Run::Phase::Result,"nor on Training's");
  tap('a');check(controls.run.phase()==Training::Run::Phase::Ready,"where the next press does");
}
// The ninth retraction ends under A: "Undo" has become "Again", which clears all nine.
static void wearCheckEnds() {
  using namespace WearCheck;
  reset(Page::WearCheck);auto &wear=controls.wear;uint32_t n=0;
  const auto pull=[&](const Tilt &tilt){const auto outcome=wear.observePull(++n,true,3200,tilt);assert(outcome==(n<9?Outcome::Accepted:Outcome::Completed));};
  const Tilt level{true,.8f,.05f,-.02f},up{true,87.9f,0,-1},down{true,88.2f,0,1};
  for(const Tilt &tilt:{level,down,up})for(unsigned i=0;i<3;++i)if(n<8)pull(tilt);
  assert(wear.totalAccepted()==8 && !wear.complete());dirty=true;run(300);press('a');
  pull(up);assert(wear.complete());dirty=true;run(300);release('a');run(100);
  check(wear.complete(),"an Undo that comes after the ninth retraction does not clear the check");
  tap('a');check(!wear.complete() && !wear.totalAccepted(),"Again does");
}
// A pull starts Analysis's recording under a finger: B stops it, and nothing said so when it went down.
static void recordingStarts() {
  for(const bool list:{true,false}) {
    reset(Page::Analysis);spinBrowser.shown=list;dirty=true;run(300);press('b');
    spinBrowser.shown=false;analysis.on=true;dirty=true;run(300);release('b');run(100);
    check(!effects,"B on what was there before a recording does not stop it");
    tap('b');check(effects==1,"the next one does");
    // It ends by itself: B is the results' then.
    effects=0;press('b');analysis.on=false;dirty=true;run(300);release('b');run(100);check(!effects,"nor is a Stop that comes too late a press on the results");
  }
}

// ---- The splash screen at boot: a press puts it away and does nothing else.
static void overTheSplash() {
  for(char key:{'a','b'})for(unsigned ms:{40u,1200u,2500u}) {  // a tap, a hold, and one that outlasts it
    reset();splashShow.start(clockMs);press(key);
    check(!splashShow.shown(),"a press puts the splash away at once");
    run(ms);release(key);run(300);
    check(controls.page==Page::Main && !effects && !tournamentMode,"and nothing on the page behind it");
    tap(key);run(300);check(key=='a'?launchFeedback.shown() || effects || controls.page!=Page::Main:controls.page==Page::Menu,"the next press is the page's");
  }
  // Down since before it came up (a boot with a finger on the button), and none at all.
  reset();press('b');splashShow.start(clockMs);run(200);check(splashShow.shown(),"a button already down leaves it up");release('b');
  reset();splashShow.start(clockMs);run(SplashShow::SHOW_MS-50);check(splashShow.shown(),"it stays its time");run(100);check(!splashShow.shown(),"and goes by itself");
}

int main() {
  M5.BtnA.setHoldThresh(1000);M5.BtnB.setHoldThresh(1000);
  FakeHeap::psram=true;clockMs=1000;BleLink::initTask(nullptr);assert(BleLink::started);
  leavingTheBluetoothPage();lateReject();unseenRequest('a');unseenRequest('b');
  cardUnderAFinger();resultWhilePicking();coveredResult();
  promptOverWipe();ownerGone();ordinaryPresses();unseenPicker();passButton();coveredPassButton();screensThatGiveWay();wearCheckEnds();recordingStarts();overTheSplash();
  if(failures){std::cerr<<failures<<" failed\n";return 1;}
  std::cout<<"PASS: a press answers the screen it went down on, once that could be read, and no other; no number covers Wipe all; a result's time starts on screen; a press on the splash only puts it away\n";
}
'''

HEADERS = ['Arduino.h', 'BLEDevice.h', 'BLEServer.h', 'esp_mac.h', 'esp_random.h', 'host/ble_hs.h', 'host/ble_store.h', 'host/util/util.h',
           'services/gap/ble_svc_gap.h']
with tempfile.TemporaryDirectory(prefix='launchlab-press-aim-') as directory:
    directory = Path(directory)
    for name in HEADERS:
        header = directory / 'sdk' / name
        header.parent.mkdir(parents=True, exist_ok=True)
        header.write_text('#pragma once\n#include "ble_stack_fake.h"\n')
    cpp, exe = directory / 'test.cpp', directory / 'test'
    cpp.write_text(code)
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++17', '-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                    f'-I{directory / "sdk"}', f'-I{root / "tests/fakes"}', f'-I{root / "tests/fakes/m5_button"}', f'-I{root / "LaunchLabMini"}',
                    f'-I{root / "LaunchLabRpm"}', str(cpp), '-o', str(exe)], check=True)
    # The library's objects live as long as the device: not leaks.
    subprocess.run([str(exe)], check=True, env={**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0'})

#!/usr/bin/env python3
"""Execute exact production USB polling/standby functions under bounded fakes."""
import argparse
import os
import pathlib
import subprocess
import tempfile
from history_log_glue import closed, result_page

parser=argparse.ArgumentParser()
location=pathlib.Path(__file__).resolve()
default_firmware=location.parents[1] if (location.parents[1]/'LaunchLabMini/usb_awake.h').exists() else location.parents[2]/'qa-integration/firmware'
parser.add_argument('firmware',nargs='?',type=pathlib.Path,
                    default=default_firmware)
parser.add_argument('--late-save-probe',action='store_true',help='compatibility option; late-save attachment is always tested')
args=parser.parse_args()
source=(args.firmware/'LaunchLabMini/LaunchLabMini.ino').read_text()
def function(name,result='void'):
    start=source.index('static '+result+' '+name+'(')
    cursor=source.index('{',start)+1
    depth=1
    while depth:
        depth+=(source[cursor]=='{')-(source[cursor]=='}')
        cursor+=1
    return source[start:cursor]

def shutdown_flush():
    # Shared save-before-power-down helper with its result type.
    start = source.index("static ShutdownFlush flushForShutdown(")
    cursor = source.index("{", start) + 1
    depth = 1
    while depth:
        depth += (source[cursor] == "{") - (source[cursor] == "}")
        cursor += 1
    enum = source.index("enum class ShutdownFlush")
    return source[enum:source.index("};", source.index("enum class ShutdownWhy")) + 2] + "\n" + source[start:cursor]

prefix=r'''
#include "usb_awake.h"
#include "power_status.h"
#include "power_savers.h"
#include "frame_rows.h"
static FrameRows frameRows;
#include "history_checkpoint.h"
#include "practice_store.h"
#include "appearance_store.h"
#include "power_diagnostics.h"
#include "wake_ui_state.h"
#include "controls.h"
#include "launch_feedback.h"
#include "level_indicator.h"
#include "analysis_mode.h"
static AnalysisMode::Session analysis;
#include <cassert>
#include <deque>
#include <cstring>
#include <iostream>
#include <map>
static Appearance::Config appearance;static Appearance::Bests personalBests;
static AppearanceStore<Appearance::Bests> bestStore;static AppearanceStore<Appearance::Config> appearanceStore;static Appearance::Celebration bestEffect;
static Controls::State controls;static bool wipeBlocked=false;
// The mic is off unless a test says otherwise: leaving its page stops it.
#include "mic_session.h"
static struct {bool running=false,stuck=false;uint32_t stopAt=0;bool off()const{return !running;}
  bool holdsSleep(uint32_t now)const{return MicSession::holdsSleep(!running?MicSession::State::Off:stopAt?MicSession::State::Stopping:MicSession::State::On,now-stopAt);}
  void dump(){}void askBench(){}void armTape(){}void sendTape(){}void launch(uint32_t,bool,float,uint64_t,uint64_t){}}micListener;
template<class E> static void followAnalysisLaunch(const E &e){micListener.launch(e.launches,e.valid,e.resultRpm,e.burstStartHostUs,e.burstEndHostUs);}  // Analysis closed
static uint32_t millis();
#include "dark_display.h"
static DarkDisplay darkDisplay;
static bool analysisHoldsShutdown(uint32_t,uint32_t){return false;}
static unsigned micPageLeaves=0;static void leaveMicPage(){++micPageLeaves;if(!micListener.stuck)micListener.running=false;else if(!micListener.stopAt)micListener.stopAt=millis();}
static uint64_t clockUs=1000000;
static uint32_t millis(){return uint32_t(clockUs/1000);}
static int64_t wallUs(){return clockUs;}
static bool hardwareSof=false,powerReadOk=true,mutexAvailable=true,attachOnPowerSave=false;
static uint8_t powerSource=4;
static unsigned hostReads=0,powerReads=0,locks=0,unlocks=0,flashWrites=0,powerSaves=0;
struct HWCDC {static bool isPlugged(){++hostReads;return hardwareSof;}};
struct SerialFake {std::string lines;void println(const char *s){lines+=s;lines+='\n';}void flush(){}template<class... A>void printf(const char*,A...){}} Serial;
// USB output is drained (never Serial.flush(), which discards it): usb_tx.h.
namespace UsbTx {inline unsigned drains=0;inline bool drain(uint32_t){++drains;return true;}}

#include "ble_link_fake.h"
static UsbHostAwake usbAwake;static bool usbAutoOffInhibited=false;
static InactivityTimer inactivity;static OpticalSleepGuard opticalGuard;static ShutdownSaveGuard shutdownSaves;static PracticeHistory practice;static PracticeStore practiceStore;
static bool motionPending=false,saveError=false,dirty=false,extPower=false,tournamentMode=false,historyPage=false,demo=false,diagnostics=false;
static LaunchFeedback launchFeedback; // the last pull's recap (routeEvent)
static uint32_t lastShutdownTry=0,lastSaveTry=0,saveErrors=0,historyPendingSince=0;
static PowerDiagnostics::Image powerLog;static bool powerLogDirty=false;
enum class TournamentView:uint8_t {RecordingOnly,Rpm};static TournamentView tournamentView=TournamentView::RecordingOnly;
namespace PracticeUI {enum class View:uint8_t {Recent};}static PracticeUI::View historyView=PracticeUI::View::Recent;
enum class Action {ShutdownBegin,ShutdownForce,CheckpointEnd,Pin};
struct Snapshot {AnalogTachometer::Phase phase=AnalogTachometer::Phase::Ready;uint32_t launches=0;bool valid=true;float resultRpm=6000;uint8_t pin=1;
  uint32_t revision=1,revolutions=40;bool signalFault=false;float amplitude=900,startNoise=8,contrast=1000,noise=8;
  uint64_t detectorUs=5000000,burstStartHostUs=4000000,burstEndHostUs=4800000;
  float minRpm=4000,belowMinRpm=0;uint32_t belowMin=0;bool wearCheck=false;
  const char *endName()const{return "slowdown";}const char *stateName()const{return "REARM";}};
// The loop's record of the last event, for the shared handler (routeEvent).
static uint32_t lastRevision=0,lastBelowMin=0;static AnalogTachometer::Phase lastPhase=AnalogTachometer::Phase::Ready;static bool lastFault=false;
static StickS3Level level;
struct Acquisition {
  Snapshot state;bool suspended=false;unsigned begins=0,resumes=0;std::deque<Snapshot> events;
  Snapshot snapshot(){return state;}
  bool takeEvent(Snapshot &e){if(events.empty())return false;e=events.front();events.pop_front();return true;}
  bool request(Action action,uint32_t expected=0){
    if(action==Action::CheckpointEnd || action==Action::Pin){suspended=false;++resumes;return true;}
    if((action!=Action::ShutdownForce && state.phase==AnalogTachometer::Phase::Launch) || expected!=state.launches)return false;
    suspended=true;++begins;return true;
  }
} acquisition;
struct Imu {bool lock(){++locks;return mutexAvailable;}void unlock(){++unlocks;}} imuAcquisition;
struct PM1 {bool readRegister(uint8_t reg,uint8_t *out,size_t count){
  assert(reg==0x04 && count==1);++powerReads;if(powerReadOk)*out=powerSource;return powerReadOk;
}};
struct M5Fake {
  struct DisplayFake {unsigned writes=0;void setBrightness(unsigned){++writes;}void sleep(){++writes;}void wakeup(){++writes;}} Display;
  struct PowerFake {PM1 M5pm1;unsigned writes=0;void setExtOutput(bool){++writes;}} Power;
} M5;
// Wake retry itself is fault-tested in test_pm1_idle/check_pm1_idle. Keep this
// harness focused on host policy and exact standby ordering.
struct IdleFake {
  bool read(uint8_t reg,uint8_t *data,size_t size){return M5.Power.M5pm1.readRegister(reg,data,size);}
  template<class F>bool run(F fn){return fn();}
};
static IdleFake &pm1Idle(){static IdleFake idle;return idle;}
struct Settings {std::map<std::string,uint32_t> values;unsigned writes=0;bool full=false;
  size_t putUInt(const char *key,uint32_t value){++writes;if(full)return 0;values[key]=value;return 4;}
  size_t putUChar(const char *key,uint8_t value){++writes;if(full)return 0;values[key]=value;return 1;}
  bool remove(const char *key){return values.erase(key)>0;}
} prefs;
static uint8_t backlightValue(){return 100;}
static void powerRecord(uint8_t event){PowerDiagnostics::append(powerLog,event,3900,PowerDiagnostics::ChargeKnown,40,240);powerLogDirty=true;}
static bool savePowerLog(){++powerSaves;powerLog.checksum=PowerDiagnostics::hash(powerLog);powerLogDirty=false;
  if(attachOnPowerSave){hardwareSof=true;clockUs+=100000;}return true;}
struct Receipt {uint32_t magic=0;int64_t atUs=0;} sleepReceipt;
static struct {unsigned shutdowns=0;void shutdown(){++shutdowns;}} soundPlayer;
static UsbStandby usbStandby{};static uint64_t standbyRecheckUs(){return 900000000;}
static struct {bool configure(){return true;}} keyFake;static auto &powerKey(){return keyFake;}
struct ShakeWake {unsigned arms=0,sleeps=0,restores=0,clears=0;bool armOk=true,keyOnly=false;
  bool arm(){++arms;return armOk;}bool restore(){++restores;return true;}bool clear(){++clears;return true;}
  bool sleep(uint64_t recheckUs){
    // Silenced first, and the standby's receipt says which wake it has.
    assert(recheckUs==900000000 && !practiceStore.pending(practice) && soundPlayer.shutdowns && usbStandby.magic==UsbStandby::MAGIC);
    keyOnly=usbStandby.keyOnly;++sleeps;return false;}
} shakeWake;
static bool shakeToWake=true;static uint8_t unusedWakes=0;
static unsigned restoreFailureNotes=0;static void noteMotionRestoreFailure(){++restoreFailureNotes;}
static unsigned motionPreps=0,celebrations=0;
static void prepareMotion(const Snapshot&,bool celebrate=true){++motionPreps;celebrations+=celebrate;motionPending=true;}
static void logLaunchMetrics(const Snapshot&){}static void noteStartMark(const Snapshot&){}static void saveStartMarks(){}
// Settings persistence has its own production harness (check_save_paths.py).
static void writeSettings(){}
static bool calibrationNeedsSave(){return false;}
static void cancelSettingEdit(){}
static bool saveWakeNavigation(){return true;}
'''
tests=r'''
static void at(uint32_t now){clockUs=uint64_t(now)*1000;}
static void reset(){
  controls={};wipeBlocked=false;unusedWakes=0;
  clockUs=1000000;hardwareSof=false;powerReadOk=mutexAvailable=true;powerSource=4;attachOnPowerSave=false;
  hostReads=powerReads=locks=unlocks=flashWrites=powerSaves=0;
  BleLink::linkUp=false;usbAwake=UsbHostAwake{};usbAutoOffInhibited=false;inactivity=InactivityTimer{};inactivity.setMinutes(1);inactivity.touch(millis());
  practice=PracticeHistory{};practiceStore=PracticeStore{};acquisition=Acquisition{};M5=M5Fake{};prefs=Settings{};shakeWake=ShakeWake{};
  motionPending=saveError=dirty=extPower=tournamentMode=historyPage=demo=diagnostics=false;launchFeedback={};soundPlayer.shutdowns=0;
  lastRevision=lastBelowMin=0;lastPhase=AnalogTachometer::Phase::Ready;lastFault=false;level={};motionPreps=celebrations=0;
  lastShutdownTry=lastSaveTry=saveErrors=historyPendingSince=0;PowerDiagnostics::fresh(powerLog);powerLogDirty=false;sleepReceipt={};
  prefs.values["sleep_min"]=1;prefs.values["ext5v"]=0;prefs.values["bright_pct"]=40;
  Preferences::data.clear();Preferences::zeroLengthKeys.clear();Preferences::failWrite=Preferences::shortRead=false;Preferences::beforeWrite=nullptr;
  assert(practiceStore.begin(practice));
}
static void poll(uint32_t now){at(now);pollUsbAwake(now,acquisition.snapshot());}
static void off(){autoPowerOff(millis(),acquisition.snapshot());}
static void confirmedHost(){hardwareSof=true;powerSource=5;poll(1000);poll(1250);assert(usbAwake.remembered());}
static void assertNoStandby(){assert(!acquisition.begins && !shakeWake.arms && !shakeWake.sleeps && !prefs.writes && !M5.Display.writes && !M5.Power.writes && !powerSaves);}
int main(){
  reset();controls.page=Controls::Page::Analysis;analysis.begin(1,true,6000,1000000);
  at(601000);off();assert(!shakeWake.sleeps);
  analysis.stop(601000000);controls.page=Controls::Page::Main;analysis.clear();

  // The connection monitor can remain optimistically positive for multiple
  // polls. SOF alone must not promote a shake wake when checked VIN is absent.
  reset();inactivity.begin(1000,true);hardwareSof=true;powerSource=4;
  poll(1000);poll(1250);assert(usbAwake.remembered() && inactivity.unusedShake());
  hardwareSof=false;poll(1500);
  assert(inactivity.unusedShake() && inactivity.remaining(1500)==14500);
  at(31000);off();assert(shakeWake.sleeps==1 && !shakeWake.keyOnly && !usbStandby.magic);
  // A carried unit is shaken awake again as soon as it sleeps. Each shake
  // wake nobody used is counted and kept; the third sleep in a row is for the
  // side key alone (through 0.20.9 every one armed the shake wake again).
  reset();
  for(unsigned i=1;i<=UnusedWakes::LIMIT;++i) {
    shakeWake=ShakeWake{};lastShutdownTry=0;inactivity.begin(1000,true);at(31000);off();
    assert(shakeWake.sleeps==1 && unusedWakes==i && prefs.values["idle_wakes"]==i);
    if(i==UnusedWakes::LIMIT && !shakeWake.keyOnly)std::cout<<"a carried unit armed its shake wake after every unused wake\n";
    assert(shakeWake.keyOnly==(i==UnusedWakes::LIMIT) && shakeWake.arms==(i<UnusedWakes::LIMIT?1u:0u));
  }
  // The side key's wake is use: the next sleep arms the shake wake and the count starts again.
  shakeWake=ShakeWake{};lastShutdownTry=0;inactivity.begin(1000,false);at(60999);off();assert(!shakeWake.sleeps);
  at(61000);off();assert(shakeWake.sleeps==1 && shakeWake.arms==1 && !shakeWake.keyOnly && !unusedWakes && !prefs.values["idle_wakes"]);
  // A shake wake that was used (a button, a pull, a command) does not count.
  shakeWake=ShakeWake{};lastShutdownTry=0;inactivity.begin(1000,true);inactivity.touch(2000);at(62000);off();
  assert(shakeWake.sleeps==1 && !shakeWake.keyOnly && !unusedWakes);
  // A session that leaves the count at 0 writes nothing for it.
  {const unsigned before=prefs.writes;shakeWake=ShakeWake{};lastShutdownTry=0;inactivity.begin(1000,false);at(61000);off();
   assert(shakeWake.sleeps==1 && prefs.writes==before+1);}  // the wake marker only
  // Shake to wake Off: counted, never armed either way.
  reset();shakeToWake=false;inactivity.begin(1000,true);at(31000);off();
  assert(shakeWake.sleeps==1 && shakeWake.keyOnly && !shakeWake.arms && unusedWakes==1);shakeToWake=true;
  // A refused advance reappears unchanged at every boot. Only a key-only sleep breaks that cycle.
  for(unsigned stored:{0u,1u})for(unsigned boot=0;boot<4;++boot) {
    reset();unusedWakes=prefs.values["idle_wakes"]=stored;prefs.full=true;inactivity.begin(1000,true);at(31000);off();
    assert(shakeWake.sleeps==1 && shakeWake.keyOnly && !shakeWake.arms);
    assert(unusedWakes==stored && prefs.values["idle_wakes"]==stored);
    assert(Serial.lines.find("POWER_OFF_NOTICE unused_wakes_save_failed\n")!=std::string::npos);
  }
  reset();unusedWakes=2;prefs.full=true;inactivity.begin(1000,false);at(61000);off();
  assert(shakeWake.sleeps==1 && shakeWake.keyOnly && !shakeWake.arms && unusedWakes==2);
  unusedWakes=0;
  std::cout<<"PASS: three unused shake wakes in a row sleep for the side key alone; use starts the count again; a refused count never holds the sleep\n";
  // A timeout on the Mic RPM page leaves it and sleeps once the mic has stopped.
  reset();inactivity.begin(1000,true);micListener.running=true;
  at(31000);off();assert(micPageLeaves==1 && !shakeWake.sleeps && !acquisition.begins);
  off();assert(shakeWake.sleeps==1);
  // A mic whose stop never ends holds the sleep MicSession::STOP_LIMIT_MS at
  // most after the page closed, then the unit sleeps without it.
  reset();inactivity.begin(1000,true);micListener=decltype(micListener){};micListener.running=micListener.stuck=true;micPageLeaves=0;Serial.lines.clear();
  at(31000);off();assert(micPageLeaves==1 && micListener.stopAt==31000 && !acquisition.begins);
  at(31000+MicSession::STOP_LIMIT_MS-1);off();assert(!shakeWake.sleeps && !acquisition.begins && Serial.lines.empty());
  at(31000+MicSession::STOP_LIMIT_MS);off();
  assert(shakeWake.sleeps==1 && Serial.lines.find("POWER_OFF_NOTICE mic_stop_timeout\n")!=std::string::npos);
  micListener=decltype(micListener){};
  // A real host remains inhibited while a failed VIN read is uncertain, but
  // promotion waits for verified input power and then restores normal timeout.
  reset();inactivity.begin(1000,true);hardwareSof=true;powerReadOk=false;
  poll(1000);poll(1250);assert(usbAwake.inhibited(1250) && inactivity.unusedShake());
  powerReadOk=true;powerSource=5;poll(2000);assert(!inactivity.unusedShake());
  hardwareSof=false;powerSource=4;poll(3000);
  assert(!usbAwake.inhibited(3000) && inactivity.remaining(3000)==60000);
  std::cout<<"PASS: multi-poll optimistic SOF with battery-only power preserves shake grace; verified VIN recovery promotes real USB use\n";
  reset();inactivity.begin(1000,true);hardwareSof=true;powerSource=1;poll(1000);
  assert(inactivity.unusedShake());hardwareSof=false;poll(1250);
  assert(inactivity.unusedShake() && inactivity.remaining(1250)==14750);
  at(31000);off();assert(shakeWake.sleeps==1);
  reset();inactivity.begin(1000,true);confirmedHost();assert(!inactivity.unusedShake());
  hardwareSof=false;powerSource=4;poll(2000);
  assert(!usbAwake.inhibited(2000) && inactivity.remaining(2000)==60000);
  std::cout<<"PASS: unconfirmed boot SOF preserves short shake grace; confirmed USB use and detach restore full selected timeout\n";
  reset();confirmedHost();const auto settings=prefs.values;
  for(uint32_t now=1500;now<=181000;now+=250){poll(now);off();}
  assertNoStandby();assert(prefs.values==settings && inactivity.minutes()==1);
  assert(hostReads<=722 && powerReads<=181 && locks==unlocks);
  std::cout<<"PASS: idle computer with no Serial reader stays awake beyond three timeouts; host/power polls bounded; settings/rails/charging path untouched\n";

  reset();powerSource=1;hardwareSof=true;poll(1000);assert(!usbAwake.remembered());hardwareSof=false;poll(1250);
  assert(!usbAwake.remembered() && !usbAwake.inhibited(1250));
  for(uint32_t now=1500;now<61000;now+=250)poll(now);
  assert(powerReads==1); // Only the optimistic first SOF caused a checked read.
  off();assert(!shakeWake.sleeps);at(61250);off();assert(shakeWake.sleeps==1);
  reset();powerSource=1;
  for(uint32_t now=1000;now<=61000;now+=250)poll(now);
  assert(!powerReads && !usbAwake.remembered());off();assert(shakeWake.sleeps==1);
  std::cout<<"PASS: optimistic boot pulse releases; charger and full-battery VIN do not establish host; ordinary battery/charger timer still sleeps\n";
  // A connected phone holds off the due inactivity sleep, with no standby
  // side effects; the sleep goes ahead once it has gone.
  reset();powerSource=1;at(61250);assert(inactivity.due(millis(),false));
  BleLink::linkUp=true;off();assertNoStandby();
  BleLink::linkUp=false;off();assert(shakeWake.sleeps==1);
  std::cout<<"PASS: a connected Bluetooth phone inhibits the inactivity sleep; its disconnect releases it\n";

  // A powered suspend: a sleeping computer, or PM1 still reading 5VIN after an
  // unplug (a production 0.22.1 unit did for all 92 s it ran on battery). The
  // host holds HOST_RETAIN_MS after its last SOF (1250); the release starts one
  // complete timeout, and PM1 is no longer read.
  reset();confirmedHost();hardwareSof=false;
  const uint32_t release=1250+UsbHostAwake::HOST_RETAIN_MS;
  for(uint32_t now=1500;now<release;now+=250){poll(now);off();assert(usbAwake.inhibited(now));}
  assertNoStandby();poll(release);
  assert(!usbAwake.remembered() && usbAwake.retainExpired() && !usbAwake.inhibited(release) && inactivity.elapsed(release)==0);
  const unsigned readsAtRelease=powerReads;
  poll(release+500);assert(inactivity.elapsed(release+500)==500);
  at(release+59999);off();assert(!shakeWake.sleeps);at(release+60000);off();assert(shakeWake.sleeps==1 && powerReads==readsAtRelease);
  std::cout<<"PASS: a powered host suspend holds HOST_RETAIN_MS though PM1 reads 5VIN; its release starts exactly one complete timeout and ends the PM1 reads\n";
  // A checked detach (5VIN gone) inside the bound releases at its read.
  reset();confirmedHost();hardwareSof=false;
  for(uint32_t now=1500;now<=5000;now+=250){poll(now);off();assert(usbAwake.inhibited(now));}
  assertNoStandby();powerSource=4;poll(5250);poll(6000);
  assert(!usbAwake.remembered() && !usbAwake.retainExpired() && !usbAwake.inhibited(6000) && inactivity.elapsed(6000)==0);
  at(65999);off();assert(!shakeWake.sleeps);at(66000);off();assert(shakeWake.sleeps==1);
  std::cout<<"PASS: checked detach starts exactly one complete timeout instead of immediate or repeatedly postponed standby\n";

  reset();confirmedHost();hardwareSof=false;powerSource=4;poll(2000);
  hardwareSof=true;powerSource=1;poll(2250);assert(usbAwake.inhibited(2250) && !usbAwake.remembered());
  poll(2500);assert(usbAwake.remembered());at(600000);pollUsbAwake(millis(),acquisition.snapshot());off();assertNoStandby();
  std::cout<<"PASS: reconnect inhibits immediately, then confirms remembered host; old battery deadline cannot power off\n";

  for(bool busFailure:{false,true}){
    reset();confirmedHost();hardwareSof=false;powerReadOk=!busFailure;mutexAvailable=busFailure;
    if(!busFailure)mutexAvailable=false; // Separate checked-read error and mutex miss.
    for(uint32_t now=1500;now<=3500;now+=250)poll(now);
    assert(!usbAwake.inhibited(3500) && usbAwake.remembered() && inactivity.elapsed(3500)==250);
    assert(locks<=3 && powerReads<=3);
    powerReadOk=mutexAvailable=true;powerSource=1;poll(4000);
    assert(usbAwake.inhibited(4000) && usbAwake.remembered() && inactivity.elapsed(4000)==0);assertNoStandby();
  }
  // A long Launch defers the PM1 reads: the host stays remembered (not
  // inhibited past the grace), and a checked read recovers it without new SOF
  // within HOST_RETAIN_MS of its last SOF (1250); past that it is forgotten.
  reset();confirmedHost();hardwareSof=false;acquisition.state.phase=AnalogTachometer::Phase::Launch;
  for(uint32_t now=1500;now<=9000;now+=250){poll(now);off();}
  assert(powerReads==1 && usbAwake.remembered() && !usbAwake.inhibited(9000));assertNoStandby();
  acquisition.state.phase=AnalogTachometer::Phase::Ready;poll(9250);
  assert(usbAwake.inhibited(9250) && powerReads==2);
  acquisition.state.phase=AnalogTachometer::Phase::Launch;
  for(uint32_t now=9500;now<=70000;now+=250){poll(now);off();}
  assert(!usbAwake.remembered() && usbAwake.retainExpired() && !usbAwake.inhibited(70000));assertNoStandby();
  acquisition.state.phase=AnalogTachometer::Phase::Ready;poll(70250);
  assert(!usbAwake.inhibited(70250) && powerReads==2);
  std::cout<<"PASS: power-read failures, mutex misses and long Launch deferral are bounded; host identity is kept and recovers without new SOF only within HOST_RETAIN_MS\n";

  reset();const uint32_t base=0xffffff00u;at(base);inactivity.touch(base);hardwareSof=true;powerSource=1;
  pollUsbAwake(base,acquisition.snapshot());clockUs+=250000;pollUsbAwake(millis(),acquisition.snapshot());assert(usbAwake.remembered());
  hardwareSof=false;powerSource=4;clockUs+=750000;pollUsbAwake(millis(),acquisition.snapshot());
  const uint32_t detached=millis();assert(!usbAwake.inhibited(detached));clockUs+=59999000;off();assert(!shakeWake.sleeps);
  clockUs+=1000;off();assert(shakeWake.sleeps==1 && inactivity.minutes()==1);
  std::cout<<"PASS: actual polling/standby countdown survives millis wrap\n";

  // A shake wake that cannot be armed still sleeps, for the side key alone
  // (through 0.20.5 it retried every minute and never slept).
  reset();shakeWake.armOk=false;at(61000);off();
  assert(shakeWake.arms==1 && shakeWake.clears==1 && shakeWake.sleeps==1 && shakeWake.keyOnly);
  std::cout<<"PASS: an IMU that cannot be armed falls back to a side-key sleep\n";
  // An NVS that refuses the wake markers (full) still sleeps, to wake on
  // Main (through 0.20.5 it deferred every sleep, every minute).
  reset();prefs.full=true;at(61000);off();
  if(!shakeWake.sleeps)std::cout<<"a refused wake marker kept the unit awake\n";
  assert(shakeWake.sleeps==1 && !prefs.values.count("wake_ui") && !prefs.values.count("wake_nav"));
  std::cout<<"PASS: a wake marker NVS refuses does not keep the unit awake\n";

  reset();poll(1000);at(61000);hardwareSof=true;powerSource=1;
  assert(!usbAwake.inhibited(millis()));off();assert(usbAwake.inhibited(millis()));assertNoStandby();
  std::cout<<"PASS: fresh timer-boundary SOF recheck prevents stale-false shutdown before owner checkpoint\n";

  reset();assert(practice.accept(1,true,6000,millis()));acquisition.state.launches=1;
  at(61000);Preferences::beforeWrite=[](){++flashWrites;clockUs+=178000;hardwareSof=true;powerSource=1;};
  off();assert(flashWrites==1 && !practiceStore.pending(practice));
  assert(usbAwake.inhibited(millis()) && acquisition.begins==1 && acquisition.resumes==1 && !acquisition.suspended);
  assert(!shakeWake.arms && !shakeWake.sleeps && !prefs.writes && !M5.Display.writes && !M5.Power.writes && !powerSaves);
  PracticeHistory reboot;PracticeStore reader;assert(reader.begin(reboot) && reboot.size()==1 && reboot.recent()->rpm==6000);
  std::cout<<"PASS: computer attached during178ms history flush prevents sleep, resumes owner and retains durable record without wake markers/rail writes\n";
  for(unsigned entries:{0u,PowerDiagnostics::CAPACITY+3}){
    reset();for(unsigned i=0;i<entries;++i)powerRecord(PowerDiagnostics::Sample);
    powerLog.sleeps=7;powerLog.checksum=PowerDiagnostics::hash(powerLog);
    const auto previous=powerLog;const auto settings=prefs.values;
    at(61000);attachOnPowerSave=true;off();
    assert(!shakeWake.sleeps && !acquisition.suspended && acquisition.resumes==1 && shakeWake.restores==1);
    assert(locks==1 && unlocks==1); // Last recheck does not acquire the already-held mutex.
    assert(!powerLog.pendingSleep && !sleepReceipt.magic && !prefs.values.count("wake_ui") && usbAwake.inhibited(millis()));
    assert(powerLog.sleeps==previous.sleeps && powerLog.count==previous.count && powerLog.next==previous.next);
    assert(!std::memcmp(powerLog.records,previous.records,sizeof(powerLog.records)) && PowerDiagnostics::valid(powerLog));
    assert(prefs.values==settings && inactivity.minutes()==1);
    std::cout<<"PASS: late power-log attachment cancels sleep/restores display+IMU+ADC, clears markers and rolls back diagnostics; prior_entries="<<entries<<"\n";
  }
  // A pull the inactivity sleep's flush drains abandons the sleep: the unit
  // stays on for minutes, so the pull may celebrate as in the loop (only the
  // side key and the restart, which go dark next, skip it).
  reset();at(61000);assert(inactivity.due(millis(),false));
  acquisition.events.push_back(Snapshot{AnalogTachometer::Phase::Ready,1,true,9000,1});
  off();
  assert(practice.size()==1 && motionPreps==1 && !shakeWake.sleeps && !lastShutdownTry && !acquisition.suspended && !inactivity.due(millis(),false));
  if(!celebrations)std::cout<<"a pull drained by the inactivity sleep's flush did not celebrate though the sleep was abandoned\n";
  assert(celebrations==1);
  std::cout<<"PASS: a pull drained by the inactivity sleep's flush abandons the sleep and may celebrate\n";
  std::cout<<"PASS: exact production pollUsbAwake and autoPowerOff; real USB policy, inactivity timer and alternating history store\n";
}
'''
with tempfile.TemporaryDirectory() as tmp:
    cpp=pathlib.Path(tmp)/'usb_pipeline.cpp'
    cpp.write_text(prefix+closed(source)+function('pollUsbAwake')+'\n'+function('logWearPull')+'\n'+result_page(source)+function('routeEvent','bool')+'\n'+shutdown_flush()+'\n'+function('autoPowerOff')+tests)
    exe=pathlib.Path(tmp)/'usb_pipeline'
    cmd=[os.environ.get('CXX','c++'),'-std=c++17','-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer',
         '-I'+str(args.firmware/'tests/fakes'),'-I'+str(args.firmware/'LaunchLabMini'),'-I'+str(args.firmware/'LaunchLabRpm'),str(cpp),'-o',str(exe)]
    subprocess.run(cmd,check=True)
    subprocess.run([str(exe)],check=True)

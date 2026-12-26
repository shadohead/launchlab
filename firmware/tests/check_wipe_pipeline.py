#!/usr/bin/env python3
"""Run the actual wipe UI/loop/USB flow with physical-button and storage fakes.

The wipe transaction and pinned M5 button implementation are real. Storage,
ADC acknowledgement, reboot and ordinary writers are observable host fakes.
No device, user history, NVS partition or release artifact is accessed.
"""
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile

from history_log_glue import result_page

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "LaunchLabMini/LaunchLabMini.ino"
BUTTON_COMMIT = "8b63555e7bd9ac71978c55ad868fd1d1d3b2ef3e"
BUTTON_FILES = {
    "Button_Class.hpp": "9bb5b2b35c74510cbbadd943b337deb814b81f894cfb3cc039bdf5ef14493a2d",
    "Button_Class.inl": "013f532e72067dc9350785c59110bb4f9cf635363434d58c71d075406d72b335",
    "LICENSE": "44611d917bece311f5c8eeffce83d8bf9e9ca3f815d262f694ff4a7996af50ea",
}


def function(source, name, result="void", static=True):
    signature = ("static " if static else "") + result + " " + name + "("
    start = source.index(signature)
    while source.index(";", start) < source.index("{", start):
        start = source.index(signature, start + 1)
    opening = source.index("{", start)
    end, depth = opening + 1, 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


def check_namespaces():
    """Wipe all clears a fixed list of NVS namespaces: every one the firmware opens must be on it.

    The test firmware's own (hil.h) is not in a release. Everything in flash
    (history, effects, the Analysis archive) goes with the whole partition.
    """
    sketch = ROOT / "LaunchLabMini"
    wipe = (sketch / "device_wipe.h").read_text()
    listed = set(re.findall(r'"([^"]+)"', wipe[wipe.index("NAMESPACES[]={"):wipe.index("};", wipe.index("NAMESPACES[]={"))]))
    listed.add(re.search(r'INTENT_SPACE="([^"]+)"', wipe).group(1))
    opened = {}
    for path in sorted([*sketch.glob("*.h"), *sketch.glob("*.ino")]):
        if path.name == "hil.h":
            continue
        for name in re.findall(r'"(ll-[\w-]+)"|\b(?:begin|nvs_open|open)\((?:\w+,)?"([\w-]+)"', path.read_text()):
            opened.setdefault(name[0] or name[1], path.name)
    missing = {name: where for name, where in opened.items() if name not in listed}
    if missing or len(opened) < 9:
        raise RuntimeError(f"Wipe all would leave these NVS namespaces behind: {missing} (found {sorted(opened)})")
    print(f"PASS: Wipe all clears every NVS namespace the firmware opens ({len(opened)})")


PREFIX = r'''
#include "controls.h"
#include "analysis_mode.h"
#include "analysis_details.h"
static AnalysisMode::Session analysis;
#include "start_mark_reference.h"
#include "usb_command_guard.h"
#include "accel_range.h"
#include "wipe_confirmation.h"
#include "press_aim.h"
#include "celebration_pacing.h"
#include "device_wipe.h"
#include "analog_tachometer.h"
#include "display_orientation.h"
#include "level_indicator.h"
#include "power_status.h"
#include "power_savers.h"
#include "cpu_power.h"
#include "usb_awake.h"
#include "rpm_estimator.h"
#include "brightness.h"
#include "sensor_profile_setting.h"
#include "mount_orientation.h"
#include "device_backup.h"
#include "theme_library.h"
#include "launch_motion.h"
#include "ble_link_fake.h"
static bool bluetoothOn=false;static bool bluetoothAtBoot=false;
// No battle card is up in these checks: every press is the page's (check_controls_pipeline has the cards).
static bool battlesOn=true;static uint8_t battleMatchTo=4;
#include "training_launch.h"
static Training::Progress trainingProgress;static Training::Setup savedTraining;static uint8_t trainingSetupWaits=0;static Training::Window trainingWindow;static uint32_t trainingBelowMin=0;static bool drawnDrillReady=false;
static Appearance::Bests personalBests;static uint8_t minRpmSteps=MinRpm::DEFAULT_STEPS;static uint64_t motionEnd=0;
namespace Battle {enum class Button:uint8_t {A,B,HoldB};static constexpr uint8_t MATCH_SHORT=4,MATCH_LONG=7;constexpr uint8_t stepMatch(uint8_t to,bool fewer){return uint8_t(fewer?to-1:to+1);}}
namespace Battle {struct Session {enum class View {None,Versus};};}
static struct {Battle::Session::View view(){return Battle::Session::View::None;}uint32_t card(){return 0;}}battle;
namespace BattleFeed {static bool cardShown(){return false;}static bool press(Battle::Button){return false;}
template<class S>static void tick(uint32_t,const S &){}}
#include "Button_Class.hpp"
#define M5UNIFIED_IMPLEMENTATION
#include "Button_Class.inl"
#include <cassert>
#include <deque>
#include <iostream>
#include <map>
#include <set>
#include <string>
#include <vector>
using Controls::Page;
static uint32_t clockMs=1000;
static uint32_t millis(){return clockMs;}
static uint64_t esp_timer_get_time(){return uint64_t(clockMs)*1000;}
static unsigned normalWrites=0,normalLoads=0,statusReads=0,draws=0,levelPolls=0,restarts=0;
static void delay(unsigned ms){clockMs+=ms;}
static void normal(){++normalWrites;}
static UsbCommandGuard usbCommands;
struct SerialFake {
  std::deque<char> input;std::vector<std::string> output;
  unsigned available()const{return input.size();}
  char read(){const auto c=input.front();input.pop_front();return c;}
  void println(const char *s){output.emplace_back(s);}void flush(){}
  std::vector<std::string> lines;
  template<class... T>void printf(const char *format,T... args){
    char line[256];snprintf(line,sizeof(line),format,args...);lines.emplace_back(line);
  }
  explicit operator bool()const{return true;}
  void feed(const std::string &s){for(char c:s)input.push_back(c);}
}Serial;
// USB output is drained (never Serial.flush(), which discards it): usb_tx.h.
namespace UsbTx {inline unsigned drains=0,keeps=0;inline bool drain(uint32_t){++drains;return true;}inline void keepMoving(){++keeps;}}
struct {void restart(){++restarts;}}ESP;
struct FaultPM1 {bool powerOff();};
namespace m5 {enum class board_t {board_M5StickS3,other};}
struct M5Fake {
  m5::board_t board=m5::board_t::other;auto getBoard()const{return board;}
  m5::Button_Class BtnA,BtnB;bool rawA=false,rawB=false;unsigned updates=0;
  void update(){++updates;BtnA.setRawState(millis(),rawA);BtnB.setRawState(millis(),rawB);}
  struct {unsigned rotation=0,brightness=0;bool asleep=false;void setRotation(unsigned n){rotation=n;}void setBrightness(unsigned n){brightness=n;}
    unsigned getBrightness()const{return brightness;}void setTextSize(unsigned){}void sleep(){asleep=true;}void wakeup(){asleep=false;} }Display;
  struct {FaultPM1 M5pm1;void setExtOutput(bool){normal();}}Power;
}M5;
struct IdleFake {bool masked(unsigned,unsigned,unsigned){return true;}template<class F>bool run(F fn){return fn();}};
static IdleFake &pm1Idle(){static IdleFake idle;return idle;}
struct {bool available=true;bool lock(){return available;}void unlock(){}bool quiet(uint32_t){return true;}}imuAcquisition;
static Controls::State controls;static Controls::Gesture gestureA,gestureB;
// The mic is off unless a test says otherwise: leaving its page stops it.
static struct {void freezeTrace(){} const void *trace()const{return nullptr;}
  const void *audioMetadata(uint32_t)const{return nullptr;}
  bool running=false;bool off()const{return !running;}bool holdsSleep(uint32_t)const{return running;}void dump(){}void askBench(){}void armTape(){}void sendTape(){}void launch(uint32_t,bool,float,uint64_t,uint64_t){}}micListener;
#include "dark_display.h"
static DarkDisplay darkDisplay;
#include "low_battery.h"
static EmptyBattery emptyBattery;
static unsigned micPageLeaves=0;static void leaveMicPage(){++micPageLeaves;micListener.running=false;}
static void tickMicPage(){}
static struct {
  bool busy() const {return false;}
  bool ready() const {return false;}
  bool recordPending() const {return false;}
  bool tick(bool,const AnalysisMode::Session &,const void *,uint64_t=0) {return false;}
  const AnalysisDetails::Summary *details() const {return nullptr;}
} analysisResults;
// Analysis's past spins stay closed here (check_controls_pipeline.py, check_spin_history_pipeline.py).
static struct {bool open()const{return false;}void holdB(){}} spinBrowser;
static bool pressSpinHistory(bool){return false;}
static void logAnalysisResults(){}
static void captureCalibration(bool){}
static void observeForecastCheckpoint(unsigned){}
static struct {void reset(){}} shadowLog;
static void captureStoppedCalibration(){}
// Analysis capture itself is exercised by check_analysis_lifecycle.py.
static bool calibrationCapturePending=false;
static uint32_t lastCaptureTry=0;
static bool interruptAnalysis(uint64_t){return true;}
static void exportLaunchWavs(){}
static void exportCalibrationBatch(){}
static void exportCalibration(){}
static WipeConfirmation wipeConfirmation;
static bool wipeFailed=false,wipeBlocked=false,wipeComplete=false;
static bool wipeCheckpointHeld=false,wipeBootRecovery=false,wipeRestartRequested=false;
static bool motionPending=false,dirty=false,diagnostics=false,historyPage=false,demo=false,motionDemo=false,tournamentMode=false;
static bool extPower=false,stress=false,restorePreview=false,settingsSaveError=false,displayFlipped=false;
static bool celebrationSound=false,soundPreview=false,lastFault=false,effectWasMoving=false;
static uint8_t brightnessPercent=Brightness::DEFAULT_PERCENT;
static uint32_t lastDraw=0,lastStatus=0,lastRevision=0,lastBelowMin=0,newSessionAt=0,tournamentHintUntil=0,uiStalls=0,historyOffset=0;
static AnalogTachometer::Phase lastPhase=AnalogTachometer::Phase::Ready;
namespace PracticeUI {enum class View:uint8_t{Recent,Best,Trend,Battery,Settings};}
static PracticeUI::View historyView=PracticeUI::View::Recent;
enum class TournamentView:uint8_t{RecordingOnly,Rpm};
static TournamentView tournamentView=TournamentView::RecordingOnly;
static const char *tournamentViewName(){return "recording_only";}
static RpmEstimator::Mode rpmEstimator=RpmEstimator::DEFAULT_MODE;
static StickS3SensorProfile::Mode sensorProfile=StickS3SensorProfile::DEFAULT_MODE;static StartMarkReference::Reference startMarks;static bool startMarksDirty=false;
static MountOrientation::Mode mountMode=MountOrientation::Mode::Top,liveMount=MountOrientation::Mode::Top;
static Appearance::Config appearance;static Appearance::Celebration bestEffect,editorEffect;static Themes::Library themeLibrary;
static InactivityTimer inactivity;static OpticalSleepGuard opticalGuard;static HeldButtonUse heldButtons;static StickS3Level level;static StickS3Level::Reading drawnLevel;
#include "bey_compass.h"
static BeyCompass::Mode compassMode=BeyCompass::Mode::Right;static bool drawnArrow=false;
static UsbHostAwake usbAwake;
struct {uint32_t magic=123;}sleepReceipt;
struct Sound {unsigned stops=0,shutdowns=0,hits=0,misses=0;bool cue(bool hit,Appearance::Sound){++(hit?hits:misses);return true;}void stop(){++stops;}void shutdown(){++shutdowns;}bool streaming()const{return false;}}soundPlayer;
static struct {bool active=false;}soundRequest;
@CELEBRATION_HOLD@
struct LaunchFeedback {enum class Replay {Twice,Loop};};
struct Feedback {
  bool visible=true;void clear(){visible=false;}bool shown()const{return visible;}bool automatic()const{return visible;}bool protects(uint32_t)const{return visible;}
  template<typename... T>void show(T...){visible=true;}bool tick(uint32_t){return false;}int replay()const{return 0;}
  unsigned replayElapsed(uint32_t)const{return 0;}unsigned lastReplayElapsed()const{return 0;}
  unsigned position(unsigned elapsed)const{return elapsed;}
}launchFeedback;
struct Receiver {
  bool receiving=false;unsigned cancellations=0;
  bool active()const{return receiving;}void cancel(){receiving=false;++cancellations;}
  void start(uint32_t){receiving=true;normal();}
}restoreRx,themeRx,milestoneRx,effectRx,splashRx;
#include "splash_fake.h"
enum class Action{IdleCheckpointBegin,CheckpointEnd,Pin,Reset};
struct Snapshot {
  uint64_t burstStartHostUs=0,burstEndHostUs=0;
  AnalogTachometer::Phase phase=AnalogTachometer::Phase::Ready;
  bool opticalIdle=true;
  uint32_t launches=7,revision=1,revolutions=3;bool valid=true,signalFault=false;
  float resultRpm=6000,amplitude=1000,startNoise=3,contrast=1000,noise=3;uint64_t detectorUs=1000000;uint32_t strongTurns=0;
  float minRpm=0,belowMinRpm=0;uint32_t belowMin=0;bool wearCheck=false;
  bool ready=true,suspended=false;
  uint8_t pin=1;const char *endName()const{return "gap";}const char *stateName()const{return "Ready";}
};
static void followAnalysisLaunch(const Snapshot &event){
  micListener.launch(event.launches,event.valid,event.resultRpm,event.burstStartHostUs,event.burstEndHostUs);
}
struct Acquisition {
  Snapshot state;bool failBegin=false,advanceBeforeAck=false,launchBeforeAck=false,suspended=false;
  unsigned begins=0,resumes=0,eventDrains=0;std::deque<Snapshot> events;
  Snapshot snapshot()const{return state;}
  void displayBoundary(bool){}
  bool request(Action action,uint32_t expected=0) {
    if(action==Action::IdleCheckpointBegin) {
      ++begins;if(advanceBeforeAck)++state.launches;
      if(launchBeforeAck)state.phase=AnalogTachometer::Phase::Launch;
      if(failBegin || state.phase==AnalogTachometer::Phase::Launch || expected!=state.launches)return false;
      suspended=true;return true;
    }
    if(action==Action::CheckpointEnd){++resumes;suspended=false;return true;}
    normal();return true;
  }
  bool takeEvent(Snapshot &out) {
    ++eventDrains;if(events.empty())return false;out=events.front();events.pop_front();return true;
  }
}acquisition;
struct Practice {
  struct Record{uint32_t number=1,session=1;float rpm=6000;}record;
  unsigned accepted=0;
  bool accept(uint32_t,bool,float,uint32_t){++accepted;normal();return true;}
  const Record *recent()const{return &record;}
}practice;
static bool resolveUnread(){return true;}  // every copy read at boot
static LaunchMotion::Trace latestMotion,demoMotion;
namespace MotionUI {static void makeDemo(LaunchMotion::Trace &,bool){normal();}}
namespace MotionReplay {static bool playbackNeedsFrame(const LaunchMotion::Trace &,unsigned,unsigned){return false;}static unsigned playbackDurationMs(const LaunchMotion::Trace &){return 0;}}
static bool visibleDisplayFlipped(){return false;}
struct Prefs {unsigned writes=0;size_t putUChar(const char *,uint8_t){++writes;normal();return 1;}
  bool putBool(const char *,bool){++writes;normal();return true;}}prefs;
// The blocked wipe page's power-off (wipeBlockedPowerOff): PM1 powers off from
// sleep(); the PM1 fake refuses every attempt.
static UsbStandby usbStandby{};static uint64_t standbyRecheckUs(){return 900000000;}
struct HWCDC {inline static bool plugged=false;static bool isPlugged(){return plugged;}};
struct {void invalidate(){}}frameRows;static uint8_t backlightValue(){return 255;}
struct Asleep {};
static constexpr unsigned GPIO_NUM_13=13;
static bool digitalRead(unsigned){return true;}
static void esp_deep_sleep_start(){assert(false);}
static void esp_deep_sleep(uint64_t us){assert(us==900000000);throw Asleep{};}
static constexpr unsigned ESP_SLEEP_WAKEUP_ALL=0;
static void esp_sleep_disable_wakeup_source(unsigned){}
static void esp_sleep_enable_ext0_wakeup(unsigned,unsigned){}
struct ShakeWake {
  static constexpr uint8_t SYSTEM_IRQ_MASK=0x44,VIN_REMOVED=PM1_VIN_REMOVED_IRQ;
  unsigned sleeps=0,refusals_=0;
  static constexpr uint64_t USB_RECHECK_US=900000000;
  @REFUSAL_LIMIT@
  bool arm(){normal();return true;}bool restore(){normal();return true;}
  uint64_t vinRemovalRecheck(uint64_t us){assert(us==USB_RECHECK_US);return us;}
  bool deepSleepWakes(uint64_t,bool){return true;}
  @PM1_SLEEP@
}shakeWake;
bool FaultPM1::powerOff(){
  assert(!M5.Display.brightness && M5.Display.asleep && soundPlayer.shutdowns);
  assert(usbStandby.magic==UsbStandby::MAGIC && usbStandby.keyOnly && wipeBlocked);
  ++shakeWake.sleeps;return false;
}
static unsigned restoreFailureNotes=0;static void noteMotionRestoreFailure(){++restoreFailureNotes;}
static void status(){++statusReads;}
static void periodicStatus(uint32_t,const Snapshot &){}
static PressAim pressAim;static uint32_t screenOnTop();static uint32_t screenOnTop(bool pairing,uint32_t number);
static bool draw(const Snapshot &){++draws;pressAim.drawn(screenOnTop(),millis());return true;}
static void pollLevel(uint32_t){++levelPolls;}
static void previewSetting(){normal();}static void previewSound(){normal();}static void previewEffect(){normal();}
static void commitSetting(){normal();}static void cancelSettingEdit(){normal();}
static void toggleFeedback(){normal();}static void browseOlder(){normal();}static void newSession(){normal();}
static void pollRestore(const Snapshot &){normal();restoreRx.receiving=false;}
static void pollThemeRequest(const Snapshot &){normal();themeRx.receiving=false;}
static void listThemes(){normal();}static void themeReply(){}
#include "tournament_logo_setting.h"
static bool logoRequest=false;
static void pollMilestoneRequest(const Snapshot &){normal();milestoneRx.receiving=false;}
static void listMilestones(){normal();}static void milestoneReply(){}
static void pollEffectRequest(const Snapshot &){normal();effectRx.receiving=false;}
static void listEffects(){normal();}static void startEffectRequest(){effectRx.start(0);}
static void pollSplashRequest(const Snapshot &){normal();splashRx.receiving=false;}static void endSplashRequest(){splashRx.cancel();}
static void listSplash(){normal();}static void startSplashRequest(){splashRx.start(0);}
static void startRestore(){restoreRx.start(0);}
static uint8_t settingValue(unsigned){return 0;}
static void exportPowerLog(){normal();}static void toggleHistory(){normal();}static void nextView(){normal();}
static void exportMotion(){normal();}static void exportHistory(){normal();}static void exportBackup(){normal();}
static void previewHistory(){normal();}static void checkStorage(){normal();}static void checkMotionStorage(){normal();}
static void exportScreen(){normal();}static void exportSignal(){normal();}
static Appearance::Effect celebrationEffect(){return Appearance::Effect::Flames;}
static void previewBestEffect(Appearance::Effect){normal();}
static unsigned motionPreps=0,startMarkNotes=0;
static unsigned celebrations=0;static void prepareMotion(const Snapshot &,bool celebrate=true){++motionPreps;celebrations+=celebrate;normal();}static void logLaunchMetrics(const Snapshot &){normal();}static void noteStartMark(const Snapshot&){++startMarkNotes;}static void saveStartMarks(){}
// A capture that finishes (motionReady, set by a test) reaches Training as finishMotion does.
static void trainingLaunch();static bool motionReady=false;
static void finishMotion(){normal();if(motionReady){motionReady=false;trainingLaunch();}}static void retryMotion(uint32_t,const Snapshot &){normal();}
static void saveHistory(uint32_t,const Snapshot &){normal();}
// The battle records are saved from RAM like history: never after an erase attempt.
static void saveRivals(uint32_t,const Snapshot &){normal();}
// Settings saves and the orphaned-checkpoint release must never run after an
// erase attempt: one would write old RAM, the other resume the held checkpoint.
static void saveSettings(uint32_t,const Snapshot &){normal();}static void restartForBluetooth(uint32_t,const Snapshot &){}static void releaseOrphanCheckpoint(uint32_t,const Snapshot &){normal();}static void tickSpinHistory(const Snapshot &){normal();}
struct SettingsSave {static constexpr uint32_t Bonds=4096,Bluetooth=2048,Battles=32768,Training=524288,TrainingSetup=2097152;enum Item:uint32_t {Pin=128,ExtPower=256,AnalysisResult=65536};uint32_t marked=0;void mark(uint32_t items){marked|=items;normal();}bool pending()const{return false;}}settingsSave;
static void pollBattery(uint32_t,const Snapshot &){normal();}static void tickPowerLog(uint32_t,const Snapshot &){normal();}static void tickHistoryLog(uint32_t,const Snapshot &){normal();}
static void pollUsbAwake(uint32_t,const Snapshot &){normal();}static void tickSound(const Snapshot &){normal();}
// Side-key power-off has its own production harness; its wipe guard is tested there.
static bool powerKeyRequested=false,emptyBatteryOff=false;static uint32_t powerKeyRequestedAt=0;
// The loop polls the key (a latched click becomes powerKeyRequested, as in
// pollPowerKey); powerKeyOff itself, and its wipe guard, are tested there.
static unsigned keyPolls=0;static bool clickPending=false;
static void pollPowerKey(uint32_t now){++keyPolls;if(clickPending){clickPending=false;powerKeyRequested=true;powerKeyRequestedAt=now;}}
static void powerKeyOff(uint32_t,const Snapshot &){}
static void beginWipe();static void cancelWipe();
namespace DeviceWipe {
// Host replacement of the platform adapter only. The transaction core above
// still executes real inspect/begin/resume and its exact namespace order.
struct NvsStore {
  inline static State marker=State::Clean;
  inline static std::map<std::string,std::string> records;
  inline static unsigned inspections=0,intents=0,clears=0,removals=0;
  inline static unsigned failClear=0;inline static bool failIntent=false,failRemove=false,boot=false;
  static void writerGuard(){assert(wipeBlocked || boot);assert(boot || acquisition.suspended || wipeBootRecovery);}
  State inspectIntent(){++inspections;return marker;}
  bool setIntent(){writerGuard();++intents;if(failIntent)return false;marker=State::Pending;return true;}
  bool clearNamespace(const char *name) {
    writerGuard();assert(marker==State::Pending && ownedNamespace(name));++clears;
    records.erase(name);return clears!=failClear; // Failure may follow partial mutation.
  }
  inline static unsigned flashClears=0;
  bool clearFlash(){writerGuard();assert(marker==State::Pending && clears>=NAMESPACE_COUNT);++flashClears;return true;}
  bool clearIntent(){writerGuard();++removals;if(failRemove)return false;marker=State::Clean;return true;}
  static void seed(State state=State::Clean) {
    marker=state;records.clear();for(const auto *name:NAMESPACES)records[name]="old synthetic RAM image";
    records["unrelated"]="must survive";inspections=intents=clears=removals=failClear=flashClears=0;
    failIntent=failRemove=boot=false;
  }
};
}
'''


COMMON = r'''
using Store=DeviceWipe::NvsStore;
using Stage=WipeConfirmation::Stage;
static void reset() {
  clockMs=1000;normalWrites=normalLoads=statusReads=draws=levelPolls=restarts=0;
  controls={};gestureA={};gestureB={};wipeConfirmation={};pressAim={};
  wipeFailed=wipeBlocked=wipeComplete=wipeCheckpointHeld=wipeBootRecovery=wipeRestartRequested=false;
  motionPending=dirty=diagnostics=historyPage=demo=motionDemo=tournamentMode=false;
  extPower=stress=restorePreview=settingsSaveError=displayFlipped=celebrationSound=soundPreview=lastFault=effectWasMoving=false;
  lastDraw=lastStatus=lastRevision=lastBelowMin=newSessionAt=tournamentHintUntil=uiStalls=historyOffset=0;
  acquisition={};practice={};motionPreps=startMarkNotes=celebrations=0;trainingProgress={};savedTraining={};trainingWindow={};trainingBelowMin=0;drawnDrillReady=false;motionEnd=0;personalBests={};minRpmSteps=MinRpm::DEFAULT_STEPS;latestMotion={};motionReady=false;settingsSave.marked=0;M5={};imuAcquisition.available=true;Serial={};restoreRx={};soundPlayer={};soundRequest={};
  M5.BtnA.setHoldThresh(1000);M5.BtnB.setHoldThresh(1000);
  launchFeedback={};inactivity={};level={};usbAwake={};appearance={};bestEffect={};editorEffect={};sleepReceipt.magic=123;
  prefs={};Store::seed();
  keyPolls=0;clickPending=powerKeyRequested=false;powerKeyRequestedAt=0;HWCDC::plugged=false;
  shakeWake={};usbStandby={};darkDisplay={};emptyBattery={};BleLink::linkUp=false;
@RESET_POWER@}
static void stepAt(uint32_t now,bool a=false,bool b=false,bool fresh=true) {
  clockMs=now;M5.rawA=a;M5.rawB=b;imuAcquisition.available=fresh;loop();
}
static void step(bool a=false,bool b=false,bool fresh=true){stepAt(clockMs+20,a,b,fresh);}
static void tapA(){step(true);step(false);step(false);}
'''


TESTS = r'''
static void open() {
  controls.page=Page::Settings;controls.setting=unsigned(Controls::Setting::WipeAll);syncNavigation();step();
  tapA();assert(controls.page==Page::Wipe && wipeConfirmation.stage()==Stage::Warning);
  assert(wipeConfirmation.active() && !wipeConfirmation.awaitingRelease() && !Store::intents);
}
static void arm() {
  tapA();assert(wipeConfirmation.stage()==Stage::Confirm);
  tapA();assert(wipeConfirmation.stage()==Stage::Armed && !wipeConfirmation.awaitingRelease());
}
static uint32_t startHold(){const auto start=clockMs+20;stepAt(start,true);return start;}
static void holdUntil(uint32_t start,uint32_t duration) {
  for(uint32_t elapsed=100;elapsed<duration;elapsed+=100)stepAt(start+elapsed,true);
  stepAt(start+duration,true);
}
static void noErase(){assert(!Store::intents && !Store::clears && !Store::removals && !wipeBlocked && !restarts);}
static void usbBlocked() {
  const auto stage=wipeConfirmation.stage();const auto writes=normalWrites;
  // A transfer can also become active externally after the dialog opens.
  // The entry guard must cancel it before pollRestore, not just ignore R.
  restoreRx.receiving=true;themeRx.receiving=true;milestoneRx.receiving=true;effectRx.receiving=true;splashRx.receiving=true;
  Serial.feed("aaoooRgxE0SyzwntqcdhPuKeiMUFXBD\npp");
  while(Serial.available())pollCommands(acquisition.snapshot());
  assert(!restoreRx.active() && !themeRx.active() && !milestoneRx.active() && !effectRx.active() && !splashRx.active() && wipeConfirmation.stage()==stage && normalWrites==writes && statusReads>=2);
  noErase();
}
static void pendingUsbPrefix() {
  for(const char *prefix:{"g","E"}) {
    reset();Serial.feed(prefix);pollCommands(acquisition.snapshot());open();
    const auto writes=normalWrites;Serial.feed("b\n");pollCommands(acquisition.snapshot());
    assert(controls.page==Page::Settings && !wipeConfirmation.active());
    // If the old prefix survived cancellation, this digit/newline would
    // change GPIO or play an effect on the normal settings screen.
    Serial.feed("1\n");pollCommands(acquisition.snapshot());
    assert(normalWrites==writes && !acquisition.begins);noErase();
  }
}
static void physicalAndUsb() {
  reset();restoreRx.receiving=true;open();assert(!restoreRx.active());
  usbBlocked();tapA();assert(wipeConfirmation.stage()==Stage::Confirm);usbBlocked();
  tapA();assert(wipeConfirmation.stage()==Stage::Armed);usbBlocked();
  // Direct compatibility callbacks cannot create the final physical event.
  for(unsigned i=0;i<8;++i){holdA();buttonA();pollWipe(clockMs,true,acquisition.snapshot());}noErase();
  const auto start=startHold();holdUntil(start,2999);noErase();
  const auto writes=normalWrites,drains=acquisition.eventDrains;
  acquisition.events.push_back(acquisition.snapshot());Serial.feed("Rtxgn");
  stepAt(start+3000,true);
  assert(wipeComplete && wipeBlocked && wipeCheckpointHeld && acquisition.suspended);
  assert(Store::clears==DeviceWipe::NAMESPACE_COUNT && Store::flashClears==1 && Store::removals==1 && Store::marker==DeviceWipe::State::Clean);
  assert(Store::records.size()==1 && Store::records.at("unrelated")=="must survive");
  assert(normalWrites==writes && acquisition.eventDrains==drains && !restarts && !acquisition.resumes);
  step(true);assert(!restarts && normalWrites==writes);
  // A cached physical release cannot authorize reboot either.
  M5.rawA=false;M5.update();step(false,false,false);assert(!restarts);
  step();assert(restarts==1 && wipeRestartRequested && !sleepReceipt.magic);
  step();assert(restarts==1 && normalWrites==writes && !acquisition.resumes);
}
// A phone that asks for the history while the wiped stick waits for the button
// to come up gets nothing: the launches are still in memory until the restart.
static void phoneAfterWipe() {
  reset();bluetoothAtBoot=bluetoothOn=true;BleLink::linkUp=true;BleLink::answered=0;BleLink::asked=1;step();
  assert(BleLink::answered==1);  // before, it is answered
  open();arm();BleLink::asked=1;step();assert(BleLink::answered==2 && BleLink::linkUp);
  const auto start=startHold();holdUntil(start,3000);assert(wipeComplete);
  BleLink::asked=1;for(unsigned i=0;i<50;++i)step(true);
  if(BleLink::answered!=2 || BleLink::linkUp){std::cerr<<"a phone was answered after the wipe\n";std::exit(1);}
  step();assert(restarts==1);
  // Nor from a stick whose wipe failed, until it has restarted.
  reset();BleLink::linkUp=true;open();arm();Store::failClear=1;{const auto again=startHold();holdUntil(again,3000);}
  assert(wipeBlocked && !wipeComplete);BleLink::answered=0;BleLink::asked=1;step();step();assert(!BleLink::answered);
  BleLink::asked=0;BleLink::linkUp=bluetoothAtBoot=bluetoothOn=false;reset();
}
static void interruptedHold() {
  for(unsigned kind=0;kind<4;++kind) {
    reset();open();arm();const auto start=startHold();holdUntil(start,2800);
    if(kind==0)stepAt(start+3000,true,true); // B wins at the deadline.
    if(kind==1)stepAt(start+3000,true,false,false); // Cached down never completes.
    if(kind==2)stepAt(start+3501,true); // Blocking operation is not observed holding.
    if(kind==3)stepAt(start+2820,false); // A debounced release resets progress.
    noErase();
    if(kind==0)assert(controls.page==Page::Settings && !wipeConfirmation.active());
    else {
      assert(wipeConfirmation.elapsed(clockMs)==0);
      step(false);assert(!wipeConfirmation.awaitingRelease());
      const auto next=startHold();holdUntil(next,3000);assert(wipeComplete);
    }
  }
  reset();open();arm();const auto opened=clockMs;
  stepAt(opened+30000);assert(controls.page==Page::Settings && !wipeConfirmation.active());noErase();
  reset();open();Serial.feed("b");pollCommands(acquisition.snapshot());
  assert(controls.page==Page::Settings && !wipeConfirmation.active());noErase();
}
static void busyDoesNotWrite() {
  for(unsigned kind=0;kind<4;++kind) {
    reset();open();arm();
    if(kind==0)motionPending=true;
    if(kind==1)acquisition.launchBeforeAck=true;
    if(kind==2)acquisition.failBegin=true;
    if(kind==3)acquisition.advanceBeforeAck=true;
    const auto start=startHold();holdUntil(start,3000);noErase();
    assert(wipeFailed && wipeConfirmation.active() && wipeConfirmation.stage()==Stage::Warning);
    assert(!wipeCheckpointHeld && !acquisition.suspended && !acquisition.resumes);
    assert(acquisition.begins==(kind==0?0u:1u));
  }
}
static void unseenWarningsDuringLaunch() {
  for(unsigned advances=0;advances<3;++advances) {
    reset();open();for(unsigned i=0;i<advances;++i)tapA();
    const auto stage=wipeConfirmation.stage();const auto drawCount=draws;
    acquisition.state.phase=AnalogTachometer::Phase::Launch;
    tapA();tapA();assert(wipeConfirmation.stage()==stage && draws==drawCount);noErase();
    // A press begun while the screen is frozen, then released on the first
    // Ready frame, must not acknowledge a warning the owner has not seen.
    step(true);acquisition.state.phase=AnalogTachometer::Phase::Ready;step(false);step(false);
    assert(wipeConfirmation.stage()==stage);noErase();
    for(unsigned i=advances;i<2;++i)tapA();
    assert(wipeConfirmation.stage()==Stage::Armed);
    const auto start=startHold();holdUntil(start,3000);assert(wipeComplete);
  }
  // Even entry into Wipe during a burst must wait for a displayed warning.
  reset();controls.page=Page::Settings;controls.setting=unsigned(Controls::Setting::WipeAll);syncNavigation();step();draws=0;
  acquisition.state.phase=AnalogTachometer::Phase::Launch;tapA();
  assert(controls.page==Page::Wipe && wipeConfirmation.stage()==Stage::Warning && !draws);
  tapA();assert(wipeConfirmation.stage()==Stage::Warning);noErase();
  acquisition.state.phase=AnalogTachometer::Phase::Ready;step();assert(draws);
  arm();const auto entryHold=startHold();holdUntil(entryHold,3000);assert(wipeComplete);

  reset();open();arm();const auto start=startHold();holdUntil(start,2800);
  acquisition.state.phase=AnalogTachometer::Phase::Launch;stepAt(start+2900,true);
  assert(wipeConfirmation.elapsed(clockMs)==0 && wipeConfirmation.awaitingRelease());
  acquisition.state.phase=AnalogTachometer::Phase::Ready;
  for(unsigned elapsed=3000;elapsed<=6000;elapsed+=100)stepAt(start+elapsed,true);
  noErase();step();assert(!wipeConfirmation.awaitingRelease());
  const auto retry=startHold();holdUntil(retry,3000);assert(wipeComplete);

  reset();open();arm();acquisition.state.phase=AnalogTachometer::Phase::Launch;
  step(false,true);assert(controls.page==Page::Settings && !wipeConfirmation.active());noErase();
  reset();open();acquisition.state.phase=AnalogTachometer::Phase::Launch;
  stepAt(clockMs+30000);assert(controls.page==Page::Settings && !wipeConfirmation.active());noErase();
}
static void partialFailureBlocksOldRam() {
  for(unsigned kind=0;kind<3;++kind) {
    reset();open();arm();Store::failIntent=kind==0;Store::failClear=kind==1?3:0;Store::failRemove=kind==2;
    const auto start=startHold();holdUntil(start,3000);
    assert(wipeBlocked && wipeFailed && !wipeComplete && wipeCheckpointHeld && acquisition.suspended);
    const auto writes=normalWrites,drains=acquisition.eventDrains,clears=Store::clears;
    acquisition.events.push_back(acquisition.snapshot());Serial.feed("Rtxg1\nbnaooS");restoreRx.receiving=true;
    for(unsigned i=0;i<10;++i)step();
    assert(normalWrites==writes && acquisition.eventDrains==drains && Store::clears==clears);
    assert(!restarts && !acquisition.resumes && Serial.available());
    // The exact blocked-loop/display-power path dims without retrying writes,
    // draining queued results or abandoning the pending wipe transaction.
    const auto stillWrites=normalWrites,stillDraws=draws;
    stepAt(clockMs+30000);
    assert(M5.Display.brightness==26 && normalWrites==stillWrites && draws==stillDraws);
    cancelWipe();assert(controls.page==Page::Wipe && wipeBlocked);
    tapA();assert(wipeConfirmation.active());
    step(false,true);assert(!wipeConfirmation.active() && controls.page==Page::Wipe);
    step();assert(!restarts); // Cancel's B release cannot become error-page reboot.
    Store::failIntent=Store::failRemove=false;Store::failClear=0;
    restoreRx.receiving=false;Serial.input.clear();tapA();assert(wipeConfirmation.active());
    arm();const auto retry=startHold();holdUntil(retry,3000);
    assert(wipeComplete && acquisition.begins==1 && !acquisition.resumes);
    assert(Store::records.size()==1 && !restarts);step();assert(restarts==1);
  }
}
static void bootRecovery() {
  for(auto state:{DeviceWipe::State::Clean,DeviceWipe::State::Pending,DeviceWipe::State::Invalid,DeviceWipe::State::Error}) {
    reset();Store::marker=state;Store::boot=true;actualBootBoundary();Store::boot=false;
    if(state==DeviceWipe::State::Clean || state==DeviceWipe::State::Pending) {
      assert(normalLoads==1 && !wipeBlocked && !wipeBootRecovery);
      assert(Store::clears==(state==DeviceWipe::State::Pending?DeviceWipe::NAMESPACE_COUNT:0));
      if(state==DeviceWipe::State::Pending)assert(!sleepReceipt.magic && Store::records.size()==1);
    } else {
      assert(!normalLoads && wipeBlocked && wipeBootRecovery && wipeFailed && !Store::clears);
      assert(controls.page==Page::Wipe && !acquisition.begins);
      const auto writes=normalWrites;Serial.feed("RtxbnaooS");step();assert(normalWrites==writes);
    }
  }
  reset();Store::marker=DeviceWipe::State::Pending;Store::failClear=2;Store::boot=true;
  actualBootBoundary();Store::boot=false;
  assert(!normalLoads && wipeBlocked && wipeBootRecovery && Store::marker==DeviceWipe::State::Pending);
  Store::failClear=0;step();tapA();arm();const auto retry=startHold();holdUntil(retry,3000);
  assert(wipeComplete && !acquisition.begins && !acquisition.resumes);step();assert(restarts==1);
}
// A failed erase, or a boot marker that cannot be resumed, blocks every save
// until restart. Through 0.20.10 that page also ignored the side key and never
// slept, a drain until flat (PM1's double click aside). Its power-off writes
// nothing, so the guarantee stands; the next boot blocks again.
static void blockedPowerOff() {
  for(unsigned kind=0;kind<2;++kind) {
    reset();
    if(kind==0) {
      open();arm();Store::failClear=3;const auto start=startHold();holdUntil(start,3000);
      assert(wipeBlocked && wipeFailed && !wipeComplete && acquisition.suspended);
    } else {
      Store::marker=DeviceWipe::State::Invalid;Store::boot=true;actualBootBoundary();Store::boot=false;
      assert(wipeBlocked && wipeBootRecovery && !normalLoads);
    }
    const auto writes=normalWrites,clears=Store::clears,intents=Store::intents,removals=Store::removals;
    auto nothingWritten=[&]{
      assert(normalWrites==writes && Store::clears==clears && Store::intents==intents && Store::removals==removals);
      assert(wipeBlocked && controls.page==Page::Wipe && !restarts && !acquisition.resumes && !normalLoads);
    };
    // The side key: read on the blocked page, and it powers off.
    step();const auto polls=keyPolls;clickPending=true;step();
    if(!shakeWake.sleeps)std::cout<<"the blocked wipe page ignored the side key\n";
    assert(keyPolls>polls && shakeWake.sleeps==1 && !powerKeyRequested);
    nothingWritten();
    // PM1 refused (the fake returns): the screen is back on the same page.
    assert(!M5.Display.asleep && M5.Display.brightness);
    // No button for IDLE_MS: it powers off by itself, writing nothing.
    using P=WipeBlockedPower;
    inactivity.touch(clockMs);const uint32_t used=clockMs;
    while(clockMs-used<P::IDLE_MS-20)step();
    assert(shakeWake.sleeps==1);
    stepAt(used+P::IDLE_MS);
    if(shakeWake.sleeps!=2)std::cout<<"the blocked wipe page never slept\n";
    assert(shakeWake.sleeps==2);
    nothingWritten();
    // A refused power-off is retried a minute later, not every pass.
    for(unsigned i=0;i<100;++i)step();
    assert(shakeWake.sleeps==2);
    uint32_t third=used+P::IDLE_MS+P::RETRY_MS;
    if(kind==1){
      // On a computer only the key may start the third attempt.
      HWCDC::plugged=true;stepAt(third);assert(shakeWake.sleeps==2);clickPending=true;++third;
    }
    try{stepAt(third);assert(false);}catch(Asleep&){}
    assert(shakeWake.sleeps==3 && M5.Display.asleep && !M5.Display.brightness);
    nothingWritten();
  }
}
static void standbyGuard() {
  reset();open();const auto writes=normalWrites;
  inactivity.touch(millis()-inactivity.timeout());autoPowerOff(millis(),acquisition.snapshot());
  assert(normalWrites==writes && !acquisition.begins);
  controls.page=Page::Main;wipeBlocked=true;autoPowerOff(millis(),acquisition.snapshot());
  assert(normalWrites==writes && !acquisition.begins);
}
// The loop tells the radio when the stick has lain unused (ble_advertising.h).
static void slowAdvertising() {
  reset();inactivity.touch(1000);
  stepAt(30999);assert(!BleLink::unhurried);stepAt(31000);assert(BleLink::unhurried);
  for(auto page:{Page::Bluetooth,Page::BeybladeX}){controls.page=page;stepAt(clockMs+10);assert(!BleLink::unhurried);}
  controls.page=Page::Menu;stepAt(clockMs+10);assert(BleLink::unhurried);
  stepAt(clockMs+10,true);stepAt(clockMs+10,true);assert(!BleLink::unhurried);
}
// A phone can hold the display off (dark_display.h): the panel sleeps until a
// press, and again ten seconds after the last one.
static void displayOff() {
  reset();launchFeedback.visible=false;bluetoothAtBoot=bluetoothOn=BleLink::linkUp=true;darkDisplay.set(true);
  step();assert(darkDisplay.panelAsleep && M5.Display.asleep);
}
static void released(){step();step();}
// Through 0.22.2 the panel went dark over an armed Wipe all, and the hold that
// was meant to wake it erased the unit.
static void wipeOnADarkScreen() {
  displayOff();step(true);released();assert(!M5.Display.asleep);
  open();arm();const auto armed=clockMs;
  while(clockMs-armed<DarkDisplay::WAKE_MS+1000)step();
  const bool wentDark=M5.Display.asleep;
  if(wentDark) {
    const auto start=startHold();holdUntil(start,3000);
    if(wipeComplete)std::cout<<"a hold to wake the black screen erased everything\n";
  }
  assert(controls.page==Page::Wipe && !M5.Display.asleep);noErase();
  assert(!wentDark);  // the page itself stays lit: a waking press is only the second guard
  // It is dark again once the player has left the page, and not on leaving it.
  step(false,true);released();assert(controls.page==Page::Settings && !M5.Display.asleep);
  const auto left=clockMs;while(clockMs-left<DarkDisplay::WAKE_MS)step();
  assert(M5.Display.asleep);
  // Opened over USB while the light under the launcher keeps the panel from
  // waking (tickDisplayPower): what nobody can see is not confirmed either.
  displayOff();acquisition.state.opticalIdle=false;
  beginWipe();step();buttonA();step();buttonA();step();
  assert(wipeConfirmation.stage()==Stage::Armed && M5.Display.asleep);
  auto start=startHold();holdUntil(start,3500);noErase();
  acquisition.state.opticalIdle=true;released();assert(!M5.Display.asleep && controls.page==Page::Wipe);
  start=startHold();holdUntil(start,3000);assert(wipeComplete);
}
// The press that finds the screen dark wakes it and does nothing else, for as
// long as it is held: not its hold (B opened Analysis, A entered tournament
// mode), nor the button an app hears on the Beyblade X page.
static void wakePressOnly() {
  for(const bool a:{true,false}) {
    displayOff();
    for(unsigned i=0;i<100;++i)step(a,!a);
    assert(!M5.Display.asleep);
    if(controls.page!=Page::Main || tournamentMode)std::cout<<"the "<<(a?"A":"B")<<" press that woke the screen also did its hold\n";
    assert(controls.page==Page::Main && !tournamentMode);
    assert(!gestureA.showsHold(M5.BtnA.isPressed(),1000) && !gestureB.showsHold(M5.BtnB.isPressed(),1000));
    released();assert(controls.page==Page::Main && !tournamentMode);
    assert(inactivity.sinceUse(clockMs)<100);  // It is use all the same: the unit stays awake.
    // The next press is one like any other.
    step(false,true);released();assert(controls.page==Page::Menu);
  }
  displayOff();step(false,true);released();assert(controls.page==Page::Main);  // a tap too
  displayOff();controls.page=Page::BeybladeX;syncNavigation();
  for(unsigned i=0;i<10;++i){step(true);if(BattlePassFeed::toldHeld)std::cout<<"the press that woke the screen was sent to the app\n";assert(!BattlePassFeed::toldHeld);}
  released();assert(!BattlePassFeed::toldHeld && BattlePassFeed::toldPage && controls.page==Page::BeybladeX);
  step(true);assert(BattlePassFeed::toldHeld && M5.BtnA.isPressed());released();assert(!BattlePassFeed::toldHeld);
}
int main() {
  reset();M5.board=m5::board_t::board_M5StickS3;
  step(true,false,false);assert(M5.updates && M5.BtnA.isPressed());
  physicalAndUsb();phoneAfterWipe();pendingUsbPrefix();interruptedHold();busyDoesNotWrite();unseenWarningsDuringLaunch();
  partialFailureBlocksOldRam();bootRecovery();standbyGuard();blockedPowerOff();slowAdvertising();
  wipeOnADarkScreen();wakePressOnly();
  std::cout<<"PASS: actual wipe sketch/loop/USB flow; physical3s, fresh observations, release restart, "
              "busy/late-owner gates, partial-failure old-RAM write exclusion, boot recovery, standby guards and the blocked page's power-off\n";
}
'''


def run(tests, args=(), source=SOURCE):
    """Build the sketch's loop with the fakes above plus `tests` (after COMMON)
    and run it with `args`. Helpers a sketch revision lacks are skipped, so an
    older sketch builds and its tests fail by assertion."""
    source = source.read_text()
    setup = function(source, "setup", static=False)
    boundary = "if(!recoverWipe())return;"
    recovery = setup.index("if(!recoverWipe())")
    for load in ('NvsRecord::open(prefs,"launchlab-mini")', 'loadPowerLog()', 'practiceStore.begin(',
                 'appearanceStore.begin(', 'bestStore.begin(', 'motionStore.begin(',
                 'startMotion()', 'acquisition.begin('):
        if setup.index(load) < recovery:
            raise RuntimeError("Pending wipe recovery must precede normal load/task: " + load)
    names = ["exportCpuPower", "syncNavigation", "navigate", "buttonA", "buttonB", "holdA", "holdB",
             "beginWipe", "cancelWipe", "restartAfterWipe", "commitWipe", "pollWipe", "tickDisplayPower"]
    # The phone's display-off (dark_display.h) and the press that lights the screen again.
    dark = (("displayDark", "bool"), ("readPresses", "void"), ("pageStep", "unsigned"), ("screenOnTop", "uint32_t"), ("tickDarkDisplay", "void"))
    bodies = "\n".join(function(source, name, result=result) for name, result in dark)
    bodies += "\nstatic uint32_t screenOnTop(){return screenOnTop(false,0);}\n"
    bodies += "\n" + "\n".join(function(source, name) for name in names)
    # Wear check helpers called by loop() (0.20.4).
    for name, result in (("wearDetectorReady", "bool"), ("observeWearMount", "void"), ("noteWearTap", "void"), ("logWearPull", "void")):
        if f"static {result} {name}(" in source:
            bodies += "\n" + function(source, name, result=result)
    # Training's launch marking (0.22.0); a sketch without it marks nothing.
    if "static void trainingLaunch(" in source:
        # The power base went with 1.0.1; the sound and the setup came with 1.0.0.
        for name, result in (("trainingBase", "float"), ("trainingSound", "void"), ("trainingSetupChanged", "bool")):
            if f"static {result} {name}(" in source:
                bodies += "\n" + function(source, name, result=result)
        bodies += "\n" + function(source, "trainingLaunch") + "\n" + function(source, "tickTraining")
    else:
        bodies += "\nstatic void trainingLaunch(){}\n"
    power = "static void wipeBlockedPowerOff(" in source
    if power:
        bodies += "\nstatic WipeBlockedPower wipePower;\n" + function(source, "wipeBlockedPowerOff")
    else:
        bodies += "\nstatic void wipeBlockedPowerOff(uint32_t){}\n"
    # The launch event handler loop() and the shutdown flush share.
    if "static bool routeEvent(" in source:
        bodies += "\n" + result_page(source) + function(source, "routeEvent", result="bool")
    hold = re.search(r"static constexpr uint32_t CELEBRATION_HOLD_MS=\d+;", source)
    bodies += "\n" + function(source, "recoverWipe", result="bool")
    bodies += "\n" + function(source, "runUsbCommand") + "\n" + function(source, "pollCommands")
    # Execute the exact earliest standby exclusion; the remaining existing
    # sleep/save behavior has its own full USB/standby production harness.
    off = function(source, "autoPowerOff")
    bodies += off[:off.index("  if(usbAwake.inhibited(now) && !usbIgnored)")] + "normal();}\n"
    bodies += function(source, "loop", static=False)
    bodies += "\nstatic void actualBootBoundary(){" + boundary + "++normalLoads;}\n"
    buttons = ROOT / "tests/fakes/m5_button"
    provenance = json.loads((buttons / "PROVENANCE.json").read_text())
    if provenance["source_commit"] != BUTTON_COMMIT:
        raise RuntimeError("Review the vendored M5Unified button revision before changing its pin")
    for name, expected in BUTTON_FILES.items():
        if hashlib.sha256((buttons / name).read_bytes()).hexdigest() != expected:
            raise RuntimeError("Vendored M5Unified button/license hash mismatch: " + name)
    with tempfile.TemporaryDirectory(prefix="launchlab-wipe-pipeline-") as temp:
        build = Path(temp)
        cpp = build / "test.cpp"
        common = COMMON.replace('@RESET_POWER@', '  wipePower={};\n' if power else '')
        shake = (ROOT / "LaunchLabMini/shake_wake.h").read_text()
        prefix = PREFIX.replace('@REFUSAL_LIMIT@', next(l for l in shake.splitlines() if 'unsigned REFUSAL_LIMIT=' in l))
        prefix = prefix.replace('@PM1_SLEEP@', function(shake, "sleep", result="bool", static=False))
        cpp.write_text(prefix.replace('@CELEBRATION_HOLD@', hold[0] if hold else '') + bodies + common + tests)
        executable = build / "test"
        subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-O1", "-g",
                        "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                        "-I" + str(ROOT / "tests/fakes"), "-I" + str(ROOT / "LaunchLabMini"),
                        "-I" + str(ROOT / "LaunchLabRpm"), "-I" + str(buttons),
                        str(cpp), "-o", str(executable)], check=True)
        subprocess.run([str(executable), *map(str, args)], check=True)


if __name__ == "__main__":
    check_namespaces()
    run(TESTS)

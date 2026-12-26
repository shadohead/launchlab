#!/usr/bin/env python3
"""Run the exact sketch save paths against the complete production ADC owner.

The acquisition owner (acquisition.h), its request() hook and reply-timeout
path, the detector and the stores are real. A host pump runs queued owner
commands as the core-0 task would; IMU quiet, NVS and the clock are fakes. The
fake Preferences fails the run on any write outside a granted checkpoint with
the IMU quiet window held. No device, NVS partition or user data is accessed.
"""
import argparse
import os
import pathlib
import subprocess
import tempfile
from history_log_glue import glue, result_page

parser = argparse.ArgumentParser()
parser.add_argument('firmware', nargs='?', type=pathlib.Path,
                    default=pathlib.Path(__file__).resolve().parents[1])
args = parser.parse_args()
source = (args.firmware / 'LaunchLabMini/LaunchLabMini.ino').read_text()


def body(start):
    cursor = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[cursor] == '{') - (source[cursor] == '}')
        cursor += 1
    return source[start:cursor]


def function(name, result='void'):
    signature = 'static ' + result + ' ' + name + '('
    start = source.index(signature)
    while source.index(';', start) < source.index('{', start):
        start = source.index(signature, start + 1)
    return body(start)


def statement(prefix):
    start = source.index(prefix)
    return source[start:source.index(';', start) + 1]


def block(prefix):
    start = source.index(prefix)
    return source[start:source.index('}', start) + 1]


def shutdown_flush():
    enum = source.index('enum class ShutdownFlush')
    return source[enum:source.index('};', source.index('enum class ShutdownWhy')) + 2] + '\n' + body(source.index('static ShutdownFlush flushForShutdown('))


prefix = r'''
static bool saveAnalysisResult(){return true;}
static bool calibrationWritable=true;
static bool saveCalibration(){return calibrationWritable;}
static bool calibrationNeedsSave(){return !calibrationWritable;}
#include "fake_runtime.h"
#include "sensor_profile.h"
#include "rpm_estimator.h"
#include "sample_ring.h"
#include "history_checkpoint.h"
// Expose the owner's internals only to drive its command loop and samples.
#define private public
#include "acquisition.h"
#undef private
#include "controls.h"
#include "appearance_store.h"
#include "milestone_store.h"
#include "theme_library.h"
#include "practice_store.h"
#include "rpm_estimator_setting.h"
#include "brightness.h"
#include "display_flip_setting.h"
#include "bluetooth_setting.h"
#include "ble_link_fake.h"
#include "battles_setting.h"
#include "training_setting.h"
#include "shake_wake_setting.h"
#include "battery_icon_setting.h"
#include "compass_setting.h"
#include "splash_setting.h"
#include "splash_fake.h"
static BeyCompass::Mode compassMode=BeyCompass::Mode::Right;
#include "min_rpm_setting.h"
#include "display_orientation.h"
#include "sensor_profile_setting.h"
#include "start_mark_reference.h"
#include "mount_orientation_setting.h"
#include "level_indicator.h"
#include "power_status.h"
#include "launch_feedback.h"
#include "settings_save.h"
#include "theme_store.h"
#include "tournament_logo_setting.h"
#include "device_backup.h"
#include <cassert>
#include <iostream>
#include <new>
#define LOOP_HELPER
// The next `failNews` allocations that may fail do.
static unsigned failNews=0;
void *operator new(std::size_t n,const std::nothrow_t &) noexcept {if(failNews){--failNews;return nullptr;}return std::malloc(n);}
void operator delete(void *p) noexcept {std::free(p);}
void operator delete(void *p,std::size_t) noexcept {std::free(p);}
void *operator new(std::size_t n){if(void *p=std::malloc(n))return p;std::abort();}
using Action=StickS3Acquisition::Action;using Snapshot=StickS3Acquisition::Snapshot;using D=AnalogTachometer;
static StickS3Acquisition acquisition;static std::array<uint16_t,4096> storage{};
static ShutdownSaveGuard shutdownSaves;
// Fault injection for the owner's reply path: a reply that never reaches the
// UI (its request times out after 2 s) or a command that is never executed.
static bool dropReplies=false,dropCommands=false;
static void pump() {
  StickS3Acquisition::Command c;
  while(xQueueReceive(acquisition.commands_,&c,0)==pdTRUE) {
    if(dropCommands)continue;
    acquisition.command(c);
    if(dropReplies){StickS3Acquisition::Reply r;xQueueReceive(acquisition.replies_,&r,0);}
  }
}
struct Imu {
  bool veto=false,active=false,failMount=false;unsigned windows=0,vetoes=0,mounts=0;
  MountOrientation::Mode mode=MountOrientation::Mode::Top;
  bool quiet(){if(veto){++vetoes;return false;}++windows;active=true;return true;}
  void endQuiet(){active=false;}
  bool setMount(MountOrientation::Mode m){if(failMount)return false;mode=m;++mounts;return true;}
}imuAcquisition;
static unsigned guardedWrites=0;static bool directWrites=false;
static void writeGuard() {
  assert(directWrites || (imuAcquisition.active && !acquisition.ready_ && (!acquisition.task_ || (acquisition.checkpoint_ && acquisition.suspended_))));
  ++guardedWrites;
}
static uint32_t millis(){return uint32_t(clockUs/1000);}
struct SerialFake {template<class... T>void printf(const char*,T...){}void println(const char*){}}Serial;
// USB output is drained (never Serial.flush(), which discards it): usb_tx.h.
namespace UsbTx {inline unsigned drains=0;inline bool drain(uint32_t){++drains;return true;}}

struct Prefs:Preferences {
  size_t putUChar(const char *key,uint8_t value){return putBytes(key,&value,1);}
  size_t putBool(const char *key,bool value){const uint8_t byte=value;return putBytes(key,&byte,1);}
}prefs;
static uint8_t stored(const char *key){uint8_t value=0;assert(prefs.getBytes(key,&value,1)==1);return value;}
struct {struct {unsigned brightness=0,rotation=0;void setBrightness(unsigned v){brightness=v;}void setRotation(unsigned v){rotation=v;}}Display;}M5;
static Controls::State controls;static SettingsSave settingsSave;
static bool motionPending=false,settingsSaveError=false,restorePreview=false,displayFlipped=false,dirty=false,extPower=false,shakeToWake=ShakeWakeSetting::DEFAULT_ON,
  batteryIcon=BatteryIconSetting::DEFAULT_ON,bluetoothOn=BluetoothSetting::DEFAULT_ON,battlesOn=BattlesSetting::DEFAULT_ON;
static uint8_t battleMatchTo=Battle::MATCH_SHORT;
static Training::Progress trainingProgress;static Training::Setup savedTraining;
[[maybe_unused]] static uint8_t trainingProgressWaits=0,trainingSetupWaits=0;
static uint32_t passConfirmed=0;static constexpr const char *PASS_CONFIRMED_KEY="bp_confirmed";
static bool saveError=false,wipeCheckpointHeld=false,orphanSeen=false;
static uint8_t brightnessPercent=Brightness::DEFAULT_PERCENT;static uint32_t orphanSince=0;
static uint8_t minRpmSteps=MinRpm::DEFAULT_STEPS;
static constexpr uint32_t ORPHAN_CHECKPOINT_MS=1000,HISTORY_COALESCE_MS=10000,HISTORY_SAVE_RETRY_MS=5000;
static uint32_t lastSaveTry=0,saveCount=0,saveErrors=0,maxSaveUs=0,lastAcceptedAt=0,historyPendingSince=0;
static HistoryCheckpoint::Stillness imuStill{true,0}; // launcher set down
static InactivityTimer inactivity;static LaunchFeedback launchFeedback;
static bool tournamentMode=false,historyPage=false,diagnostics=false; // routeEvent: the pages that hide the recap
static PracticeHistory practice;static PracticeStore practiceStore;
static Appearance::Config appearance;static Appearance::Bests personalBests;static Themes::Library themeLibrary;
static AppearanceStore<Appearance::Config> appearanceStore;static AppearanceStore<Appearance::Bests> bestStore;
static RpmEstimator::Mode rpmEstimator=RpmEstimator::DEFAULT_MODE;
static StickS3SensorProfile::Mode sensorProfile=StickS3SensorProfile::DEFAULT_MODE;
static MountOrientation::Mode mountMode=MountOrientation::Mode::Top,liveMount=MountOrientation::Mode::Top;
static StickS3Level level;static StickS3Level::Reading drawnLevel;static uint64_t lastLevelSampleUs=0;
static uint8_t backlightValue(){return (unsigned(brightnessPercent)*255+50)/100;}
static void syncNavigation(){dirty=true;}
// Custom theme requests (USB T): the real receiver and store; free NVS entries are set by the test.
static ThemeStore themeStore;static DeviceBackup::LineReceiver<TournamentLogo::CHARS> themeRx;
static TournamentLogo::Record tournamentLogo;
// Milestone requests (USB U): the real receiver, record and store.
static Milestones::Config milestones;static MilestoneStore milestoneStore;
static DeviceBackup::LineReceiver<(Milestones::Request::BYTES+2)/3*4> milestoneRx;
// Effect set requests (USB U op 3): the same receiver, the real record and store.
static EffectSet::Config effectSet;static AppearanceStore<EffectSet::Config> effectSetStore;
static Appearance::Effect upcomingEffect=Appearance::Effect::Off;
static unsigned freeEntries=158,statsFails=0;static bool nvsAvailable(unsigned &available){if(statsFails){--statsFails;return false;}available=freeEntries;return true;}
static void cancelSettingEdit(){if(controls.page==Controls::Page::Edit)controls.page=Controls::Page::Settings;}
static void prepareMotion(const Snapshot&,bool=true){lastAcceptedAt=millis();if(!historyPendingSince)historyPendingSince=lastAcceptedAt;}static void logLaunchMetrics(const Snapshot&){}
// What the shared launch event handler (routeEvent) reads besides the above.
static struct {void launch(uint32_t,bool,float,uint64_t,uint64_t){}}micListener;
template<class E> static void followAnalysisLaunch(const E &e){micListener.launch(e.launches,e.valid,e.resultRpm,e.burstStartHostUs,e.burstEndHostUs);}  // Analysis closed
static uint32_t lastRevision=0,lastBelowMin=0;static AnalogTachometer::Phase lastPhase=AnalogTachometer::Phase::Paused;static bool lastFault=false;
'''

tests = r'''
static Snapshot snap(){acquisition.publish(true);return acquisition.snapshot();}
// Optical samples through the owner's real process(); the clock only runs
// while the ADC is stopped.
static void optical(unsigned us,int value=1000) {
  if(!acquisition.ready_){clockUs+=us;acquisition.publish(true);return;}
  std::array<adc_digi_output_data_t,256> batch{};
  for(auto &sample:batch)sample.type2={uint16_t(value),acquisition.channel_,0};
  unsigned remaining=us/20;
  while(remaining) {
    const auto n=std::min(remaining,unsigned(batch.size()));clockUs+=n*20;acquisition.lastRead_=clockUs;
    acquisition.process(reinterpret_cast<const uint8_t*>(batch.data()),n*SOC_ADC_DIGI_RESULT_BYTES,clockUs);remaining-=n;
  }
  acquisition.publish(true);
}
// One UI loop pass in loop()'s order for the save paths, then 5 ms of signal.
static void pass(int value=1000) {
  Snapshot event;
  while(acquisition.takeEvent(event))routeEvent(event,millis(),true);
  const uint32_t now=millis();Snapshot s=acquisition.snapshot();
  saveHistory(now,s);s=acquisition.snapshot();
  saveRivals(now,s);
  saveSettings(now,s);s=acquisition.snapshot();
  releaseOrphanCheckpoint(now,s);
  optical(5000,value);
}
static void passes(unsigned ms,int value=1000){for(unsigned t=0;t<ms;t+=5)pass(value);}
static void pull(){for(unsigned turn=0;turn<12;++turn){optical(5000,1100);optical(5000);}}
static void boot() {
  if(acquisition.adc_)acquisition.closeAdc();
  if(acquisition.commands_){vQueueDelete(acquisition.commands_);vQueueDelete(acquisition.replies_);vQueueDelete(acquisition.events_);}
  acquisition.~StickS3Acquisition();new(&acquisition) StickS3Acquisition();
  acquisition.storage_=storage.data();acquisition.ring_=SampleRing(storage.data(),storage.size());
  acquisition.commands_=xQueueCreate(4,sizeof(StickS3Acquisition::Command));
  acquisition.replies_=xQueueCreate(4,sizeof(StickS3Acquisition::Reply));
  acquisition.events_=xQueueCreate(16,sizeof(Snapshot));acquisition.task_=reinterpret_cast<void*>(1);
  StickS3SensorProfile::configure(acquisition.detector_,StickS3SensorProfile::Mode::Standard);
  assert(acquisition.initAdc());ownerPump=pump;acquisition.setRequestHook(quietImuForFlash);
  dropReplies=dropCommands=false;imuAcquisition={};controls={};settingsSave={};
  motionPending=settingsSaveError=restorePreview=displayFlipped=dirty=extPower=saveError=wipeCheckpointHeld=orphanSeen=false;shakeToWake=ShakeWakeSetting::DEFAULT_ON;
  compassMode=BeyCompass::Mode::Right;splashMode=Splash::Mode::Off;splashStore={};
  batteryIcon=BatteryIconSetting::DEFAULT_ON;bluetoothOn=BluetoothSetting::DEFAULT_ON;battlesOn=BattlesSetting::DEFAULT_ON;battleMatchTo=Battle::MATCH_SHORT;minRpmSteps=MinRpm::DEFAULT_STEPS;
  rivals={};loggedRivals=0;trainingProgress={};savedTraining={};
  brightnessPercent=Brightness::DEFAULT_PERCENT;orphanSince=lastSaveTry=saveCount=saveErrors=maxSaveUs=lastAcceptedAt=historyPendingSince=0;
  inactivity={};launchFeedback={};practice={};appearance={};personalBests={};
  rpmEstimator=RpmEstimator::DEFAULT_MODE;sensorProfile=StickS3SensorProfile::DEFAULT_MODE;
  mountMode=liveMount=MountOrientation::Mode::Top;level={};drawnLevel={};lastLevelSampleUs=0;
  Preferences::data.clear();Preferences::zeroLengthKeys.clear();Preferences::failWrite=Preferences::shortRead=false;
  Preferences::beforeWrite=writeGuard;guardedWrites=0;directWrites=false;
  practiceStore=PracticeStore{};appearanceStore={};bestStore={};startMarks={};startMarksDirty=false;
  assert(prefs.begin("launchlab-mini",false) && practiceStore.begin(practice));
  assert(appearanceStore.begin(appearance,"ll-appearance","cfg0","cfg1") && bestStore.begin(personalBests,"ll-bests","best0","best1"));
  optical(1200000);assert(snap().phase==D::Phase::Ready && snap().opticalIdle);
}
static void apply(unsigned row,uint8_t value){controls.page=Controls::Page::Edit;controls.setting=row;controls.draft=value;commitSetting();}
static bool running(){const auto s=snap();return s.ready && !s.suspended && !acquisition.checkpoint_ && acquisition.adc_->active;}

static void freshEdgeAtApply() {
  boot();
  // Five presses, each jiggling the launcher across a mark just before Apply.
  for(uint8_t i=0;i<5;++i) {
    optical(2000,1100);assert(!snap().opticalIdle);
    apply(2,uint8_t(50+10*i));
    assert(controls.page==Controls::Page::Settings && !settingsSaveError && brightnessPercent==50+10*i);
    assert(settingsSave.pending()==SettingsSave::Brightness && imuAcquisition.windows==i && running());
    // The record follows within a second of ordinary loop passes; no second press.
    passes(1000);assert(!settingsSave.pending() && stored("bright_pct")==50+10*i && imuAcquisition.windows==i+1u && running());
  }
  std::cout<<"PASS: Apply right after a fresh optical edge (the press jiggling the launcher) is taken at once and saved on the next quiet pass\n";
}

// Shake to wake (0.20.2) is a setting: Apply takes it at once, its own key is
// written in the next checkpoint and, like every setting, it never waits for
// the optional-record reserve (the reserve exists so settings still fit).
static void shakeWakeSave() {
  using S=Controls::Setting;
  boot();freeEntries=0;apply(unsigned(S::ShakeWake),0);
  assert(!shakeToWake && SettingsSave::item(unsigned(S::ShakeWake))==SettingsSave::ShakeWake);
  passes(1000);assert(!settingsSave.pending() && stored(ShakeWakeSetting::KEY)==0 && running());
  apply(unsigned(S::ShakeWake),1);passes(1000);assert(shakeToWake && !settingsSave.pending() && stored(ShakeWakeSetting::KEY)==1);
  freeEntries=158;
  std::cout<<"PASS: Shake to wake applies at once and saves its own key in the next checkpoint, never held back by the NVS reserve\n";
  boot();freeEntries=0;apply(unsigned(S::Bluetooth),1);
  assert(bluetoothOn && SettingsSave::item(unsigned(S::Bluetooth))==SettingsSave::Bluetooth);
  passes(1000);assert(!settingsSave.pending() && stored(BluetoothSetting::KEY)==1 && running());
  apply(unsigned(S::Bluetooth),0);passes(1000);assert(!bluetoothOn && !settingsSave.pending() && stored(BluetoothSetting::KEY)==0);
  freeEntries=158;
  std::cout<<"PASS: Bluetooth applies at once and saves its own key in the next checkpoint, never held back by the NVS reserve\n";
}
// Battery icon (0.20.8) the same way: Apply shows or hides the corner battery
// at once and its own key follows in the next checkpoint.
static void compassSave() {
  boot();apply(unsigned(Controls::Setting::Compass),1);
  assert(compassMode==BeyCompass::Mode::Left && SettingsSave::item(unsigned(Controls::Setting::Compass))==SettingsSave::Compass);
  passes(1000);assert(!settingsSave.pending() && stored(CompassSetting::KEY)==1 && running());
  apply(unsigned(Controls::Setting::Compass),2);passes(1000);
  assert(!settingsSave.pending() && stored(CompassSetting::KEY)==2 && running());
}
// Splash screen (1.1.0): one byte, never held back by the NVS reserve.
static void splashSave() {
  constexpr unsigned ROW=unsigned(Controls::Setting::Splash);
  boot();freeEntries=0;apply(ROW,1);
  assert(splashMode==Splash::Mode::LaunchLab && SettingsSave::item(ROW)==SettingsSave::Splash);
  passes(1000);assert(!settingsSave.pending() && stored(SplashSetting::KEY)==1 && running());
  apply(ROW,2);assert(settingsSaveError && splashMode==Splash::Mode::LaunchLab && !settingsSave.pending());  // no picture
  splashStore.has=true;apply(ROW,2);passes(1000);
  assert(!settingsSave.pending() && stored(SplashSetting::KEY)==2 && running());
  apply(ROW,0);passes(1000);assert(splashMode==Splash::Mode::Off && stored(SplashSetting::KEY)==0);
  freeEntries=158;
  std::cout<<"PASS: Splash screen applies at once and saves its own key in the next checkpoint, never held back by the NVS reserve; Custom needs a picture\n";
}
static void batteryIconSave() {
  using S=Controls::Setting;
  boot();freeEntries=0;apply(unsigned(S::BatteryIcon),0);
  assert(!batteryIcon && SettingsSave::item(unsigned(S::BatteryIcon))==SettingsSave::BatteryIcon);
  passes(1000);assert(!settingsSave.pending() && stored(BatteryIconSetting::KEY)==0 && running());
  apply(unsigned(S::BatteryIcon),1);passes(1000);assert(batteryIcon && !settingsSave.pending() && stored(BatteryIconSetting::KEY)==1);
  // Wipe all and About save nothing.
  assert(!SettingsSave::item(unsigned(S::WipeAll)) && !SettingsSave::item(unsigned(S::About)));
  freeEntries=158;
  std::cout<<"PASS: Battery icon applies at once and saves its own key in the next checkpoint, never held back by the NVS reserve\n";
}
// Min RPM (0.21.0): Apply takes the new floor at once and its own key follows
// in the next checkpoint; an out-of-range value is refused and saves nothing.
static void minRpmSave() {
  using S=Controls::Setting;
  boot();freeEntries=0;apply(unsigned(S::MinRpm),12);
  assert(minRpmSteps==12 && SettingsSave::item(unsigned(S::MinRpm))==SettingsSave::MinRpm && SettingsSave::MinRpm>0xffff);
  passes(1000);assert(!settingsSave.pending() && stored(MinRpmSetting::KEY)==12 && running());
  apply(unsigned(S::MinRpm),MinRpm::MAX_STEPS+1);assert(settingsSaveError && minRpmSteps==12 && !settingsSave.pending());
  freeEntries=158;
  std::cout<<"PASS: Min RPM applies at once and saves its own key in the next checkpoint, never held back by the NVS reserve\n";
}

static void imuVeto() {
  boot();imuAcquisition.veto=true;apply(0,7);
  assert(controls.page==Controls::Page::Settings && inactivity.minutes()==7 && settingsSave.pending()==SettingsSave::Sleep && running());
  // Apply's own attempt, then one per second over 600 UI passes, not one per pass.
  passes(3000);assert(imuAcquisition.vetoes==3 && settingsSave.refusals()==3 && settingsSave.pending() && !guardedWrites);
  imuAcquisition.veto=false;passes(1000);assert(!settingsSave.pending() && stored("sleep_min")==7 && running());
  std::cout<<"PASS: a vetoed IMU barrier leaves the setting pending with one retry per second, never a write without the quiet window\n";
}

static void applyDuringPull() {
  boot();optical(5000,1100);optical(5000);optical(5000,1100);optical(5000);
  for(unsigned turn=0;turn<4;++turn){optical(5000,1100);optical(5000);}
  assert(snap().phase==D::Phase::Launch);
  const auto other=RpmEstimator::next(RpmEstimator::DEFAULT_MODE);apply(1,uint8_t(other));
  assert(rpmEstimator==other && snap().estimator==RpmEstimator::DEFAULT_MODE && !imuAcquisition.windows);
  for(unsigned turn=0;turn<6;++turn){pass(1100);pass(1000);}
  assert(snap().phase==D::Phase::Launch && !guardedWrites && !imuAcquisition.windows);
  passes(1700);
  // The pull is measured intact with the metric it started under; the
  // switch and its new session follow in the first quiet checkpoint.
  assert(practice.size()==1 && std::fabs(practice.recent()->rpm-6000)<3 && !settingsSave.pending());
  assert(snap().estimator==other && running());
  RpmEstimator::Mode saved;assert(RpmEstimatorSetting::load(prefs,saved) && saved==other);
  std::cout<<"PASS: Apply during a pull never interrupts it; the metric switches and saves in the first checkpoint after\n";
}

static void lostReplies() {
  // A Begin the owner executed but whose reply was lost: the UI saw a refusal
  // and the ADC stayed stopped. It is released within a second and the next
  // pull is measured.
  boot();dropReplies=true;apply(3,1);dropReplies=false;
  // The immediate attempt timed out after 2 s; the owner holds the checkpoint.
  assert(acquisition.checkpoint_ && snap().suspended && !snap().resting && !imuAcquisition.active && settingsSave.pending());
  passes(1100);assert(running() && !acquisition.checkpoint_);
  passes(1100);bool flipped=false;assert(!settingsSave.pending() && DisplayFlipSetting::load(prefs,flipped) && flipped);
  pull();passes(1700);assert(practice.size()==1 && std::fabs(practice.recent()->rpm-6000)<3);
  // An End that never reached the owner leaves it stopped the same way.
  boot();const auto s=snap();assert(acquisition.request(Action::IdleCheckpointBegin,s.launches));
  dropCommands=true;assert(!acquisition.request(Action::CheckpointEnd));dropCommands=false;
  assert(snap().suspended && !imuAcquisition.active);
  passes(1100);assert(running());pull();passes(1700);assert(practice.size()==1);
  // A resting owner is not an orphan and stays paused.
  boot();assert(acquisition.request(Action::IdlePause,0) && snap().resting);passes(3000);assert(snap().resting);
  std::cout<<"PASS: a checkpoint left held by a lost Begin reply or a lost End is released within a second and the next pull is measured; resting is untouched\n";
}

static void usbDeviceSettings() {
  boot();const long pin=1;bool changed=true;bool nextExtPower=true;
  directWrites=false;
  '''+statement('if(acquisition.request(Action::Pin,uint8_t(pin)))')+r'''
  '''+block('if(changed){extPower=nextExtPower;')+r'''
  assert(!guardedWrites && settingsSave.pending()==(SettingsSave::Pin|SettingsSave::ExtPower));
  optical(1200000);pass();
  assert(!settingsSave.pending() && stored("ao_pin")==1 && stored("ext5v")==1 && guardedWrites==2 && running());
  std::cout<<"PASS: USB GPIO and 5 V choices are written inside a checkpoint, never beside a running ADC\n";
}

static void shutdownFlush() {
  boot();acquisition.closeAdc();acquisition.task_=nullptr;
  settingsSave.mark(SettingsSave::Brightness);imuAcquisition.veto=true;
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::Sleep)==ShutdownFlush::Busy && !guardedWrites);
  imuAcquisition.veto=false;
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && guardedWrites && !settingsSave.pending());
  boot();calibrationWritable=false;settingsSave.mark(SettingsSave::AnalysisResult);
  passes(1700);assert(settingsSave.failed() && settingsSave.pending()==SettingsSave::AnalysisResult);
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::SaveFailed && running());
  calibrationWritable=true;passes(SettingsSave::FAILED_RETRY_MS+100);
  assert(!settingsSave.pending() && running());

  // Pending settings are written in the shutdown checkpoint, and the live
  // metric and IMU frame switch there too: a power-off cancelled afterwards
  // (USB attached, sleep refused) resumes with live state matching the records.
  boot();imuAcquisition.veto=true;apply(2,70);apply(unsigned(Controls::Setting::Mount),uint8_t(MountOrientation::Mode::Sidecar));
  const auto other=RpmEstimator::next(RpmEstimator::DEFAULT_MODE);apply(1,uint8_t(other));
  assert(settingsSave.pending()==(SettingsSave::Brightness|SettingsSave::Mount|SettingsSave::Rpm));imuAcquisition.veto=false;
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready);
  assert(!settingsSave.pending() && stored("bright_pct")==70 && liveMount==MountOrientation::Mode::Sidecar && imuAcquisition.mode==liveMount);
  MountOrientation::Mode mount;assert(MountOrientationSetting::load(prefs,mount) && mount==MountOrientation::Mode::Sidecar);
  RpmEstimator::Mode metric;assert(RpmEstimatorSetting::load(prefs,metric) && metric==other);
  assert(acquisition.request(Action::CheckpointEnd) && running() && snap().estimator==other);
  boot();imuAcquisition.veto=true;apply(2,70);imuAcquisition.veto=false;Preferences::failWrite=true;
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && settingsSave.failed());
  Preferences::failWrite=false;assert(acquisition.request(Action::CheckpointEnd));
  passes(SettingsSave::FAILED_RETRY_MS+10);assert(!settingsSave.pending() && stored("bright_pct")==70);
  std::cout<<"PASS: shutdown writes pending settings in its own checkpoint; a settings write failure never blocks power-off\n";
}

static void startMarkSaves() {
  // The start-mark reference (0.20.1) is written in the shutdown checkpoint,
  // its first save keeping the optional-record reserve, and a sensor profile
  // change removes it in the same checkpoint as the setting: the fake
  // Preferences fails any write outside one.
  auto pulls=[](std::initializer_list<float> marks){
    for(float m:marks){Snapshot e;e.valid=true;e.startMark=m;e.sensorProfile=sensorProfile;noteStartMark(e);}};
  boot();pulls({1000,1010,990});assert(startMarksDirty);
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && !startMarksDirty && prefs.isKey("start_marks"));
  StartMarkReference::Image image;assert(prefs.getBytes("start_marks",image,sizeof(image))==sizeof(image));
  StartMarkReference::Reference back;assert(back.decode(image,sizeof(image)) && back.count==3 && back.floor(80)==400);
  assert(acquisition.request(Action::CheckpointEnd));
  // Refused once at the next power-off: tried again there.
  pulls({700});Preferences::failWrites=1;
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && !startMarksDirty && !Preferences::failWrites);
  assert(prefs.getBytes("start_marks",image,sizeof(image))==sizeof(image) && back.decode(image,sizeof(image)) && back.count==4);
  assert(acquisition.request(Action::CheckpointEnd));
  // A sensor profile change removes it, with the setting.
  apply(unsigned(Controls::Setting::Sensor),uint8_t(StickS3SensorProfile::Mode::Tcrt));
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && !prefs.isKey("start_marks"));
  assert(startMarks.count==0 && startMarks.profile==uint8_t(StickS3SensorProfile::Mode::Tcrt));
  assert(acquisition.request(Action::CheckpointEnd));
  // Without the reserve a first save is refused and kept for the next power-off; power-off goes ahead.
  boot();pulls({1000,1010,990});freeEntries=NvsBudget::blobEntries(PracticeHistory::IMAGE_BYTES)+NvsBudget::RESERVE_ENTRIES;
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && startMarksDirty && !prefs.isKey("start_marks"));
  freeEntries=158;assert(acquisition.request(Action::CheckpointEnd));
  std::cout<<"PASS: the start-mark reference saves in the shutdown checkpoint within the NVS reserve, and a profile change removes it\n";
}

// One framed request through the receiver, as the USB loop feeds it.
static void themeRequest(Themes::Request::Op op,uint8_t argument,const Palette::Custom *theme=nullptr) {
  Themes::Request q;q.op=op;q.argument=argument;if(theme)q.theme=*theme;
  uint8_t bytes[Themes::Request::BYTES];q.encode(bytes);std::string line;
  DeviceBackup::base64Lines(bytes,sizeof(bytes),96,[&](const char *text){line+=text;});
  themeRx.start(millis());auto event=DeviceBackup::TransferEvent::None;
  for(char c:line+"\n.\n")event=themeRx.feed(c,millis());
  assert(event==DeviceBackup::TransferEvent::Complete);
  finishThemeRequest(snap());
}
// A copy of `theme` renamed; the name stays NUL padded, as a valid slot requires.
static Palette::Custom renamed(Palette::Custom theme,const char *name) {
  std::memset(theme.name,0,sizeof(theme.name));std::strcpy(theme.name,name);return theme;
}
static void logoRequests() {
  using namespace TournamentLogo;
  auto send=[](bool put,bool corrupt=false,uint8_t ink=128){
    Record r;std::memcpy(r.data,"LLI1",4);r.data[4]=put;r.data[8]=put?ink:0;
    uint32_t hash=2166136261u;
    for(unsigned i=0;i<BYTES-4;++i)hash=(hash^r.data[i])*16777619u;
    for(unsigned i=0;i<4;++i)r.data[BYTES-4+i]=uint8_t(hash>>(8*i));
    if(corrupt)r.data[8]^=1;
    std::string encoded;DeviceBackup::base64Lines(r.data,sizeof(r.data),96,[&](const char *line){encoded+=line;encoded+='\n';});
    themeRx.start(millis());
    for(char c:encoded+".\n")themeRx.feed(c,millis());
    assert(themeRx.received()==400 && !themeRx.active());finishLogoRequest(snap());
  };
  boot();freeEntries=158;
  tournamentMode=true;send(true);tournamentMode=false;
  send(true,true);freeEntries=99;send(true);freeEntries=158;
  imuAcquisition.veto=true;send(true);imuAcquisition.veto=false;
  assert(!prefs.isKey(KEY) && !tournamentLogo.present() && !guardedWrites);
  send(true);Record loaded;
  assert(running() && tournamentLogo.present() && loaded.load(prefs) && loaded.data[8]==128);
  send(false,true);assert(tournamentLogo.present() && loaded.load(prefs));
  Preferences::failWrite=true;send(false);Preferences::failWrite=false;
  assert(running() && tournamentLogo.present() && loaded.load(prefs));
  send(false);assert(running() && !tournamentLogo.present() && !loaded.load(prefs) && !prefs.isKey(KEY));
  // A logo NVS took that did not read back: reported failed, and the stick
  // shows what the next start will load, not the logo before it.
  send(true);Record before=tournamentLogo;
  Preferences::failReadPrefix=std::string("launchlab-mini")+KEY;Preferences::failReads=1;
  send(true,false,64);
  assert(!Preferences::failReads);Preferences::failReadPrefix.clear();
  assert(loaded.load(prefs) && loaded.data[8]==64 && before.data[8]==128);
  if(std::memcmp(loaded.data,tournamentLogo.data,BYTES))std::cerr<<"after a failed readback the stick shows logo "<<unsigned(tournamentLogo.data[8])<<" and loads "<<unsigned(loaded.data[8])<<" at the next start\n";
  assert(running() && !std::memcmp(loaded.data,tournamentLogo.data,BYTES));
  std::cout<<"PASS: Tournament logo requests write inside a checkpoint only; a refused one leaves the logo, and what is shown is what storage holds\n";
}
static void themeRequests() {
  using Op=Themes::Request::Op;
  boot();themeStore=ThemeStore{};themeLibrary={};freeEntries=158;assert(themeStore.begin(themeLibrary)==ThemeStore::Status::Empty);
  Palette::Custom navy;std::strcpy(navy.name,"HIL Navy");
  const uint16_t roles[]={0x0006,0xffff,0x5aeb,0x2d7f,0xfea0,0xfda0,0x07e0,0xf800};std::memcpy(navy.role,roles,sizeof(roles));
  // An upload is written in its own checkpoint with the IMU quiet, then the ADC runs again.
  themeRequest(Op::Put,1,&navy);
  assert(themeLibrary.state(1)==Themes::SlotState::Valid && guardedWrites==1 && running() && controls.customThemes==0b10);
  {Themes::Library stored;ThemeStore reader;assert(reader.begin(stored)==ThemeStore::Status::Loaded && stored==themeLibrary);}
  // Busy (a pull, a vetoed IMU barrier) or short of NVS: refused, nothing written.
  // "Other" is a valid theme, so each refusal below is for its stated reason.
  const auto other=renamed(navy,"Other");assert(other.valid());
  optical(5000,1100);optical(5000);optical(5000,1100);optical(5000);
  for(unsigned turn=0;turn<4;++turn){optical(5000,1100);optical(5000);}
  assert(snap().phase==D::Phase::Launch);themeRequest(Op::Put,2,&other);
  assert(themeLibrary.state(2)==Themes::SlotState::Empty && guardedWrites==1);
  passes(1700);assert(practice.size()==1 && running());
  imuAcquisition.veto=true;themeRequest(Op::Put,2,&other);imuAcquisition.veto=false;
  assert(themeLibrary.state(2)==Themes::SlotState::Empty && guardedWrites==1 && running());
  freeEntries=ThemeStore::NEEDED_ENTRIES-1;themeRequest(Op::Put,2,&other);freeEntries=158;
  assert(themeLibrary.state(2)==Themes::SlotState::Empty && guardedWrites==1);
  // A malformed name is refused before any checkpoint.
  const auto unnamed=renamed(navy," Lead");const unsigned windows=imuAcquisition.windows;
  themeRequest(Op::Put,2,&unnamed);assert(themeLibrary.state(2)==Themes::SlotState::Empty && imuAcquisition.windows==windows && guardedWrites==1);
  // Colors are not: nearly invisible text on a white background is written like any theme.
  auto light=renamed(navy,"Light");light.role[Palette::Background]=0xffff;light.role[Palette::Text]=0xef7d;
  themeRequest(Op::Put,2,&light);assert(themeLibrary.state(2)==Themes::SlotState::Valid && guardedWrites>1 && !directWrites && running());
  {Themes::Library stored;ThemeStore reader;assert(reader.begin(stored)==ThemeStore::Status::Loaded && stored.state(2)==Themes::SlotState::Valid);}
  themeRequest(Op::Delete,2);assert(themeLibrary.state(2)==Themes::SlotState::Empty && running());
  // Select saves the appearance record like Apply; Settings Apply refuses a missing theme.
  themeRequest(Op::Select,Appearance::THEMES+1);passes(100);
  assert(appearance.theme==Themes::slotTheme(1) && !settingsSave.pending() && running());
  {Appearance::Config saved;AppearanceStore<Appearance::Config> reader;assert(reader.begin(saved,"ll-appearance","cfg0","cfg1") && saved.theme==Themes::slotTheme(1));}
  apply(5,uint8_t(Appearance::THEMES+3));assert(settingsSaveError && appearance.theme==Themes::slotTheme(1));
  controls.page=Controls::Page::Main;
  // Deleting the selected theme returns to the default, saved too.
  themeRequest(Op::Delete,1);passes(100);
  assert(themeLibrary.empty() && appearance.theme==Themes::FALLBACK && !settingsSave.pending() && running());
  {Appearance::Config saved;AppearanceStore<Appearance::Config> reader;assert(reader.begin(saved,"ll-appearance","cfg0","cfg1") && saved.theme==Themes::FALLBACK);}
  // An unreadable record is kept until Clear, which may replace it.
  themeRequest(Op::Put,0,&navy);Preferences::data["ll-appearancethemes"][9]^=1;
  themeStore=ThemeStore{};assert(themeStore.begin(themeLibrary)==ThemeStore::Status::Unreadable && themeLibrary.empty());
  const auto retained=Preferences::data["ll-appearancethemes"];
  themeRequest(Op::Put,0,&navy);assert(themeLibrary.empty() && Preferences::data["ll-appearancethemes"]==retained);
  themeRequest(Op::Clear,0);assert(!Preferences::data.count("ll-appearancethemes") && themeStore.status()==ThemeStore::Status::Empty);
  themeRequest(Op::Put,0,&navy);assert(themeLibrary.state(0)==Themes::SlotState::Valid && running());
  std::cout<<"PASS: theme uploads, deletes and clears write inside a checkpoint only; busy, short of NVS, misnamed or unreadable requests write nothing, any colors are written; select and fallback save like Apply\n";
}

// One framed milestone request through the receiver, as the USB loop feeds it.
static void milestoneBytes(const uint8_t *bytes) {
  std::string line;DeviceBackup::base64Lines(bytes,Milestones::Request::BYTES,96,[&](const char *text){line+=text;});
  milestoneRx.start(millis());auto event=DeviceBackup::TransferEvent::None;
  for(char c:line+"\n.\n")event=milestoneRx.feed(c,millis());
  assert(event==DeviceBackup::TransferEvent::Complete);
  finishMilestoneRequest(snap());
}
static void milestoneRequest(Milestones::Request::Op op,const Milestones::Config *table=nullptr) {
  uint8_t bytes[Milestones::Request::BYTES];Milestones::Request::encode(op,table,bytes);milestoneBytes(bytes);
}
// The table as a fresh boot reads it, from whichever record holds it.
static bool storedTable(Milestones::Config &out){MilestoneStore reader;return reader.begin(out) && !reader.damaged();}
static bool has(const char *key){return Preferences::data.count("ll-appearance"+std::string(key))!=0;}
// NVS entries the milestone table records hold (0.17's keys and 0.15's).
// 0.17 holds at most 26 here, its two slots and 0.15's record; a full
// history leaves about 100 free entries and its table save needs 95, so an
// 0.18 that held more broke saves on a unit rolled back to 0.17. Every
// table slot stays 8 entries, so a rolled-back unit has 0.17's room.
static unsigned tableEntries() {
  unsigned n=0;
  for(const char *k:{Milestones::KEY0,Milestones::KEY1,Milestones::V1_KEY0,Milestones::V1_KEY1}) {
    const auto at=Preferences::data.find("ll-appearance"+std::string(k));
    if(at!=Preferences::data.end())n+=NvsBudget::blobEntries(unsigned(at->second.size()));
  }
  return n;
}
static constexpr unsigned V017_TABLE_ENTRIES=2*NvsBudget::blobEntries(Milestones::Config::V2_IMAGE_BYTES)+2*NvsBudget::blobEntries(Milestones::Config::V1_IMAGE_BYTES);
static size_t slotBytes(const char *key){const auto at=Preferences::data.find("ll-appearance"+std::string(key));return at==Preferences::data.end()?0:at->second.size();}
static void milestoneRequests() {
  using Op=Milestones::Request::Op;using Milestones::Row;using Appearance::Effect;
  boot();milestones={};milestoneStore={};freeEntries=158;milestoneStore.begin(milestones);assert(milestoneStore.ready() && !milestoneStore.damaged());
  Milestones::Config table;const Row rows[]={{8000,Effect::Orbit},{10500,Effect::Lightning},{13000,Effect::Slash}};
  assert(table.set(Milestones::Mode::Milestones,rows,3)==Milestones::Problem::None);
  // A table is written in its own checkpoint with the IMU quiet, then the ADC runs again.
  milestoneRequest(Op::Set,&table);
  assert(milestones.same(table) && guardedWrites==1 && running());
  {Milestones::Config stored;assert(storedTable(stored) && stored.same(table) && stored.revision==milestones.revision);}
  // The same table again writes nothing.
  milestoneRequest(Op::Set,&table);assert(guardedWrites==1);
  // Busy (a pull, a vetoed IMU barrier) or short of NVS: refused, nothing written.
  Milestones::Config other;assert(other.select(Milestones::Mode::Both));
  for(unsigned turn=0;turn<6;++turn){optical(5000,1100);optical(5000);}
  assert(snap().phase==D::Phase::Launch);milestoneRequest(Op::Set,&other);
  assert(milestones.same(table) && guardedWrites==1);
  passes(1700);assert(running());
  imuAcquisition.veto=true;milestoneRequest(Op::Set,&other);imuAcquisition.veto=false;
  assert(milestones.same(table) && guardedWrites==1 && running());
  // Slot 0 is still empty: filling it keeps the NVS reserve beyond 0.17's figure.
  assert(milestoneStore.neededEntries(other)==95+NvsBudget::RESERVE_ENTRIES);
  freeEntries=milestoneStore.neededEntries(other)-1;milestoneRequest(Op::Set,&other);freeEntries=158;
  assert(milestones.same(table) && guardedWrites==1);
  // Invalid tables are refused before any checkpoint, whatever the checksum.
  const unsigned windows=imuAcquisition.windows;
  auto invalid=[&](void (*damage)(uint8_t *)) {
    uint8_t bytes[Milestones::Request::BYTES];Milestones::Request::encode(Op::Set,&other,bytes);damage(bytes);
    Appearance::put32(bytes+Milestones::Request::BYTES-4,Appearance::hash(bytes,Milestones::Request::BYTES-4));milestoneBytes(bytes);
    assert(milestones.same(table) && guardedWrites==1 && imuAcquisition.windows==windows);
  };
  invalid([](uint8_t *b){b[8+4+18]=b[8+4];b[8+4+19]=b[8+4+1];});    // two rows at the same RPM
  invalid([](uint8_t *b){b[8+4]=0xe7;b[8+5]=0x03;});                 // 999 RPM
  invalid([](uint8_t *b){b[8+4+2]|=1u<<unsigned(Effect::Random);});  // not a drawn effect in the pool
  invalid([](uint8_t *b){std::memset(b+8+4+2,0,16);});               // an empty pool
  invalid([](uint8_t *b){b[8+4+2+15]|=0x80;});                       // bit 127: no such effect
  invalid([](uint8_t *b){b[8]=3;});                                  // no such mode
  invalid([](uint8_t *b){b[8+1]=0;});                                // no rows
  {uint8_t bytes[Milestones::Request::BYTES];Milestones::Request::encode(Op::Set,&other,bytes);bytes[20]^=1;milestoneBytes(bytes);
   assert(milestones.same(table) && guardedWrites==1 && imuAcquisition.windows==windows);}
  // Reset returns to the defaults, saved.
  milestoneRequest(Op::Reset);passes(100);
  assert(milestones.isDefault() && guardedWrites==2 && running());
  {Milestones::Config stored;assert(storedTable(stored) && stored.isDefault());}
  // A damaged record shows the defaults; a request replaces it, even with the defaults.
  assert(slotBytes(Milestones::KEY0)==Milestones::Config::V2_IMAGE_BYTES && slotBytes(Milestones::KEY1)==Milestones::Config::V2_IMAGE_BYTES);
  Preferences::data["ll-appearancempool0"][9]^=1;Preferences::data["ll-appearancempool1"][9]^=1;
  milestones={};milestoneStore={};assert(!milestoneStore.begin(milestones) && milestoneStore.damaged());
  assert(milestones.isDefault() && !std::strcmp(milestoneStoreName(),"damaged"));
  milestoneRequest(Op::Reset);
  assert(!milestoneStore.damaged() && guardedWrites==3 && !std::strcmp(milestoneStoreName(),"ok"));
  {Milestones::Config stored;assert(storedTable(stored) && stored.isDefault());}
  // A 128-bit pool (0.18's effects past value 63) goes through the same path:
  // the packed record in one slot, what 0.16 shows in the other (two writes).
  {Milestones::Config wide;const Row rows[]={{9000,EffectSet::flag(Effect::Volley)|EffectSet::flag(Effect::Starfall)|EffectSet::flag(Effect::Sharkfin)}};
   assert(wide.set(Milestones::Mode::Both,rows,1)==Milestones::Problem::None && !wide.fitsV2());
   milestoneRequest(Op::Set,&wide);assert(milestones.same(wide) && guardedWrites==5);
   assert((slotBytes(Milestones::KEY0)==Milestones::Config::PACKED_IMAGE_BYTES)!=(slotBytes(Milestones::KEY1)==Milestones::Config::PACKED_IMAGE_BYTES));
   assert(tableEntries()==2*MilestoneStore::SLOT_ENTRIES);
   Milestones::Config stored;assert(storedTable(stored) && stored.same(wide));}
  // 0.16's and 0.17's v2 request (its editor) still sets a table.
  {Milestones::Config narrow;const Row rows[]={{9500,EffectSet::flag(Effect::Tidal)|EffectSet::flag(Effect::Ravage)}};
   assert(narrow.set(Milestones::Mode::Milestones,rows,1)==Milestones::Problem::None);
   uint8_t bytes[Milestones::Request::V2_BYTES];Milestones::Request::encode(Op::Set,&narrow,bytes,2);
   std::string line;DeviceBackup::base64Lines(bytes,sizeof(bytes),96,[&](const char *text){line+=text;});
   milestoneRx.start(millis());DeviceBackup::TransferEvent event=DeviceBackup::TransferEvent::None;
   for(char c:line+"\n.\n")event=milestoneRx.feed(c,millis());
   assert(event==DeviceBackup::TransferEvent::Complete);finishMilestoneRequest(snap());
   // 0.17's effects: 0.16 reads neither slot's table, so this is two writes as well.
   assert(milestones.same(narrow) && guardedWrites==7 && slotBytes(Milestones::KEY0)==Milestones::Config::V2_IMAGE_BYTES &&
          slotBytes(Milestones::KEY1)==Milestones::Config::V2_IMAGE_BYTES);
   Milestones::Config stored;assert(storedTable(stored) && stored.same(narrow));}
  // Filling two empty slots needs room for both; otherwise 0.17's figure.
  {Milestones::Config wide;const Row rows[]={{9000,Effect::Blink}};assert(wide.set(Milestones::Mode::Both,rows,1)==Milestones::Problem::None);
   assert(milestoneStore.neededEntries(wide)==95);
   Preferences::data.erase("ll-appearancempool0");Preferences::data.erase("ll-appearancempool1");
   milestones={};milestoneStore={};assert(!milestoneStore.begin(milestones) && !milestoneStore.damaged());
   const unsigned needed=milestoneStore.neededEntries(wide),history=NvsBudget::blobEntries(PracticeHistory::IMAGE_BYTES);
   assert(needed==2*MilestoneStore::SLOT_ENTRIES+history+NvsBudget::RESERVE_ENTRIES && milestoneStore.neededEntries(Milestones::Config())==needed-MilestoneStore::SLOT_ENTRIES);
   const unsigned writes=guardedWrites;freeEntries=needed-1;milestoneRequest(Op::Set,&wide);
   assert(!milestones.same(wide) && guardedWrites==writes);
   freeEntries=needed;milestoneRequest(Op::Set,&wide);freeEntries=158;
   assert(milestones.same(wide) && guardedWrites==writes+2 && tableEntries()==2*MilestoneStore::SLOT_ENTRIES);}
  // A damaged slot of another length (a pre-release 0.18 record, 11 entries)
  // is written over like any other: the save frees what it replaces.
  {std::vector<unsigned char> junk(Milestones::Config::IMAGE_BYTES,0x5a);
   Preferences::data["ll-appearancempool0"]=junk;Preferences::data["ll-appearancempool1"]=junk;
   milestones={};milestoneStore={};assert(!milestoneStore.begin(milestones) && milestoneStore.damaged());
   Milestones::Config narrow;const Row rows[]={{9000,Effect::Orbit},{12000,Effect::Slash}};assert(narrow.set(Milestones::Mode::Both,rows,2)==Milestones::Problem::None);
   assert(milestoneStore.neededEntries(narrow)==95);
   milestoneRequest(Op::Set,&narrow);
   assert(milestones.same(narrow) && !milestoneStore.damaged() && slotBytes(Milestones::KEY1)==Milestones::Config::V2_IMAGE_BYTES);
   Milestones::Config stored;assert(storedTable(stored) && stored.same(narrow));}
  std::cout<<"PASS: milestone tables and resets write inside a checkpoint only; busy, short of NVS, corrupt or invalid requests write nothing; a damaged record is replaced; 128-bit pools and v2 requests save in 0.17's slots\n";
}

// The table in 0.17's keys and slot size (milestone_store.h), 0.15's
// carried over on a first boot and never written; records older firmware
// wrote load as they are, and the table never holds more NVS than 0.17's.
static void milestoneImport() {
  using Milestones::Row;using Appearance::Effect;
  auto bootWith=[&]{milestones={};milestoneStore={};milestoneStore.begin(milestones);assert(milestoneStore.ready());};
  boot();Preferences::data.clear();directWrites=true;  // older firmware's records, written as it would
  Milestones::V1Record v1;const Row one[]={{9500,Effect::Shockwave},{14500,Effect::Slash}};assert(v1.table.set(Milestones::Mode::Both,one,2)==Milestones::Problem::None);
  {AppearanceStore<Milestones::V1Record> w;Milestones::V1Record blank;assert(w.begin(blank,"ll-appearance",Milestones::V1_KEY0,Milestones::V1_KEY1,true) && w.save(v1));}
  const auto legacy=Preferences::data;
  bootWith();assert(milestones.same(v1.table) && milestoneStore.source()==MilestoneStore::Source::Legacy);
  Milestones::V2Record v2;const Row pools[]={{9000,EffectSet::flag(Effect::Tidal)|EffectSet::flag(Effect::Crimson)},{12000,Effect::Ravage}};
  assert(v2.table.set(Milestones::Mode::Milestones,pools,2)==Milestones::Problem::None);v2.table.revision=40;
  {AppearanceStore<Milestones::V2Record> w;Milestones::V2Record blank;assert(w.begin(blank,"ll-appearance",Milestones::KEY0,Milestones::KEY1,true) && w.save(v2));}
  directWrites=false;
  bootWith();assert(milestones.same(v2.table) && milestoneStore.source()==MilestoneStore::Source::Narrow);
  // A 0.16 table is written as 0.16 writes it, byte for byte; 0.15's keys stay.
  directWrites=true;
  {Milestones::Config next;const Row low[]={{9000,EffectSet::flag(Effect::Orbit)|EffectSet::flag(Effect::Slash)}};
   assert(next.set(Milestones::Mode::Both,low,1)==Milestones::Problem::None);next.revision=milestones.revision+1;
   assert(milestoneStore.save(next));
   Milestones::Config::V2Image expected;next.encodeV2(expected);
   const auto &slot=Preferences::data.at("ll-appearancempool0");  // the slot after 0.17'sassert(std::equal(slot.begin(),slot.end(),expected.begin()) && slot.size()==expected.size());
   bootWith();assert(milestones.same(next) && milestones.revision==next.revision);}
  for(const auto &[key,value]:legacy)assert(Preferences::data.at(key)==value);
  assert(tableEntries()<=V017_TABLE_ENTRIES);
  // A wide table: the packed record and 0.16's view of it, in 0.17's slots.
  Milestones::Config wide=milestones;const Row widen[]={{9000,EffectSet::flag(Effect::Tidal)|EffectSet::flag(Effect::Petalfall)},{13000,Effect::Mask}};
  assert(wide.set(Milestones::Mode::Both,widen,2)==Milestones::Problem::None && milestoneStore.save(wide));
  assert(slotBytes(Milestones::KEY1)==Milestones::Config::PACKED_IMAGE_BYTES && slotBytes(Milestones::KEY0)==Milestones::Config::V2_IMAGE_BYTES);
  for(const auto &[key,value]:legacy)assert(Preferences::data.at(key)==value);
  assert(tableEntries()==2*MilestoneStore::SLOT_ENTRIES+NvsBudget::blobEntries(Milestones::Config::V1_IMAGE_BYTES) && tableEntries()<=V017_TABLE_ENTRIES);
  bootWith();assert(milestones.same(wide) && milestoneStore.source()==MilestoneStore::Source::Wide);
  // Saved again, the slots swap roles; the NVS held stays 0.17's.
  {Milestones::Config again=wide;assert(again.select(Milestones::Mode::Milestones) && milestoneStore.save(again));wide=again;
   assert(slotBytes(Milestones::KEY0)==Milestones::Config::PACKED_IMAGE_BYTES && slotBytes(Milestones::KEY1)==Milestones::Config::V2_IMAGE_BYTES);
   assert(tableEntries()==2*MilestoneStore::SLOT_ENTRIES+NvsBudget::blobEntries(Milestones::Config::V1_IMAGE_BYTES) && tableEntries()<=V017_TABLE_ENTRIES);
   bootWith();assert(milestones.same(wide));}
  // A lost power after the first write: the table loads, the older slot stays.
  {Milestones::Config third=wide;assert(third.select(Milestones::Mode::Both));
   Preferences::failWriteKey="ll-appearancempool0";assert(milestoneStore.save(third));Preferences::failWriteKey.clear();
   bootWith();assert(milestones.same(third));}
  directWrites=false;
  // A damaged record and nothing else readable: the defaults, not 0.15's older table, until the next save.
  directWrites=true;Preferences::data.clear();
  {AppearanceStore<Milestones::V1Record> w;Milestones::V1Record blank;assert(w.begin(blank,"ll-appearance",Milestones::V1_KEY0,Milestones::V1_KEY1,true) && w.save(v1));}
  {AppearanceStore<Milestones::V2Record> w;Milestones::V2Record blank;assert(w.begin(blank,"ll-appearance",Milestones::KEY0,Milestones::KEY1,true) && w.save(v2));}
  for(const char *k:{Milestones::KEY0,Milestones::KEY1}){auto at=Preferences::data.find("ll-appearance"+std::string(k));if(at!=Preferences::data.end())at->second[9]^=1;}
  directWrites=false;
  bootWith();assert(milestones.isDefault() && milestoneStore.damaged());
  std::cout<<"PASS: the table stays in 0.17's slots: 0.16's record byte for byte for a narrow table, the packed record and 0.16's view for a wide one, 0.15's carried over and kept; never more NVS than 0.17's; a damaged record gives the defaults\n";
}

// A completed U transfer as pollMilestoneRequest dispatches it.
static void uTransfer(const uint8_t *bytes,size_t n=EffectSet::Request::BYTES) {
  std::string line;DeviceBackup::base64Lines(bytes,n,96,[&](const char *text){line+=text;});
  milestoneRx.start(millis());auto event=DeviceBackup::TransferEvent::None;
  for(char c:line+"\n.\n")event=milestoneRx.feed(c,millis());
  assert(event==DeviceBackup::TransferEvent::Complete);
  const auto s=snap();if(!finishEffectSetRequest(s))finishMilestoneRequest(s);
}
static void effectSetRequest(EffectSet::Mask mask){uint8_t bytes[EffectSet::Request::BYTES];EffectSet::Request::encode(mask,bytes);uTransfer(bytes);}
static bool storedSet(EffectSet::Config &out){AppearanceStore<EffectSet::Config> reader;return reader.begin(out,"ll-appearance","eset0","eset1",true) && !reader.damaged();}
static void effectSetRequests() {
  using Appearance::Effect;using EffectSet::flag;
  boot();effectSet={};effectSetStore={};milestones={};milestoneStore={};freeEntries=158;upcomingEffect=Effect::Orbit;
  assert(effectSetStore.begin(effectSet,"ll-appearance","eset0","eset1",true));milestoneStore.begin(milestones);assert(milestoneStore.ready());
  assert(!std::strcmp(effectSetFields()," effect_set=0000000000000000000000000003ff9f effect_set_store=ok effect_set_default=1 loaded=00000000000000000000000000000000"));
  const EffectSet::Mask mine=flag(Effect::Slash)|flag(Effect::Crimson)|flag(Effect::Ravage);
  // A Best effect editor open on the device closes: it cycles the old set.
  controls.page=Controls::Page::Edit;controls.setting=unsigned(Controls::Setting::BestEffect);
  // A set is written in its own checkpoint with the IMU quiet, then the ADC runs again.
  effectSetRequest(mine);
  assert(effectSet.mask()==mine && guardedWrites==1 && running() && controls.offeredEffects==mine && controls.page==Controls::Page::Settings);
  // Random's next pick, Orbit, is not offered any more: the next one is drawn from the set.
  assert(upcomingEffect==Effect::Off);
  {EffectSet::Config stored;assert(storedSet(stored) && stored.mask()==mine && stored.revision==effectSet.revision);}
  assert(!std::strcmp(effectSetFields()," effect_set=00000000000000000000040000040080 effect_set_store=ok effect_set_default=0 loaded=00000000000000000000000000000000"));
  // The same set again writes nothing.
  effectSetRequest(mine);assert(guardedWrites==1);
  // Busy (a pull, a vetoed IMU barrier) or short of NVS: refused, nothing written.
  for(unsigned turn=0;turn<6;++turn){optical(5000,1100);optical(5000);}
  assert(snap().phase==D::Phase::Launch);effectSetRequest(EffectSet::ALL);
  assert(effectSet.mask()==mine && guardedWrites==1);
  passes(1700);assert(running());
  imuAcquisition.veto=true;effectSetRequest(EffectSet::ALL);imuAcquisition.veto=false;
  assert(effectSet.mask()==mine && guardedWrites==1 && running());
  freeEntries=EFFECT_SET_NEEDED_ENTRIES-1;effectSetRequest(EffectSet::ALL);freeEntries=158;
  assert(effectSet.mask()==mine && guardedWrites==1);
  // Invalid sets and damaged requests are refused before any checkpoint.
  const unsigned windows=imuAcquisition.windows;
  for(EffectSet::Mask bad:{EffectSet::Mask(),EffectSet::DEFAULT_MASK|flag(Effect::Off),flag(Effect::Random),flag(Appearance::EFFECTS),flag(100),flag(127)}) {
    effectSetRequest(bad);assert(effectSet.mask()==mine && guardedWrites==1 && imuAcquisition.windows==windows);
  }
  {uint8_t bytes[EffectSet::Request::BYTES];EffectSet::Request::encode(EffectSet::ALL,bytes);bytes[9]^=1;uTransfer(bytes);
   EffectSet::Request::encode(EffectSet::ALL,bytes);bytes[30]=1;Appearance::put32(bytes+36,Appearance::hash(bytes,36));uTransfer(bytes);
   assert(effectSet.mask()==mine && guardedWrites==1 && imuAcquisition.windows==windows);}
  // Milestone requests on the same transfer still reach the milestone code;
  // neither record touches the other.
  // Both milestone frames: 0.15's v1 and the pooled v2.
  {Milestones::Config table;assert(table.select(Milestones::Mode::Best));uint8_t bytes[Milestones::Request::BYTES];
   Milestones::Request::encode(Milestones::Request::Op::Set,&table,bytes,1);uTransfer(bytes,Milestones::Request::V1_BYTES);
   assert(milestones.mode()==Milestones::Mode::Best && effectSet.mask()==mine && guardedWrites==2);
   const Milestones::Row rows[]={{9000,(flag(Effect::Crimson)|flag(Effect::Tidal)).lo}};
   assert(table.set(Milestones::Mode::Both,rows,1)==Milestones::Problem::None);
   Milestones::Request::encode(Milestones::Request::Op::Set,&table,bytes);uTransfer(bytes,Milestones::Request::BYTES);
   assert(milestones.same(table) && effectSet.mask()==mine && guardedWrites==4);}  // 0.17's effects: the table and 0.16's view
  // The defaults back, saved.
  effectSetRequest(EffectSet::DEFAULT_MASK);assert(effectSet.isDefault() && guardedWrites==5 && controls.offeredEffects==EffectSet::DEFAULT_MASK);
  {EffectSet::Config stored;assert(storedSet(stored) && stored.isDefault());}
  // A damaged record offers the default set; a request replaces it, even with the default.
  Preferences::data["ll-appearanceeset0"][9]^=1;Preferences::data["ll-appearanceeset1"][9]^=1;
  effectSet={};effectSetStore={};assert(!effectSetStore.begin(effectSet,"ll-appearance","eset0","eset1",true) && effectSetStore.damaged());
  assert(effectSet.isDefault() && !std::strcmp(effectSetFields()," effect_set=0000000000000000000000000003ff9f effect_set_store=damaged effect_set_default=1 loaded=00000000000000000000000000000000"));
  effectSetRequest(EffectSet::DEFAULT_MASK);
  assert(!effectSetStore.damaged() && guardedWrites==6 && !std::strcmp(effectSetStoreName(),"ok"));
  {EffectSet::Config stored;assert(storedSet(stored) && stored.isDefault());}
  {Milestones::Config kept;assert(storedTable(kept) && kept.mode()==Milestones::Mode::Both);}
  std::cout<<"PASS: effect set requests write inside a checkpoint only; busy, short of NVS, corrupt or invalid requests write nothing; milestone requests unaffected; a damaged record is replaced\n";
}

// The NVS reserve (NvsBudget::RESERVE_ENTRIES): an optional record that
// would take more room (the first custom theme, a table or effect set slot
// filled for the first time) is refused unless a history rewrite still
// leaves the reserve; a rewrite in place needs only its own room beside a
// history rewrite, as before; history and settings saves never check it.
static void nvsReserve() {
  using Appearance::Effect;using EffectSet::flag;
  const unsigned history=NvsBudget::blobEntries(PracticeHistory::IMAGE_BYTES),R=NvsBudget::RESERVE_ENTRIES;
  boot();themeStore=ThemeStore{};themeLibrary={};effectSet={};effectSetStore={};milestones={};milestoneStore={};
  assert(themeStore.begin(themeLibrary)==ThemeStore::Status::Empty && effectSetStore.begin(effectSet,"ll-appearance","eset0","eset1",true));
  milestoneStore.begin(milestones);assert(milestoneStore.ready());
  // The first theme creates the record (8 entries).
  Palette::Custom navy;std::strcpy(navy.name,"HIL Navy");
  const uint16_t roles[]={0x0006,0xffff,0x5aeb,0x2d7f,0xfea0,0xfda0,0x07e0,0xf800};std::memcpy(navy.role,roles,sizeof(roles));
  const unsigned theme=NvsBudget::blobEntries(Themes::Library::IMAGE_BYTES);
  assert(themeStore.neededEntries()==theme+history+R);
  unsigned writes=guardedWrites;freeEntries=theme+history+R-1;themeRequest(Themes::Request::Op::Put,0,&navy);
  assert(themeLibrary.state(0)==Themes::SlotState::Empty && guardedWrites==writes);
  freeEntries=theme+history+R;themeRequest(Themes::Request::Op::Put,0,&navy);
  assert(themeLibrary.state(0)==Themes::SlotState::Valid && guardedWrites==writes+1);
  // A second theme rewrites the record in place: 0.17's figure, even below the reserve.
  assert(themeStore.neededEntries()==ThemeStore::NEEDED_ENTRIES);
  const auto other=renamed(navy,"Other");freeEntries=ThemeStore::NEEDED_ENTRIES;themeRequest(Themes::Request::Op::Put,1,&other);
  assert(themeLibrary.state(1)==Themes::SlotState::Valid && guardedWrites==writes+2);
  // The effect set: each slot filled for the first time keeps the reserve, then rewrites need 0.17's figure.
  const unsigned set=NvsBudget::blobEntries(EffectSet::Config::IMAGE_BYTES);
  writes=guardedWrites;
  for(EffectSet::Mask mask:{flag(Effect::Slash)|flag(Effect::Blink),flag(Effect::Orbit)|flag(Effect::Mask)}) {
    assert(effectSetNeededEntries()==set+history+R);
    freeEntries=set+history+R-1;effectSetRequest(mask);assert(effectSet.mask()!=mask);
    freeEntries=set+history+R;effectSetRequest(mask);assert(effectSet.mask()==mask);
  }
  assert(guardedWrites==writes+2 && effectSetStore.bothSlots() && effectSetNeededEntries()==EFFECT_SET_NEEDED_ENTRIES);
  freeEntries=EFFECT_SET_NEEDED_ENTRIES;effectSetRequest(EffectSet::DEFAULT_MASK);assert(effectSet.isDefault() && guardedWrites==writes+3);
  // The milestone table: a wide table into two empty slots (16 entries) keeps the reserve.
  {Milestones::Config wide;const Milestones::Row rows[]={{9000,flag(Effect::Blink)}};assert(wide.set(Milestones::Mode::Both,rows,1)==Milestones::Problem::None);
   const unsigned slot=MilestoneStore::SLOT_ENTRIES;writes=guardedWrites;
   freeEntries=2*slot+history+R-1;milestoneRequest(Milestones::Request::Op::Set,&wide);assert(!milestones.same(wide) && guardedWrites==writes);
   freeEntries=2*slot+history+R;milestoneRequest(Milestones::Request::Op::Set,&wide);assert(milestones.same(wide) && guardedWrites==writes+2);
   // Both slots held: the next table is a rewrite in place.
   assert(milestoneStore.neededEntries(Milestones::Config())==slot+history);}
  // The fullest unit seen on 83201 (2026-10-21): 110 free with a full history,
  // a table and effect set in both slots and 0.15's record, no custom theme.
  // Its first theme fits.
  {boot();themeStore=ThemeStore{};themeLibrary={};assert(themeStore.begin(themeLibrary)==ThemeStore::Status::Empty);
   const unsigned before=guardedWrites;freeEntries=110;themeRequest(Themes::Request::Op::Put,0,&navy);
   assert(themeLibrary.state(0)==Themes::SlotState::Valid && guardedWrites==before+1);}
  // History is never held to it: with no free entries reported at all, a pull is still saved.
  freeEntries=0;const unsigned saves=saveCount;
  passes(1200);pull();passes(1700);assert(practiceStore.pending(practice));
  passes(HISTORY_COALESCE_MS+1000);assert(!practiceStore.pending(practice) && saveCount==saves+1);
  freeEntries=158;
  std::cout<<"PASS: the NVS reserve ("<<R<<" entries beyond a history rewrite) refuses an optional record that would take more room, a theme, effect set slot or table slot filled for the first time, by one entry and not at the edge; rewrites in place need 0.17's figure; history saves never check it\n";
}

// 0.18: with the history log open (history_log.h) a coalesced save goes to
// it with the ADC sampling throughout: no checkpoint, no IMU quiet window, no
// NVS write. NVS keeps the 0.15-0.17 mirror, still pending until power-off,
// whose flush writes it inside a checkpoint as before.
static void historyLogSaves() {
  using Log=HistoryLog::Store<NorFlash>;
  boot();spiffsFlash=NorFlash{};historyLog=Log{};assert(historyLog.open(spiffsFlash)==Log::Log::Open::Formatted);
  loggedHistory=practice.generation();loggedBests=personalBests.generation();
  const auto nvs=Preferences::data;const unsigned windows=imuAcquisition.windows,writes=guardedWrites,saves=saveCount;
  pull();passes(1700);assert(practice.size()==1 && historyUnsaved());
  assert(personalBests.observe(0,0,true,9100) || personalBests.rpm[0]>=9100);assert(bestsUnsaved());
  for(unsigned t=0;t<HISTORY_COALESCE_MS+1000;t+=50){passes(50);assert(running() && !acquisition.checkpoint_);}
  assert(!historyUnsaved() && !bestsUnsaved());assert(saveCount==saves+1);assert(imuAcquisition.windows==windows &&
         guardedWrites==writes && Preferences::data==nvs);
  // After a reboot the log holds the pull, mirrored to what NVS holds (nothing yet).
  {Log again;assert(again.open(spiffsFlash)==Log::Log::Open::Ready);PracticeHistory back;uint32_t mirrored=1;
   assert(again.loadHistory(back,mirrored) && back.size()==1 && mirrored==practiceStore.savedGeneration());
   Appearance::Bests bests;assert(again.loadBests(bests,mirrored) && bests.generation()==personalBests.generation());}
  // Power-off writes the NVS mirror.
  assert(practiceStore.pending(practice) && flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready);
  assert(!practiceStore.pending(practice) && imuAcquisition.windows==windows+1);
  assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  historyLog=Log{};  // closed again
  std::cout<<"PASS: with the history log open, a coalesced save writes the log only, the ADC sampling throughout (no checkpoint, no NVS); power-off writes the NVS mirror\n";
}

// A best is saved though the history beside it is refused, to the log and to NVS.
static void bestBesideRefusedHistory() {
  using Log=HistoryLog::Store<NorFlash>;
  for(bool open:{true,false}) {
    boot();spiffsFlash=NorFlash{};historyLog=Log{};if(open)assert(historyLog.open(spiffsFlash)==Log::Log::Open::Formatted);
    loggedHistory=practice.generation();loggedBests=personalBests.generation();
    pull();passes(1700);personalBests.observe(0,0,true,99100);assert(bestsUnsaved());
    if(open)spiffsFlash.failWriteIn=1;else Preferences::failWrites=1;
    while(!saveErrors)pass();
    if(bestsUnsaved())std::cout<<"history refused by "<<(open?"the log":"NVS")<<": the new best was not saved either\n";
    assert(historyUnsaved() && !bestsUnsaved() && saveError);
    passes(HISTORY_SAVE_RETRY_MS+1000);assert(!historyUnsaved() && !saveError);
  }
  historyLog=Log{};
  std::cout<<"PASS: a new best is saved though the history beside it is refused once, and history at the next try\n";
}

// The battle records are saved to the history log alone, in a pause
// after the pull, with the ADC sampling throughout: no checkpoint, no IMU
// quiet window, no NVS write. A write the log refuses is tried again later,
// and power-off saves what is unsaved without ever waiting for it. With the
// log closed they are not saved at all, and nothing fails or waits.
static void battleRecordSaves() {
  using Log=HistoryLog::Store<NorFlash>;
  const uint32_t rival=0x22220002;
  boot();spiffsFlash=NorFlash{};historyLog=Log{};assert(historyLog.open(spiffsFlash)==Log::Log::Open::Formatted);
  pull();passes(1700);assert(practice.size()==1);
  loggedHistory=practice.generation();loggedBests=personalBests.generation();  // the pull itself is in the log
  const auto nvs=Preferences::data;const unsigned windows=imuAcquisition.windows,writes=guardedWrites,programs=spiffsFlash.writes,erases=spiffsFlash.erases;
  // A launch made together, three seconds into the battle: the record changes.
  rivals.begin(rival,1,2,6420,5980);assert(rivalsUnsaved());
  // Not while its capture runs, however long that takes.
  motionPending=true;passes(HistoryCheckpoint::AGED_QUIET_MS+1000);assert(rivalsUnsaved() && spiffsFlash.writes==programs);
  motionPending=false;
  for(unsigned t=0;t<1000 && rivalsUnsaved();t+=5){passes(5);assert(running() && !acquisition.checkpoint_);}
  assert(!rivalsUnsaved() && spiffsFlash.writes>programs && spiffsFlash.erases==erases);
  assert(imuAcquisition.windows==windows && guardedWrites==writes && Preferences::data==nvs && running());
  // Not in the first seconds after a pull either: the next one may follow.
  pull();passes(1700);loggedHistory=practice.generation();loggedBests=personalBests.generation();
  rivals.begin(rival,3,4,6100,6000);assert(rivals.claim(rival,Battle::Outcome::Won,Battle::Finish::Xtreme));
  const unsigned before=spiffsFlash.writes;
  passes(HistoryCheckpoint::AGED_QUIET_MS-1700-100);assert(rivalsUnsaved() && spiffsFlash.writes==before);
  passes(300);assert(!rivalsUnsaved());
  // After a reboot the log has it.
  {Log again;assert(again.open(spiffsFlash)==Log::Log::Open::Ready);Battle::Book back;
   assert(again.loadRivals(back) && back.count()==1 && back.find(rival)->wins==1 && back.find(rival)->pointsFor==3 && back.find(rival)->duels==2);}
  // A write the flash refuses: the record stays unsaved, and is tried again
  // only after the failure pause, not on every pass.
  assert(rivals.claim(rival,Battle::Outcome::Won,Battle::Finish::Spin));
  spiffsFlash.dead=true;passes(200);assert(rivalsUnsaved() && running());
  spiffsFlash.restore();passes(HISTORY_SAVE_RETRY_MS-1000);assert(rivalsUnsaved());
  passes(1500);assert(!rivalsUnsaved());
  // Power-off saves an unsaved record on its way, and a refused one does not keep the unit on.
  assert(rivals.claim(rival,Battle::Outcome::Lost,Battle::Finish::Over) && rivalsUnsaved());
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && !rivalsUnsaved());
  assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd) && running());
  {Log again;assert(again.open(spiffsFlash)==Log::Log::Open::Ready);Battle::Book back;
   assert(again.loadRivals(back) && back.find(rival)->losses==1 && !back.find(rival)->wins);}
  assert(rivals.claim(rival,Battle::Outcome::Won,Battle::Finish::Burst));
  spiffsFlash.dead=true;
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && rivalsUnsaved() && !saveError);
  spiffsFlash.restore();assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd) && running());
  // With the log closed (another layout in its partition): nothing is unsaved, written or waited for.
  historyLog=Log{};
  const unsigned closedWrites=spiffsFlash.writes;const auto closedNvs=Preferences::data;
  rivals.begin(rival,5,6,6000,6000);assert(!rivalsUnsaved());
  passes(HistoryCheckpoint::AGED_QUIET_MS+2000);
  assert(spiffsFlash.writes==closedWrites && Preferences::data==closedNvs && running());
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready);
  assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd) && running());
  // Auto battles is a setting like the others: saved in a checkpoint, read back at boot.
  boot();battlesOn=false;settingsSave.mark(SettingsSave::Battles);
  passes(1000);assert(!settingsSave.pending() && stored(BattlesSetting::KEY)==0 && running());
  {bool on=true;uint8_t to=0;assert(BattlesSetting::load(prefs,on,to) && !on && to==Battle::MATCH_SHORT);}
  // The match length is saved with it: first to 7 in the same byte.
  battleMatchTo=Battle::MATCH_LONG;settingsSave.mark(SettingsSave::Battles);
  passes(1000);assert(!settingsSave.pending() && stored(BattlesSetting::KEY)==BattlesSetting::LONG_MATCH && running());
  {bool on=true;uint8_t to=0;assert(BattlesSetting::load(prefs,on,to) && !on && to==Battle::MATCH_LONG);}
  assert(!prefs.isKey(BattlesSetting::MATCH_KEY));
  // Any other length has a byte of its own, which counts while the first one
  // does not say 7. 1.0.1 and before read the first byte alone.
  auto length=[&]{bool on=true;uint8_t to=0;assert(BattlesSetting::load(prefs,on,to) && !on);return unsigned(to);};
  auto oldReads=[&]{return stored(BattlesSetting::KEY)&BattlesSetting::LONG_MATCH?7u:4u;};
  for(unsigned to:{5,7,15,7,4,7,1}) {
    battleMatchTo=uint8_t(to);settingsSave.mark(SettingsSave::Battles);
    passes(1000);assert(!settingsSave.pending() && length()==to && oldReads()==(to==7?7u:4u) && running());
  }
  // Every write that fails is tried again, and power lost at one leaves the old length or the new.
  directWrites=true;
  for(unsigned from=1;from<=Battle::MATCH_MAX;++from)for(unsigned to=1;to<=Battle::MATCH_MAX;++to)for(const char *lost:{BattlesSetting::MATCH_KEY,BattlesSetting::KEY}) {
    assert(BattlesSetting::save(prefs,false,uint8_t(from)) && length()==from);
    Preferences::failWriteKey=std::string("launchlab-mini")+lost;
    const bool whole=BattlesSetting::save(prefs,false,uint8_t(to));Preferences::failWriteKey.clear();
    assert(whole?length()==to:length()==from || length()==to);
    assert(BattlesSetting::save(prefs,false,uint8_t(to)) && length()==to);
  }
  // A 7 chosen on the older release is a 7 here, and its 4 leaves the length as it was here.
  assert(BattlesSetting::save(prefs,false,5));
  prefs.putUChar(BattlesSetting::KEY,BattlesSetting::LONG_MATCH);assert(length()==7);
  prefs.putUChar(BattlesSetting::KEY,0);assert(length()==5);
  // A length from a later release than this one reads as first to 4.
  for(unsigned odd:{0u,16u,200u}){prefs.putUChar(BattlesSetting::MATCH_KEY,uint8_t(odd));assert(length()==4);}
  directWrites=false;
  // Training's record (the power base, each drill's best) is saved the same
  // way: in a checkpoint, read back whole, and a newer set replaces it.
  boot();trainingProgress={};assert(!prefs.isKey(TrainingSetting::KEY));
  trainingProgress.base=8424;trainingProgress.finish(3,2);settingsSave.mark(SettingsSave::Training);
  passes(1000);assert(!settingsSave.pending() && prefs.getBytesLength(TrainingSetting::KEY)==Training::Progress::IMAGE_BYTES && running());
  {Training::Progress read;assert(TrainingSetting::load(prefs,read) && read==trainingProgress && read.base==8424 && read.stars(3)==2 && read.sets[3]==1);}
  trainingProgress.finish(3,3);trainingProgress.finish(9,1);settingsSave.mark(SettingsSave::Training);
  passes(1000);assert(!settingsSave.pending() && running());
  {Training::Progress read;assert(TrainingSetting::load(prefs,read) && read==trainingProgress && read.stars(3)==3 && read.sets[3]==2 && read.stars(9)==1);}
  // A record this firmware cannot read is kept, and play starts from nothing.
  {uint8_t later[Training::Progress::IMAGE_BYTES]={};later[0]=Training::Progress::VERSION+1;later[1]=0x10;later[2]=0x27;
   directWrites=true;assert(prefs.putBytes(TrainingSetting::KEY,later,sizeof(later))==sizeof(later));directWrites=false;
   Training::Progress read;read.base=5000;assert(!TrainingSetting::load(prefs,read) && !read.base);
   uint8_t kept[sizeof(later)];assert(prefs.getBytes(TrainingSetting::KEY,kept,sizeof(kept))==sizeof(kept) && !memcmp(kept,later,sizeof(later)));}
  // A backup restore or a rollback leaves that record at 35 bytes under its own key:
  // the player's setup is another record, which 0.22 does not know.
  assert(std::strcmp(TrainingSetting::KEY,TrainingSetupSetting::KEY));
  std::cout<<"PASS: battle records go to the history log alone, in a pause after the pull with the ADC sampling throughout (no checkpoint, no NVS); "
             "a refused write is retried and never holds up power-off; with the log closed nothing is saved or waited for\n";
}

// Training's setup (1.0.0: the last drill, the player's targets): a record of
// its own beside the 35 bytes 0.22 keeps, written in a checkpoint like every
// setting, and with whatever else is being saved, so a power-off straight
// from the armed page keeps it. With NVS nearly full it gives way to history.
static void trainingSetupSaves() {
  const auto length=[]{return prefs.getBytesLength(TrainingSetupSetting::KEY);};
  const auto loaded=[]{Training::Setup read;read.last=9;assert(TrainingSetupSetting::load(prefs,read));return read;};
  boot();assert(loaded()==Training::Setup{});  // never saved: the drills as they are
  const auto &flat=Training::drill(1);
  // Asked for (tickTraining, away from the page): saved in the next checkpoint, once.
  controls.training.last=flat.id;controls.training.stepTilt(flat,false);settingsSave.mark(SettingsSave::TrainingSetup);
  passes(1000);assert(!settingsSave.pending() && length()==Training::Setup::IMAGE_BYTES && loaded()==controls.training && loaded().moved(flat) && !trainingSetupChanged() && running());
  assert(!prefs.isKey(TrainingSetting::KEY));  // 0.22's record is not touched by it
  // With another setting's save.
  controls.training.stepPower(flat,false);assert(trainingSetupChanged());apply(unsigned(Controls::Setting::ShakeWake),0);
  passes(1000);assert(!settingsSave.pending() && loaded()==controls.training && !trainingSetupChanged());
  // Powered off on the armed page, nothing else to save: kept.
  controls.training.last=7;
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && loaded()==controls.training && loaded().last==7);
  assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd) && running());
  // Refused once at a power-off, which has no later try: tried again there.
  controls.training.last=4;Preferences::failWrites=1;
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready);Preferences::failWrites=0;
  if(loaded().last!=4)std::cout<<"one refused write at power-off lost the drill the player had open\n";
  assert(loaded().last==4 && !settingsSave.pending() && acquisition.request(StickS3Acquisition::Action::CheckpointEnd) && running());
  // Unchanged, no write at all: neither a loop's nor a power-off's.
  {const unsigned writes=guardedWrites;passes(2000);
   assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && guardedWrites==writes);assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd));}
  // NVS did not say how much room it has: not saved, and not taken for saved.
  controls.training.stepPower(flat,false);settingsSave.mark(SettingsSave::TrainingSetup);statsFails=3;passes(1000);
  if(!statsFails && !settingsSave.pending() && !(loaded()==controls.training))std::cout<<"a target was dropped as NVS did not say how much room it has\n";
  assert(!statsFails);passes(SettingsSave::FAILED_RETRY_MS+1000);assert(!settingsSave.pending() && loaded()==controls.training && !trainingSetupChanged() && running());
  // One question NVS fails at a power-off, which has no later try: the room
  // asked for once, and the record looked for once in an NVS with room to
  // write it over but not to add it.
  for(bool lookup:{false,true}) {
    controls.training.last=uint8_t(lookup?5:6);
    if(lookup){Preferences::lostPrefix=std::string("launchlab-mini")+TrainingSetupSetting::KEY;Preferences::lostLookups=1;
      freeEntries=NvsBudget::blobEntries(PracticeHistory::IMAGE_BYTES)+NvsBudget::blobEntries(Training::Setup::IMAGE_BYTES);}
    else statsFails=1;
    assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready);statsFails=0;Preferences::lostLookups=0;freeEntries=158;
    if(!(loaded()==controls.training))std::cout<<(lookup?"a failed lookup took the setup for a new record":"one unanswered question about the room")<<": the last drill was lost at power-off\n";
    assert(loaded()==controls.training);assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  }
  // No room beside history's own copy: refused, said, and never in the way of a power-off.
  boot();controls.training.last=3;freeEntries=NvsBudget::blobEntries(PracticeHistory::IMAGE_BYTES)+NvsBudget::RESERVE_ENTRIES;
  settingsSave.mark(SettingsSave::TrainingSetup);passes(1000);
  assert(!settingsSave.pending() && !length() && controls.training.last==3 && running());
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && !length());assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  freeEntries=158;
  // A later release's record: played from the defaults and kept until something is changed.
  {uint8_t later[Training::Setup::IMAGE_BYTES]={};later[0]=Training::Setup::VERSION+1;
   directWrites=true;assert(prefs.putBytes(TrainingSetupSetting::KEY,later,sizeof(later))==sizeof(later));directWrites=false;
   Training::Setup read;read.last=5;assert(!TrainingSetupSetting::load(prefs,read) && read==Training::Setup{});
   uint8_t kept[sizeof(later)];assert(prefs.getBytes(TrainingSetupSetting::KEY,kept,sizeof(kept))==sizeof(kept) && !memcmp(kept,later,sizeof(later)));}
  std::cout<<"PASS: Training's setup saves in a checkpoint of its own or another setting's, survives a power-off from the armed page, is written only when it changed and gives way to history in a full NVS\n";
}

// Training's records there at boot but giving nothing when read (Preferences
// answers 0 for every NVS error). One failed read is asked again. When they
// all fail Training starts empty, and the first save reads the record again
// before writing over it: what was played meanwhile joins it.
static void trainingUnread() {
  const auto &flat=Training::drill(1),&power=Training::drill(2);
  Training::Progress stars;stars.base=9000;stars.finish(3,3);stars.finish(3,1);stars.finish(4,2);
  Training::Setup targets;targets.last=2;targets.stepTilt(flat,false);targets.stepPower(power,false);
  const std::string progressKey=std::string("launchlab-mini")+TrainingSetting::KEY,setupKey=std::string("launchlab-mini")+TrainingSetupSetting::KEY;
  const auto turnOn=[&](unsigned failed) {
    boot();prefs.begin("launchlab-mini",false);directWrites=true;
    assert(TrainingSetting::save(prefs,stars) && TrainingSetupSetting::save(prefs,targets));directWrites=false;
    for(const auto &key:{progressKey,setupKey}) {
      Preferences::failReadPrefix=key;Preferences::failReads=key==progressKey || failed<2?failed:0;
      if(failed>1)Preferences::zeroLengthKeys.insert(key);
      if(key==progressKey)loadTrainingProgress();else loadTrainingSetup();
      Preferences::failReads=0;Preferences::failReadPrefix.clear();
    }
  };
  const auto play=[&]{trainingProgress.finish(3,1);trainingProgress.finish(5,1);controls.openDrill(Training::drillIndex(7));
    settingsSave.mark(SettingsSave::Training|SettingsSave::TrainingSetup);};
  const auto kept=[&](const char *what) {
    Training::Progress p;Training::Setup s;assert(TrainingSetting::load(prefs,p) && TrainingSetupSetting::load(prefs,s));
    if(p.stars(3)!=3 || p.base!=9000)std::cout<<what<<": the stars are "<<p.stars(3)<<" of 3, the power base "<<p.base<<" of 9000\n";
    if(!s.moved(flat) || !s.moved(power))std::cout<<what<<": the targets the player chose are gone\n";
    assert(p.stars(3)==3 && p.sets[3]==3 && p.stars(4)==2 && p.stars(5)==1 && p.base==9000 && p==trainingProgress);
    assert(s.moved(flat) && s.moved(power) && s.last==7 && s==controls.training && !settingsSave.pending());
  };
  turnOn(1);play();passes(1000);kept("one failed read at boot");
  // Every read at boot fails; by the first save NVS answers again.
  turnOn(9);assert(trainingProgress==Training::Progress{} && controls.training==Training::Setup{});
  Preferences::zeroLengthKeys.clear();play();passes(1000);kept("no read at boot");
  // Still not at the first save: that one waits, at a power-off too, and nothing is written over the record.
  turnOn(9);play();passes(1000);assert(settingsSave.pending() && running());
  {const auto before=Preferences::data;assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && Preferences::data==before);
   assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd));}
  Preferences::zeroLengthKeys.clear();passes(SettingsSave::FAILED_RETRY_MS+1000);kept("no read at the first save");
  // A record that never answers is damaged: what is played is saved in its place.
  turnOn(9);play();
  for(unsigned n=0;n<3;++n)passes(SettingsSave::FAILED_RETRY_MS+1000);
  Preferences::zeroLengthKeys.clear();
  {Training::Progress p;assert(TrainingSetting::load(prefs,p) && p.stars(5)==1 && !p.base);
   Training::Setup s;assert(TrainingSetupSetting::load(prefs,s) && s.last==7 && !s.moved(flat));}
  // What the player chose is theirs when it is what the drills come with, too:
  // Full power opened, a target moved and put back, three launches a set.
  turnOn(9);controls.openDrill(Training::drillIndex(7));controls.openDrill(0);
  controls.training.stepTilt(flat,false);controls.training.stepTilt(flat,true);controls.training.stepLaunches(true);
  Preferences::zeroLengthKeys.clear();settingsSave.mark(SettingsSave::TrainingSetup);passes(1000);
  {Training::Setup s;assert(TrainingSetupSetting::load(prefs,s) && s==controls.training && !settingsSave.pending());
   if(s.last)std::cout<<"Training opens on "<<Training::drill(Training::drillIndex(s.last)).name<<", not on Full power as the player left it\n";
   if(s.moved(flat))std::cout<<"the target the player put back is moved again\n";
   assert(s.last==0 && s.launches==3 && !s.moved(flat) && s.moved(power));}
  // Full power opened and nothing else, over a setup that did not read: nothing asks for the save but the choice itself.
  turnOn(9);assert(controls.training==Training::Setup{} && !trainingSetupChanged());
  controls.openDrill(Training::drillIndex(7));controls.openDrill(0);
  if(!trainingSetupChanged())std::cout<<"opening Full power, the only choice made, counts as none\n";
  assert(trainingSetupChanged());Preferences::zeroLengthKeys.clear();settingsSave.mark(SettingsSave::Brightness);passes(1000);
  {Training::Setup s;assert(TrainingSetupSetting::load(prefs,s) && !s.last && s.moved(flat) && s.moved(power) && s==controls.training && !trainingSetupChanged());}
  std::cout<<"PASS: Training's stars, power base and targets that could not be read at boot are read again before a save, and joined by what was played meanwhile\n";
}

// With the history log open, NVS holds a copy of what the log holds. A copy
// NVS refuses at power-off (full, as one StickS3 was) no longer defers the
// sleep: through 0.20.5 it deferred every sleep, every minute, a drain until
// flat. A log that is behind is written first; a reboot reads the pull from
// the log. With the log closed NVS is the only copy, and a refusal keeps the
// unit on as before.
static void historyLogNvsRefused() {
  using Log=HistoryLog::Store<NorFlash>;
  for(bool coalesced:{true,false}) {
    boot();spiffsFlash=NorFlash{};historyLog=Log{};assert(historyLog.open(spiffsFlash)==Log::Log::Open::Formatted);
    loggedHistory=practice.generation();loggedBests=personalBests.generation();
    pull();passes(1700);assert(practice.size()==1 && historyUnsaved());
    if(coalesced){for(unsigned t=0;t<HISTORY_COALESCE_MS+1000;t+=50)passes(50);assert(!historyUnsaved());}
    Preferences::failWrite=true;
    const auto flushed=flushForShutdown(millis(),snap(),ShutdownWhy::Restart);
    Preferences::failWrite=false;
    if(flushed!=ShutdownFlush::Ready)std::cout<<"a refused NVS copy kept the unit awake\n";
    assert(flushed==ShutdownFlush::Ready && practiceStore.pending(practice) && !historyUnsaved() && !bestsUnsaved() && !saveError);
    assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd) && running());
    {Log again;assert(again.open(spiffsFlash)==Log::Log::Open::Ready);PracticeHistory back;uint32_t mirrored=0;
     assert(again.loadHistory(back,mirrored) && back.size()==1);
     PracticeHistory nvs;PracticeStore reader;const bool opened=reader.begin(nvs);
     const auto inNvs=reader.found()?HistoryLog::Nvs::Found:opened?HistoryLog::Nvs::Absent:HistoryLog::Nvs::Unreadable;
     assert(HistoryLog::pick(true,mirrored,inNvs,reader.savedGeneration())==HistoryLog::Source::Log);}
    historyLog=Log{};  // closed again
  }
  // With the log closed NVS is the only store. A Bluetooth restart
  // (ShutdownWhy::Restart) never goes ahead over a refused save; a sleep or power-off is
  // held back ShutdownSaveGuard::LIMIT times in a row, then goes ahead with
  // sampling stopped and the pull still pending (lost, as on a flat battery).
  boot();shutdownSaves={};pull();passes(1700);assert(practiceStore.pending(practice));
  Preferences::failWrite=true;
  for(unsigned n=0;n<2*ShutdownSaveGuard::LIMIT;++n)
    assert(flushForShutdown(millis(),snap(),ShutdownWhy::Restart)==ShutdownFlush::SaveFailed && saveError && running() && !shutdownSaves.refusals());
  for(unsigned n=1;n<ShutdownSaveGuard::LIMIT;++n) {
    assert(flushForShutdown(millis(),snap(),ShutdownWhy::Sleep)==ShutdownFlush::SaveFailed && saveError && running());
    assert(shutdownSaves.refusals()==n);
  }
  const auto unsaved=flushForShutdown(millis(),snap(),ShutdownWhy::Sleep);
  if(unsaved!=ShutdownFlush::Ready)std::cout<<"a refused save with the log closed kept the unit awake\n";
  assert(unsaved==ShutdownFlush::Ready && practiceStore.pending(practice) && saveError && !running());
  assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd) && running());
  // Still refusing after the unit stayed on (USB at the last moment): it goes ahead at once.
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::Sleep)==ShutdownFlush::Ready && practiceStore.pending(practice));
  assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  // A power-off flush that saves starts the count again.
  Preferences::failWrite=false;
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::Sleep)==ShutdownFlush::Ready && !practiceStore.pending(practice) && !saveError);
  assert(!shutdownSaves.refusals() && acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  std::cout<<"PASS: with the history log open, an NVS copy refused at power-off no longer keeps the unit on (the log holds the pull, written first if behind); "
             "with the log closed a refusal holds a sleep or power-off back "<<unsigned(ShutdownSaveGuard::LIMIT)<<" times in a row, then it goes ahead unsaved, and never a Bluetooth restart\n";
}

// A restart of the sketch's stores and log over what NVS and the history
// log hold (boot() starts from blank NVS), through the sketch's own boot
// choice (pickLoggedBests, pickLoggedHistory).
// NVS without a namespace (Preferences::spaces empty) is virgin: the log is
// opened and its records disowned before any store opens one, as setup() does.
static void (*beforeBestsPick)()=nullptr,(*beforeHistoryPick)()=nullptr;  // a fault that starts once the log was scanned
static const std::set<std::string> *beforeZero=nullptr;  // NVS keys that give nothing at this boot
static unsigned beforeOpens=0;  // failed opens of Preferences::failOpenSpace at this boot
static void restartKeepingStorage(bool writesAtBoot=false) {
  using Log=HistoryLog::Store<NorFlash>;
  const auto nvs=Preferences::data;const auto spaces=Preferences::spaces;boot();directWrites=writesAtBoot;Preferences::data=nvs;Preferences::spaces=spaces;
  historyLog=Log{};assert(historyLog.open(spiffsFlash)==Log::Log::Open::Ready);
  disownLostNvs(Preferences::spaces.empty());
  if(beforeZero)Preferences::zeroLengthKeys=*beforeZero;
  Preferences::failOpens=beforeOpens;
  practice={};personalBests={};practiceStore=PracticeStore{};bestStore={};
  saveError=!practiceStore.begin(practice);
  if(beforeBestsPick)beforeBestsPick();
  loadBests();
  if(beforeHistoryPick)beforeHistoryPick();
  pickLoggedHistory();
  directWrites=false;
}
// The Arduino core at boot after NO_FREE_PAGES or NEW_VERSION_FOUND: the whole partition erased.
static void coreErase(){Preferences::data.clear();Preferences::spaces.clear();}
static void eraseSpace(const char *space) {
  for(auto i=Preferences::data.begin();i!=Preferences::data.end();)i=i->first.rfind(space,0)==0?Preferences::data.erase(i):std::next(i);
}
static void loggedSession(float rpm) {
  pull();passes(1700);assert(personalBests.observe(0,0,true,rpm) || personalBests.rpm[0]>=rpm);
  for(unsigned t=0;t<HISTORY_COALESCE_MS+1000;t+=50)passes(50);
  assert(!historyUnsaved() && !bestsUnsaved());
}

// Wipe all on 0.15-0.17 after a rollback erases NVS only (those firmwares do
// not know the history log). Upgraded again before any pull, NVS holds no
// history or bests and the log does: the log's records said NVS held them, so
// boot loads neither and logs the empty ones over them. The log still loads
// when NVS refused the copies (full), and NVS when an older firmware saved there.
static void historyLogNvsErased() {
  using Log=HistoryLog::Store<NorFlash>;using HistoryLog::Source;
  boot();spiffsFlash=NorFlash{};historyLog=Log{};assert(historyLog.open(spiffsFlash)==Log::Log::Open::Formatted);
  loggedHistory=practice.generation();loggedBests=personalBests.generation();
  // The first session is logged while NVS holds none; power-off takes NVS's
  // first copies and logs them again at once, saying NVS holds them.
  loggedSession(9100);
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && !practiceStore.pending(practice) && !bestStore.pending(personalBests));
  assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  {Log r;assert(r.open(spiffsFlash)==Log::Log::Open::Ready);PracticeHistory back;Appearance::Bests bests;uint32_t mh=0,mb=0;
   assert(r.loadHistory(back,mh) && mh==practiceStore.savedGeneration() && mh!=HistoryLog::NOT_MIRRORED);
   assert(r.loadBests(bests,mb) && mb==bestStore.savedGeneration() && mb!=HistoryLog::NOT_MIRRORED);}
  const unsigned records=practice.size();assert(records==1);
  // Rolled back, a newer pull there is NVS's: it wins on the upgrade, as before.
  {const auto nvs=Preferences::data;PracticeHistory older=practice;assert(older.accept(77,true,8800,clockUs/1000));
   PracticeStore other;PracticeHistory read;directWrites=true;assert(other.begin(read) && other.save(older));directWrites=false;
   restartKeepingStorage();assert(bootFrom.history.from==Source::Nvs && practice.size()==records+1);
   Preferences::data=nvs;}
  // Rolled back, Wipe all there, upgraded again: nothing comes back.
  eraseSpace("ll-practice");eraseSpace("ll-bests");
  restartKeepingStorage();
  if(practice.size())std::cout<<"wiped history resurrected: "<<practice.size()<<" records after Wipe all on the older firmware\n";
  assert(bootFrom.history.from==Source::None && bootFrom.bests.from==Source::None && practice.size()==0 && personalBests.rpm[0]==0);
  // The empty records went over the wiped ones: the next boot loads nothing either.
  restartKeepingStorage();
  assert(bootFrom.history.from==Source::Log && bootFrom.bests.from==Source::Log && practice.size()==0 && personalBests.rpm[0]==0);
  // NVS refuses the copies from the start (full): the log, saying NVS holds none, still loads.
  boot();spiffsFlash=NorFlash{};historyLog=Log{};assert(historyLog.open(spiffsFlash)==Log::Log::Open::Formatted);
  loggedHistory=practice.generation();loggedBests=personalBests.generation();
  loggedSession(9200);
  Preferences::failWrite=true;assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready);Preferences::failWrite=false;
  assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  restartKeepingStorage();
  assert(bootFrom.history.from==Source::Log && bootFrom.bests.from==Source::Log && practice.size()==1 && personalBests.rpm[0]>=9200);
  // An older copy in NVS and the next refused: NVS still at the mirrored generation, the log loads.
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready);  // NVS takes it now
  assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  loggedSession(9300);
  Preferences::failWrite=true;assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready);Preferences::failWrite=false;
  assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  restartKeepingStorage();
  assert(bootFrom.history.from==Source::Log && practice.size()==2 && personalBests.rpm[0]>=9300);
  // A store holding no NVS copy says generation 0 (the log's NOT_MIRRORED), and a real first one is never 0.
  {PracticeStore p;PracticeHistory h;Appearance::Bests b;AppearanceStore<Appearance::Bests> bs;coreErase();
   assert(p.begin(h) && !p.found() && p.savedGeneration()==HistoryLog::NOT_MIRRORED);
   assert(bs.begin(b,"ll-bests","best0","best1") && !bs.present() && bs.savedGeneration()==HistoryLog::NOT_MIRRORED);
   assert(h.accept(1,true,7000,1000) && h.generation()!=HistoryLog::NOT_MIRRORED);
   b.observe(0,0,true,7000);assert(b.generation()!=HistoryLog::NOT_MIRRORED);
   PracticeHistory restored;restored.supersede(p.savedGeneration());
   assert(restored.generation()!=HistoryLog::NOT_MIRRORED);}
  historyLog=Log{};  // closed again
  std::cout<<"PASS: Wipe all on an older firmware (NVS erased, the log left) loads no history or bests on the upgrade and logs the empty ones over them; "
             "the log still loads when NVS refused the copies, NVS when an older firmware saved there; NVS's first copy is logged again at once\n";
}

// The Arduino core erases the whole NVS partition at boot when nvs_flash_init()
// finds no free page or a newer format (initArduino): a near-full NVS and a
// power cut in a page move. NVS lost, not wiped: setup() finds no namespace,
// the log's records are disowned before any store opens one, and history and
// bests load, on that boot and the ones after, until NVS takes copies again.
static void historyLogNvsLost() {
  using Log=HistoryLog::Store<NorFlash>;using HistoryLog::Source;
  boot();spiffsFlash=NorFlash{};historyLog=Log{};assert(historyLog.open(spiffsFlash)==Log::Log::Open::Formatted);
  loggedHistory=practice.generation();loggedBests=personalBests.generation();
  loggedSession(9100);
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  loggedSession(9400);  // logged saying NVS holds the first session's copy
  const unsigned records=practice.size();assert(records==2);
  coreErase();
  restartKeepingStorage();
  if(practice.size()!=records)std::cout<<"history lost with NVS: "<<practice.size()<<" of "<<records<<" records after the core erased NVS\n";
  assert(bootFrom.nvsLost && bootFrom.history.from==Source::Log && bootFrom.bests.from==Source::Log && practice.size()==records && personalBests.rpm[0]>=9400);
  // The next boot (NVS no longer virgin, still without the copies) loads them too: they say NOT_MIRRORED now.
  restartKeepingStorage();
  assert(!bootFrom.nvsLost && bootFrom.history.from==Source::Log && practice.size()==records && personalBests.rpm[0]>=9400);
  // Power-off gives NVS its copies again, logged at once; an old firmware's Wipe all after that is noticed again.
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  eraseSpace("ll-practice");eraseSpace("ll-bests");
  restartKeepingStorage();
  assert(bootFrom.history.from==Source::None && bootFrom.bests.from==Source::None && practice.size()==0);
  historyLog=Log{};
  std::cout<<"PASS: NVS erased whole by the core at boot (no namespace left) loads history and bests from the log, that boot and after; "
             "an old firmware's Wipe all, which leaves its namespaces, still loads none\n";
}

static void powerOff() {
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
}
// The log opened blank, two sessions with a power-off after each (one in each
// NVS slot), then a third that only the log holds.
static void threeSessions() {
  using Log=HistoryLog::Store<NorFlash>;
  boot();spiffsFlash=NorFlash{};historyLog=Log{};assert(historyLog.open(spiffsFlash)==Log::Log::Open::Formatted);
  loggedHistory=practice.generation();loggedBests=personalBests.generation();
  loggedSession(9100);powerOff();loggedSession(9200);powerOff();loggedSession(9300);
  assert(practice.size()==3 && personalBests.rpm[0]>=9300 && prefs.isKey("bright_pct")==false);
}
static bool holds(const char *when,unsigned pulls,float best) {
  if(practice.size()==pulls && personalBests.rpm[0]>=best)return true;
  std::cout<<when<<": "<<practice.size()<<" of "<<pulls<<" pulls, best "<<personalBests.rpm[0]<<" of "<<best<<"\n";return false;
}
// NVS does not answer for a slot at boot, once or for the whole boot. The slot
// it does read is an older copy than the log's mirror stamp, not an older
// firmware's newer one: the log loads, and what is saved on that boot is still
// the newest at the next, when the slot reads again.
static void historyNvsUnread() {
  using HistoryLog::Source;
  threeSessions();
  const auto nvs=Preferences::data;const auto flash=spiffsFlash;
  for(const std::string record:{"ll-practicehistory0","ll-practicehistory1","ll-practicehistory","ll-bestsbest0","ll-bestsbest1","ll-bestsbest"})
    for(unsigned fails:{1u,1000u})for(bool empties:{false,true}) {
      const auto restart=[&]{Preferences::failReadPrefix=record;Preferences::failReads=fails;restartKeepingStorage();Preferences::failReads=0;};
      const std::string when="NVS "+record+" unread "+(fails==1?"once":"all boot");
      directWrites=true;for(const char *space:{"ll-practice","ll-bests"})prefs.begin(space,false);prefs.begin("launchlab-mini",false);
      Preferences::data=nvs;spiffsFlash=flash;directWrites=false;
      restart();assert(holds(when.c_str(),3,9300));
      if(empties)passes(HISTORY_COALESCE_MS+1000);  // idle only: nothing older may go over the log's
      else loggedSession(9400);
      const unsigned pulls=empties?3:4;const float best=empties?9300:9400;
      restartKeepingStorage();assert(holds((when+", the next boot").c_str(),pulls,best));
      powerOff();restartKeepingStorage();assert(holds((when+", after a power-off").c_str(),pulls,best));
    }
  // An older firmware's pull after a rollback is newer than the stamp: NVS, though the slot beside it does not read.
  Preferences::data=nvs;spiffsFlash=flash;
  {PracticeStore other;PracticeHistory older;directWrites=true;assert(other.begin(older) && older.size()==2 && older.accept(77,true,8800,1000) && other.save(older));directWrites=false;}
  Preferences::failReadPrefix="ll-practicehistory0";Preferences::failReads=1000;restartKeepingStorage();Preferences::failReads=0;
  assert(bootFrom.history.from==Source::Nvs && practice.size()==3 && practice.recent()->rpm==8800);
  Preferences::failReadPrefix.clear();historyLog=HistoryLog::Store<NorFlash>{};
  std::cout<<"PASS: an NVS slot that does not read at boot, once or all boot, never puts its older neighbour's history or bests over the log's\n";
}

// NVS erased by the core, and the flash refuses the writes that say so: the
// records load all the same, nothing empty goes over them, and the next boot
// has them too, whether power goes at once, after an idle save or at a power-off.
static void historyDisownRefused() {
  threeSessions();const auto flash=spiffsFlash;
  for(unsigned fails:{1u,1000u})for(unsigned then:{0u,1u,2u}) {
    spiffsFlash=flash;coreErase();
    spiffsFlash.failWrites=fails;restartKeepingStorage(true);
    assert(bootFrom.nvsLost && holds("NVS erased, the log refusing a write",3,9300));
    if(then==2)powerOff();  // the log still refusing: NVS holds the copies
    spiffsFlash.failWrites=0;
    if(then==1){passes(HISTORY_COALESCE_MS+1000);assert(!historyUnsaved() && !bestsUnsaved());}
    restartKeepingStorage();assert(!bootFrom.nvsLost && holds("NVS erased, the log refusing a write, the next boot",3,9300));
  }
  historyLog=HistoryLog::Store<NorFlash>{};
  std::cout<<"PASS: NVS erased by the core while the log refuses writes: its history and bests load, that boot and the next\n";
}

// The log's history is there (the scan read it) but does not load: no memory,
// or the flash stops answering. NVS's older copy shows meanwhile; nothing is
// saved over the log's until it loads, and pulls taken meanwhile go after it.
static void historyLogUnread() {
  threeSessions();const auto nvs=Preferences::data;const auto flash=spiffsFlash;
  const auto again=[&](void (*fault)()){Preferences::data=nvs;spiffsFlash=flash;beforeHistoryPick=fault;restartKeepingStorage();beforeHistoryPick=nullptr;};
  const auto rpms=[]{std::vector<float> v;for(unsigned i=0;i<practice.size();++i)v.push_back(practice.recent(i)->rpm);return v;};
  // No memory for it, once.
  again([]{failNews=1;});failNews=0;passes(HISTORY_COALESCE_MS+1000);
  assert(holds("no memory to load the log's history",3,9300));
  restartKeepingStorage();assert(holds("no memory to load the log's history, the next boot",3,9300));
  // The flash not answering, then again: loaded at the next idle moment.
  again([]{spiffsFlash.failReads=1000;});assert(practice.size()==2);
  spiffsFlash.failReads=0;passes(HISTORY_COALESCE_MS+1000);assert(holds("the log's history unread at boot",3,9300));
  restartKeepingStorage();assert(holds("the log's history unread at boot, the next boot",3,9300));
  // With pulls before it answers: the log's three, then these two, in a session of their own.
  again([]{spiffsFlash.failReads=1000;});
  pull();passes(1700);pull();passes(1700);assert(practice.size()==4);const auto taken=rpms();
  spiffsFlash.failReads=0;passes(HISTORY_COALESCE_MS+1000);assert(holds("pulls while the log's history was unread",5,9300));
  {const auto all=rpms();assert(all[0]==taken[0] && all[1]==taken[1] && practice.recent()->number==5);
   assert(practice.session()->count==2 && practice.session(1)->count==3);}
  pull();passes(1700);assert(practice.size()==6);passes(HISTORY_COALESCE_MS+1000);
  restartKeepingStorage();assert(holds("pulls while the log's history was unread, the next boot",6,9300));
  // Never answering: a power-off is held back as for any refused save, then goes ahead; NVS keeps the
  // copy the log's stamp names, so the next boot still loads the log's.
  again([]{spiffsFlash.failReads=100000;});shutdownSaves={};
  powerOff();  // nothing new: nothing to wait for
  pull();passes(1700);
  for(unsigned n=1;n<ShutdownSaveGuard::LIMIT;++n)assert(flushForShutdown(millis(),snap(),ShutdownWhy::Sleep)==ShutdownFlush::SaveFailed);
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::Sleep)==ShutdownFlush::Ready && acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  spiffsFlash.failReads=0;shutdownSaves={};
  restartKeepingStorage();assert(holds("the log's history unread to the end, the next boot",3,9300));
  historyLog=HistoryLog::Store<NorFlash>{};
  std::cout<<"PASS: a history in the log that does not load at boot is never saved over; it loads at the next idle moment, before the pulls taken meanwhile\n";
}

// NVS looks as if it held nothing for a while: lookups that fail say so. That
// is no Wipe all: the log's records stay, and so do Training's.
static void nvsLookupsFail() {
  using HistoryLog::Source;
  threeSessions();const auto nvs=Preferences::data;const auto flash=spiffsFlash;
  for(const char *space:{"ll-practice","ll-bests"})for(bool allBoot:{false,true}) {
    boot();Preferences::data=nvs;spiffsFlash=flash;
    Preferences::lostPrefix=space;Preferences::lostLookups=100000;restartKeepingStorage(true);
    if(!allBoot)Preferences::lostLookups=0;
    const std::string when=std::string(space)+" lookups failing "+(allBoot?"all boot":"at boot");
    assert(holds(when.c_str(),3,9300));
    loggedSession(9400);powerOff();Preferences::lostLookups=0;
    restartKeepingStorage();assert(holds((when+", the next boot").c_str(),4,9400));
  }
  // The same boot after a Wipe all on an older firmware loads none, as before.
  Preferences::data=nvs;spiffsFlash=flash;eraseSpace("ll-practice");eraseSpace("ll-bests");
  restartKeepingStorage();assert(bootFrom.history.from==Source::None && bootFrom.bests.from==Source::None && !practice.size());
  historyLog=HistoryLog::Store<NorFlash>{};
  // Training's stars and targets, looked up in vain at boot.
  boot();directWrites=true;
  const auto &flat=Training::drill(1);Training::Progress stars;stars.base=9000;stars.finish(3,3);Training::Setup targets;targets.stepTilt(flat,false);
  assert(TrainingSetting::save(prefs,stars) && TrainingSetupSetting::save(prefs,targets));directWrites=false;
  Preferences::lostPrefix="launchlab-minitraining";Preferences::lostLookups=100000;loadTrainingProgress();loadTrainingSetup();Preferences::lostLookups=0;
  trainingProgress.finish(5,1);controls.openDrill(Training::drillIndex(7));settingsSave.mark(SettingsSave::Training|SettingsSave::TrainingSetup);passes(1000);
  {Training::Progress p;Training::Setup s;assert(TrainingSetting::load(prefs,p) && TrainingSetupSetting::load(prefs,s) && !settingsSave.pending());
   if(p.stars(3)!=3 || !s.moved(flat))std::cout<<"Training lookups failing at boot: "<<p.stars(3)<<" of 3 stars, targets "<<(s.moved(flat)?"kept":"gone")<<"\n";
   assert(p.stars(3)==3 && p.base==9000 && p.stars(5)==1 && s.moved(flat) && s.last==7);}
  std::cout<<"PASS: NVS lookups that fail at boot are not taken for a wipe: history, bests, stars and targets stay\n";
}

// The last pull before a quick power-off is in NVS alone. Its slot does not
// read at boot: it is asked again before the next pull gets its number, and
// before anything is saved, so neither goes over the other.
static void takePull(){const uint32_t before=practice.generation();pull();while(practice.generation()==before)pass();}  // as it is numbered, before anything else runs
static void lastPullNvsUnread() {
  threeSessions();
  pull();passes(1700);assert(personalBests.observe(0,0,true,99400) && practice.size()==4);const float last=practice.recent()->rpm;
  powerOff();const auto nvs=Preferences::data;const auto flash=spiffsFlash;
  for(const char *slot:{"0","1"})for(bool closed:{false,true})for(unsigned then:{0u,1u,2u}) {
    const std::string when=std::string("the last pull's NVS slot ")+slot+(closed?" unread, no log":" unread")+(then==0?", then a pull":then==1?", then idle":", then a power-off");
    boot();Preferences::data=nvs;spiffsFlash=flash;
    // One slot of each record, for as long as the boot lasts.
    for(const char *key:{"ll-practicehistory","ll-bestsbest"})Preferences::zeroLengthKeys.insert(std::string(key)+slot);
    if(closed){practice={};personalBests={};practiceStore=PracticeStore{};bestStore={};practiceStore.begin(practice);loadBests();pickLoggedHistory();}
    else {const auto zero=Preferences::zeroLengthKeys;beforeZero=&zero;restartKeepingStorage();beforeZero=nullptr;}
    Preferences::zeroLengthKeys.clear();
    if(then==0) {
      takePull();
      if(practice.recent()->number!=5)std::cout<<when<<": the pull is number "<<practice.recent()->number<<" of 5\n";
      assert(practice.recent()->number==5 && practice.recent(1)->rpm==last);passes(1700);
    }
    else if(then==1){personalBests.observe(1,1,true,5000);passes(HISTORY_COALESCE_MS+1000);}
    powerOff();
    if(closed){practice={};personalBests={};practiceStore=PracticeStore{};bestStore={};assert(practiceStore.begin(practice));loadBests();}
    else restartKeepingStorage();
    assert(holds(when.c_str(),then?4:5,99400));
  }
  historyLog=HistoryLog::Store<NorFlash>{};
  std::cout<<"PASS: the last pull and best before a quick power-off, in an NVS slot that does not read at boot, are there before the next pull is numbered and after it is saved\n";
}

// NVS does not open one of the namespaces at boot, for a try or for all of
// setup: what it holds alone is there before the next pull is numbered.
static void storeDoesNotOpen() {
  threeSessions();
  pull();passes(1700);assert(personalBests.observe(0,0,true,99400) && practice.size()==4);const float last=practice.recent()->rpm;
  powerOff();const auto nvs=Preferences::data;const auto flash=spiffsFlash;
  for(const char *space:{"ll-practice","ll-bests"})for(unsigned fails:{1u,1000u}) {
    const std::string when=std::string(space)+" not opening "+(fails==1?"once":"at boot");
    boot();Preferences::data=nvs;spiffsFlash=flash;
    Preferences::failOpenSpace=space;beforeOpens=fails;restartKeepingStorage();beforeOpens=0;
    // A single failure is nothing the player sees.
    assert(fails>1 || holds(when.c_str(),4,99400));
    Preferences::failOpens=0;takePull();
    if(practice.recent()->number!=5)std::cout<<when<<": the pull is number "<<practice.recent()->number<<" of 5\n";
    assert(practice.recent()->number==5 && practice.recent(1)->rpm==last && personalBests.rpm[0]==99400);
    passes(1700);powerOff();restartKeepingStorage();assert(holds((when+", the next boot").c_str(),5,99400));
  }
  historyLog=HistoryLog::Store<NorFlash>{};
  std::cout<<"PASS: an NVS namespace that does not open at boot is opened again before the next pull is numbered\n";
}

// Wipe all on an older firmware, and NVS does not say at once that it is
// empty: what loads meanwhile goes again, but not the pulls taken since.
static void wipeConfirmedLate() {
  using HistoryLog::Source;
  threeSessions();powerOff();const auto nvs=Preferences::data;const auto flash=spiffsFlash;
  const auto wiped=[&](unsigned fails) {
    boot();Preferences::data=nvs;spiffsFlash=flash;eraseSpace("ll-practice");eraseSpace("ll-bests");
    Preferences::failCounts=fails;restartKeepingStorage();Preferences::failCounts=0;
  };
  const auto gone=[](const char *when,unsigned pulls,float best) {
    if(practice.size()!=pulls || personalBests.rpm[0]!=best)std::cout<<when<<": "<<practice.size()<<" pulls and a best of "<<personalBests.rpm[0]<<" after a Wipe all\n";
    assert(practice.size()==pulls && personalBests.rpm[0]==best);
  };
  wiped(1);gone("one count that fails",0,0);restartKeepingStorage();gone("one count that fails, the next boot",0,0);
  for(unsigned pulls:{0u,1u}) {
    wiped(1000);assert(bootFrom.history.from==Source::Log && practice.size()==3);
    // One before NVS answers, one that asks it.
    if(pulls) {
      Preferences::failCounts=1000;pull();passes(1700);personalBests.observe(1,1,true,8000);assert(practice.size()==4 && personalBests.rpm[3]==8000);
      Preferences::failCounts=0;pull();passes(1700);
    }
    else assert(resolveUnread());
    const unsigned all=pulls?2:0;const float set=pulls?8000:0;
    gone("the wipe confirmed later",all,0);assert(personalBests.rpm[3]==set && (!pulls || practice.recent()->number==2));
    restartKeepingStorage();gone("the wipe confirmed later, the next boot",pulls,0);  // power lost before a save: the log had the first
    if(pulls)continue;
    takePull();powerOff();restartKeepingStorage();gone("a pull after it",1,0);
  }
  wiped(1000);Preferences::failCounts=1000;takePull();Preferences::failCounts=0;powerOff();
  gone("the wipe confirmed at a power-off",1,0);restartKeepingStorage();gone("the wipe confirmed at a power-off, the next boot",1,0);
  historyLog=HistoryLog::Store<NorFlash>{};
  std::cout<<"PASS: a Wipe all on an older firmware that NVS confirms only later still leaves nothing but the pulls since\n";
}

// The power log at boot: a lookup or a read NVS fails once does not put the
// history log's older copy over its newer one, and a copy it cannot read is kept.
static void powerLogAtBoot() {
  using Log=HistoryLog::Store<NorFlash>;using HistoryLog::Source;
  boot();spiffsFlash=NorFlash{};historyLog=Log{};assert(historyLog.open(spiffsFlash)==Log::Log::Open::Formatted);
  PowerDiagnostics::Image older,newer;PowerDiagnostics::fresh(older);older.boots=3;older.checksum=PowerDiagnostics::hash(older);newer=older;
  PowerDiagnostics::append(newer,PowerDiagnostics::Sample,3700,0,100,240);
  assert(historyLog.savePower(older,older.checksum));
  directWrites=true;powerPrefs.begin("ll-power",false);assert(powerPrefs.putBytes("log",&newer,sizeof(newer))==sizeof(newer));directWrites=false;
  const auto start=[&](const char *what) {
    powerLogReady=false;powerMirror=0;powerPrefs=Preferences{};loadPowerLog();
    Preferences::lostLookups=Preferences::failReads=0;Preferences::failReadPrefix.clear();
    if(powerLog.checksum!=newer.checksum)std::cout<<what<<": the older power log is used, and would be written over the newer one\n";
    assert(powerLogReady && powerLog.checksum==newer.checksum && powerMirror==newer.checksum && bootFrom.power==Source::Nvs);
  };
  start("no fault");
  for(unsigned n:{1u,2u}){Preferences::lostPrefix="ll-powerlog";Preferences::lostLookups=n;start("a lookup that fails");}
  Preferences::failReadPrefix="ll-powerlog";Preferences::failReads=1;start("a read that fails");
  // Never readable: the log's shows, and nothing is written over NVS's.
  Preferences::zeroLengthKeys.insert("ll-powerlog");powerPrefs=Preferences{};powerMirror=0;loadPowerLog();
  assert(!powerLogReady && powerLog.checksum==older.checksum && bootFrom.power==Source::Log);
  Preferences::zeroLengthKeys.clear();
  // None in NVS, and it says so: the log's is used and NVS may be written.
  Preferences::data.erase("ll-powerlog");assert(historyLog.savePower(older,HistoryLog::NOT_MIRRORED));
  powerPrefs=Preferences{};powerMirror=0;loadPowerLog();assert(powerLogReady && powerLog.checksum==older.checksum && bootFrom.power==Source::Log);
  historyLog=Log{};
  std::cout<<"PASS: the power log NVS holds is read again before the history log's older copy is used\n";
}

// The log's bests are there and do not load at boot: NVS's older ones show,
// and never go over them.
static void bestsLogUnread() {
  threeSessions();const auto nvs=Preferences::data;const auto flash=spiffsFlash;
  for(unsigned then:{0u,1u,2u}) {
    Preferences::data=nvs;spiffsFlash=flash;
    beforeBestsPick=[]{spiffsFlash.failReads=3;};restartKeepingStorage();beforeBestsPick=nullptr;
    assert(practice.size()==3 && personalBests.rpm[0]<9300);
    if(then==1)personalBests.observe(1,1,true,99000);  // set meanwhile, by another sensor and method
    if(then==2)powerOff();else passes(HISTORY_COALESCE_MS+1000);
    restartKeepingStorage();assert(holds("the log's bests unread at boot",3,9300));
    assert(then!=1 || personalBests.rpm[3]==99000);
  }
  historyLog=HistoryLog::Store<NorFlash>{};
  std::cout<<"PASS: bests in the log that do not load at boot are never saved over by the older ones in NVS\n";
}

// The log's history unread at boot, the flash answering soon after.
static void historyLogAnswersLate() {
  threeSessions();const auto nvs=Preferences::data;const auto flash=spiffsFlash;
  const auto again=[&]{Preferences::data=nvs;spiffsFlash=flash;beforeHistoryPick=[]{spiffsFlash.failReads=1000;};restartKeepingStorage();beforeHistoryPick=nullptr;assert(practice.size()==2);};
  // By the first pull: that pull is told its own number, not the one a saved pull has.
  again();spiffsFlash.failReads=0;takePull();
  if(practice.recent()->number!=4)std::cout<<"the log's history unread at boot: the next pull is told number "<<practice.recent()->number<<", the log has 3\n";
  assert(practice.recent()->number==4);
  // By a power-off right after a pull: the copy an older firmware reads is written too.
  again();pull();passes(1700);spiffsFlash.failReads=0;powerOff();
  {PracticeStore older;PracticeHistory read;assert(older.begin(read));
   if(read.size()!=4)std::cout<<"the log's history read again at power-off: NVS holds "<<read.size()<<" of 4 pulls\n";
   assert(read.size()==4 && !practiceStore.pending(practice));}
  historyLog=HistoryLog::Store<NorFlash>{};
  std::cout<<"PASS: a history the log gives again after boot is there before the next pull is numbered, and in NVS after a power-off\n";
}

static void sensorFaultHistory() {
  // After a pull, the sensor signal drops to the low rail (CHECK SENSOR). The
  // detector holds in Hold indefinitely; history still flushes once quiet.
  boot();pull();passes(1700);assert(practice.size()==1 && practiceStore.pending(practice));
  passes(2000,0);assert(snap().signalFault && snap().phase==D::Phase::Hold);
  passes(HISTORY_COALESCE_MS+1000,0);
  assert(!practiceStore.pending(practice) && saveCount==1 && snap().signalFault);
  // Restored signal resumes measurement.
  passes(1200);pull();passes(1700);assert(practice.size()==2);
  std::cout<<"PASS: history pending during a sensor fault is flushed through an idle checkpoint\n";
}
'''

main = r'''
int main() {
  trainingSetupSaves();
  freshEdgeAtApply();imuVeto();shakeWakeSave();compassSave();splashSave();batteryIconSave();minRpmSave();applyDuringPull();lostReplies();usbDeviceSettings();shutdownFlush();startMarkSaves();logoRequests();themeRequests();milestoneRequests();milestoneImport();effectSetRequests();nvsReserve();historyLogSaves();bestBesideRefusedHistory();battleRecordSaves();historyLogNvsRefused();historyLogNvsErased();historyLogNvsLost();historyNvsUnread();historyDisownRefused();historyLogUnread();nvsLookupsFail();lastPullNvsUnread();storeDoesNotOpen();wipeConfirmedLate();powerLogAtBoot();bestsLogUnread();historyLogAnswersLate();trainingUnread();sensorFaultHistory();
}
'''

def setup_lines(name, start, end):
    """setup()'s own lines that load a record, as a function."""
    begin = source.rindex('\n', 0, source.index(start)) + 1
    return f'static void {name}(){{\n' + source[begin:source.index(end, begin) + len(end)] + '\n}'


functions = '\n'.join([
    'static Preferences powerPrefs;static PowerDiagnostics::Image powerLog;static bool powerLogReady=false;',
    setup_lines('loadTrainingProgress', '  if(!TrainingSetting::load(', '\n'),
    setup_lines('loadTrainingSetup', '  if(!TrainingSetupSetting::load(', 'savedTraining=controls.training;'),
    # The start-mark reference: real, so its NVS writes meet the same checkpoint rule.
    statement('static StartMarkReference::Reference startMarks;'), statement('static bool startMarksDirty=false;'),
    function('optionalRoom', 'NvsBudget::Room'),
    statement('static constexpr const char *START_MARKS_KEY='), function('noteStartMark'), function('saveStartMarks'),
    function('quietImuForFlash', 'bool'), function('previewSetting'),
    function('trainingSetupChanged', 'bool'), function('saveTrainingSetup', 'bool'), function('writeSettings'),
    function('saveSettings'), function('applySetting', 'bool'), function('commitSetting'), function('saveHistory'),
    function('saveRivals'),
    function('releaseOrphanCheckpoint'), function('logWearPull'), result_page(source)+function('routeEvent', 'bool'), shutdown_flush(), function('disownLostNvs'), function('pickLoggedBests'), function('pickLoggedHistory'), function('resolveUnread', 'bool'),
    setup_lines('loadBests', 'bestStore.begin(personalBests,', '  pickLoggedBests();'),
    function('pickLoggedPower'), function('loadPowerLog'),
    function('themeReply'), function('themesChanged'), function('selectTheme'), function('finishThemeRequest'), function('finishLogoRequest'),
    function('milestoneReply'), function('*milestoneStoreName', 'const char'),
    function('finishMilestoneRequest'),
    function('*effectSetStoreName', 'const char'), statement('static constexpr unsigned EFFECT_SET_NEEDED_ENTRIES'),
    function('effectSetNeededEntries', 'unsigned'),
    function('*effectSetFields', 'const char'), function('effectSetChanged'), function('finishEffectSetRequest', 'bool'),
])
# pollMilestoneRequest hands a completed transfer to the effect set first, as uTransfer() does.
assert 'case DeviceBackup::TransferEvent::Complete:if(!finishEffectSetRequest(s))finishMilestoneRequest(s);break;' in source
with tempfile.TemporaryDirectory(prefix='launchlab-save-paths-') as temp:
    build = pathlib.Path(temp)
    cpp = build / 'save_paths.cpp'
    exe = build / 'save_paths'
    cpp.write_text(prefix + glue(source, boot_pick=True) + functions + tests + main)
    here = pathlib.Path(__file__).resolve().parent
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++17', '-O1', '-g', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-I' + str(here / 'fakes/acquisition_host'), '-I' + str(here / 'fakes'),
                    '-I' + str(args.firmware / 'LaunchLabMini'), '-I' + str(args.firmware / 'LaunchLabRpm'),
                    str(cpp), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True, timeout=120)

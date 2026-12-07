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
from history_log_glue import glue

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


def boot_from():
    start = source.index('static struct {HistoryLog::Source history')
    return source[start:source.index('} bootFrom;', start) + len('} bootFrom;')]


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
#include "device_backup.h"
#include <cassert>
#include <iostream>
#define LOOP_HELPER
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
static Training::Progress trainingProgress;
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
static ThemeStore themeStore;static DeviceBackup::LineReceiver<(Themes::Request::BYTES+2)/3*4> themeRx;
// Milestone requests (USB U): the real receiver, record and store.
static Milestones::Config milestones;static MilestoneStore milestoneStore;
static DeviceBackup::LineReceiver<(Milestones::Request::BYTES+2)/3*4> milestoneRx;
// Effect set requests (USB U op 3): the same receiver, the real record and store.
static EffectSet::Config effectSet;static AppearanceStore<EffectSet::Config> effectSetStore;
static Appearance::Effect upcomingEffect=Appearance::Effect::Off;
static unsigned freeEntries=158;static bool nvsAvailable(unsigned &available){available=freeEntries;return true;}
static void cancelSettingEdit(){if(controls.page==Controls::Page::Edit)controls.page=Controls::Page::Settings;}
static void prepareMotion(const Snapshot&,bool=true){lastAcceptedAt=millis();}static void logLaunchMetrics(const Snapshot&){}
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
  while(acquisition.takeEvent(event))
    if(practice.accept(event.launches,event.valid,event.resultRpm,millis())){lastAcceptedAt=millis();if(!historyPendingSince)historyPendingSince=lastAcceptedAt;}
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
  batteryIcon=BatteryIconSetting::DEFAULT_ON;bluetoothOn=BluetoothSetting::DEFAULT_ON;battlesOn=BattlesSetting::DEFAULT_ON;battleMatchTo=Battle::MATCH_SHORT;minRpmSteps=MinRpm::DEFAULT_STEPS;
  rivals={};loggedRivals=0;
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
  // The match length shares the byte, saved the same way.
  battleMatchTo=Battle::MATCH_LONG;settingsSave.mark(SettingsSave::Battles);
  passes(1000);assert(!settingsSave.pending() && stored(BattlesSetting::KEY)==BattlesSetting::LONG_MATCH && running());
  {bool on=true;uint8_t to=0;assert(BattlesSetting::load(prefs,on,to) && !on && to==Battle::MATCH_LONG);}
  // Training's record (the power base, each drill's best) is saved the same
  // way: in a checkpoint, read back whole, and a newer set replaces it.
  boot();trainingProgress={};assert(!prefs.isKey(TrainingSetting::KEY));
  trainingProgress.setBase(8424);trainingProgress.finish(3,2);settingsSave.mark(SettingsSave::Training);
  passes(1000);assert(!settingsSave.pending() && prefs.getBytesLength(TrainingSetting::KEY)==Training::Progress::IMAGE_BYTES && running());
  {Training::Progress read;assert(TrainingSetting::load(prefs,read) && read==trainingProgress && read.base==8424 && read.stars(3)==2 && read.sets[3]==1);}
  trainingProgress.finish(3,3);trainingProgress.finish(9,1);settingsSave.mark(SettingsSave::Training);
  passes(1000);assert(!settingsSave.pending() && running());
  {Training::Progress read;assert(TrainingSetting::load(prefs,read) && read==trainingProgress && read.stars(3)==3 && read.sets[3]==2 && read.stars(9)==1);}
  // A record this firmware cannot read is kept, and play starts from nothing.
  {uint8_t later[Training::Progress::IMAGE_BYTES]={};later[0]=Training::Progress::VERSION+1;later[1]=0x10;later[2]=0x27;
   directWrites=true;assert(prefs.putBytes(TrainingSetting::KEY,later,sizeof(later))==sizeof(later));directWrites=false;
   Training::Progress read;read.setBase(5000);assert(!TrainingSetting::load(prefs,read) && !read.base);
   uint8_t kept[sizeof(later)];assert(prefs.getBytes(TrainingSetting::KEY,kept,sizeof(kept))==sizeof(kept) && !memcmp(kept,later,sizeof(later)));}
  std::cout<<"PASS: battle records go to the history log alone, in a pause after the pull with the ADC sampling throughout (no checkpoint, no NVS); "
             "a refused write is retried and never holds up power-off; with the log closed nothing is saved or waited for\n";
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
static void restartKeepingStorage() {
  using Log=HistoryLog::Store<NorFlash>;
  const auto nvs=Preferences::data;const auto spaces=Preferences::spaces;boot();Preferences::data=nvs;Preferences::spaces=spaces;
  historyLog=Log{};assert(historyLog.open(spiffsFlash)==Log::Log::Open::Ready);
  disownLostNvs(Preferences::spaces.empty());
  practice={};personalBests={};practiceStore=PracticeStore{};bestStore={};
  saveError=!practiceStore.begin(practice);
  const bool bestsInNvs=bestStore.begin(personalBests,"ll-bests","best0","best1") && bestStore.present();
  pickLoggedBests(bestsInNvs);pickLoggedHistory();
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
   restartKeepingStorage();assert(bootFrom.history==Source::Nvs && practice.size()==records+1);
   Preferences::data=nvs;}
  // Rolled back, Wipe all there, upgraded again: nothing comes back.
  eraseSpace("ll-practice");eraseSpace("ll-bests");
  restartKeepingStorage();
  if(practice.size())std::cout<<"wiped history resurrected: "<<practice.size()<<" records after Wipe all on the older firmware\n";
  assert(bootFrom.history==Source::None && bootFrom.bests==Source::None && practice.size()==0 && personalBests.rpm[0]==0);
  // The empty records went over the wiped ones: the next boot loads nothing either.
  restartKeepingStorage();
  assert(bootFrom.history==Source::Log && bootFrom.bests==Source::Log && practice.size()==0 && personalBests.rpm[0]==0);
  // NVS refuses the copies from the start (full): the log, saying NVS holds none, still loads.
  boot();spiffsFlash=NorFlash{};historyLog=Log{};assert(historyLog.open(spiffsFlash)==Log::Log::Open::Formatted);
  loggedHistory=practice.generation();loggedBests=personalBests.generation();
  loggedSession(9200);
  Preferences::failWrite=true;assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready);Preferences::failWrite=false;
  assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  restartKeepingStorage();
  assert(bootFrom.history==Source::Log && bootFrom.bests==Source::Log && practice.size()==1 && personalBests.rpm[0]>=9200);
  // An older copy in NVS and the next refused: NVS still at the mirrored generation, the log loads.
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready);  // NVS takes it now
  assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  loggedSession(9300);
  Preferences::failWrite=true;assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready);Preferences::failWrite=false;
  assert(acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  restartKeepingStorage();
  assert(bootFrom.history==Source::Log && practice.size()==2 && personalBests.rpm[0]>=9300);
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
  assert(bootFrom.nvsLost && bootFrom.history==Source::Log && bootFrom.bests==Source::Log && practice.size()==records && personalBests.rpm[0]>=9400);
  // The next boot (NVS no longer virgin, still without the copies) loads them too: they say NOT_MIRRORED now.
  restartKeepingStorage();
  assert(!bootFrom.nvsLost && bootFrom.history==Source::Log && practice.size()==records && personalBests.rpm[0]>=9400);
  // Power-off gives NVS its copies again, logged at once; an old firmware's Wipe all after that is noticed again.
  assert(flushForShutdown(millis(),snap(),ShutdownWhy::SideKey)==ShutdownFlush::Ready && acquisition.request(StickS3Acquisition::Action::CheckpointEnd));
  eraseSpace("ll-practice");eraseSpace("ll-bests");
  restartKeepingStorage();
  assert(bootFrom.history==Source::None && bootFrom.bests==Source::None && practice.size()==0);
  historyLog=Log{};
  std::cout<<"PASS: NVS erased whole by the core at boot (no namespace left) loads history and bests from the log, that boot and after; "
             "an old firmware's Wipe all, which leaves its namespaces, still loads none\n";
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
  freshEdgeAtApply();imuVeto();shakeWakeSave();batteryIconSave();minRpmSave();applyDuringPull();lostReplies();usbDeviceSettings();shutdownFlush();startMarkSaves();themeRequests();milestoneRequests();milestoneImport();effectSetRequests();nvsReserve();historyLogSaves();battleRecordSaves();historyLogNvsRefused();historyLogNvsErased();historyLogNvsLost();sensorFaultHistory();
}
'''

functions = '\n'.join([
    # The start-mark reference: real, so its NVS writes meet the same checkpoint rule.
    statement('static StartMarkReference::Reference startMarks;'), statement('static bool startMarksDirty=false;'),
    statement('static constexpr const char *START_MARKS_KEY='), function('noteStartMark'), function('saveStartMarks'),
    function('quietImuForFlash', 'bool'), function('previewSetting'), function('writeSettings'),
    function('saveSettings'), function('applySetting', 'bool'), function('commitSetting'), function('saveHistory'),
    function('saveRivals'),
    function('releaseOrphanCheckpoint'), function('logWearPull'), function('routeEvent', 'bool'), shutdown_flush(), boot_from(), function('disownLostNvs'), function('pickLoggedBests'), function('pickLoggedHistory'),
    function('themeReply'), function('themesChanged'), function('selectTheme'), function('finishThemeRequest'),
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
    cpp.write_text(prefix + glue(source) + functions + tests + main)
    here = pathlib.Path(__file__).resolve().parent
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++17', '-O1', '-g', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-I' + str(here / 'fakes/acquisition_host'), '-I' + str(here / 'fakes'),
                    '-I' + str(args.firmware / 'LaunchLabMini'), '-I' + str(args.firmware / 'LaunchLabRpm'),
                    str(cpp), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True, timeout=120)

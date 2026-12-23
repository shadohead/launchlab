#!/usr/bin/env python3
"""Run the sketch's USB restore (finishRestore) on the real stores, then boot.

The restore glue is extracted from the sketch; the stores, the history log on
a NOR flash fake, the backup codec and the setting records are the real
headers. Writes can be refused by key (a full NVS) and power can be cut after
any NVS write or flash program. A "boot" reloads every record the way setup()
does, including the history log's newest-wins pick (history_log.h).

What the device shows after a restore, whatever its outcome, must be what it
loads at the next boot, and a restore must be all or nothing as far as the
device shows: a failure leaves the device's own records, a success the
backup's. A power cut at any write must leave records that load.
"""
import pathlib
import subprocess
import tempfile

from history_log_glue import boot_from, function

TESTS = pathlib.Path(__file__).resolve().parent
SKETCH = TESTS.parent / 'LaunchLabMini'
SOURCE = (SKETCH / 'LaunchLabMini.ino').read_text()


def struct(source, name):
    start = source.index('struct ' + name + ' {')
    cursor = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[cursor] == '{') - (source[cursor] == '}')
        cursor += 1
    return source[start:source.index(';', cursor) + 1]


def restore_glue(source):
    """finishRestore and the helpers it calls, whichever the sketch has."""
    parts = []
    if 'struct RestoreEffects {' in source:
        parts.append(struct(source, 'RestoreEffects'))
    if 'static bool restoreLoaded(' in source:
        parts.append(function(source, 'restoreLoaded'))
    parts.extend(function(source, name) for name in ('startRestore', 'finishRestore', 'pollRestore'))
    return '\n'.join(parts)


PREFIX = r'''
#include "practice_store.h"
#include "appearance_store.h"
#include "motion_store.h"
#include "theme_store.h"
#include "milestone_store.h"
#include "effect_set.h"
#include "device_backup.h"
#include "history_log.h"
#include "rpm_estimator_setting.h"
#include "sensor_profile_setting.h"
#include "display_flip_setting.h"
#include "mount_orientation_setting.h"
#include "shake_wake_setting.h"
#include "compass_setting.h"
#include "battery_icon_setting.h"
#include "brightness.h"
#include "power_status.h"
#include "settings_save.h"
#include "nvs_budget.h"
#include "start_mark_reference.h"
#include "analog_tachometer.h"
#if __has_include("device_restore.h")
#include "device_restore.h"
#endif
#include "nor_flash.h"
#include "../../tools/fx/fx_compiler.h"
#include <cassert>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <map>
#include <new>
#include <string>
#include <vector>

// ---- power: a cut after `cutAt` more durable writes (NVS, flash, effects).
static long ops=0,cutAt=-1;static bool cut=false;
static bool durable(){++ops;if(cutAt>=0 && ops>cutAt)cut=true;if(cut)Preferences::failWrite=true;return !cut;}
struct CutFlash:NorFlash {
  bool write(uint32_t at,const void *data,size_t n){if(!durable())return false;return NorFlash::write(at,data,n);}
  bool erase(uint32_t at,size_t n){if(!durable())return false;return NorFlash::erase(at,n);}
};
using SpiffsFlash=CutFlash;
static SpiffsFlash spiffsFlash;static HistoryLog::Store<SpiffsFlash> historyLog;
static uint32_t loggedHistory=0,loggedBests=0;

// ---- the loaded-effects store (its own suites test it): slots in RAM.
template<class F> struct LoadedEffects {
  struct Store {
    enum class Result {Ok,Failed};
    bool open=true,formattable=true;
    bool isOpen()const{return open;}
    bool prepareStep(bool &failed){failed=!formattable;if(formattable)open=true;return true;}
  };
  Store store_;unsigned clears=0,writes=0;bool fail=false;std::map<unsigned,std::vector<uint8_t>> slots;
  Store &store(){return store_;}
  typename Store::Result restore(const DeviceBackup::Contents::Loaded *entries,unsigned count) {
    ++clears;if(!durable())return Store::Result::Failed;slots.clear();
    for(unsigned i=0;i<count;++i){++writes;if(fail || !durable())return Store::Result::Failed;
      const auto &e=entries[i];slots[e.slot]={e.file,e.file+e.fileBytes};}
    return Store::Result::Ok;
  }
};
static LoadedEffects<SpiffsFlash> effectStore;static LoadedEffects<SpiffsFlash> *loadedEffects=&effectStore;

// ---- the sketch's records and live values.
static Preferences prefs;
static PracticeHistory practice;static PracticeStore practiceStore;
static Appearance::Config appearance;static AppearanceStore<Appearance::Config> appearanceStore;
static Appearance::Bests personalBests;static AppearanceStore<Appearance::Bests> bestStore;
static LaunchMotion::Trace referenceMotion;static MotionStore motionStore;
static Themes::Library themeLibrary;static ThemeStore themeStore;
static Milestones::Config milestones;static MilestoneStore milestoneStore;
static EffectSet::Config effectSet;static AppearanceStore<EffectSet::Config> effectSetStore;
static InactivityTimer inactivity;static uint8_t brightnessPercent=Brightness::DEFAULT_PERCENT;
static RpmEstimator::Mode rpmEstimator=RpmEstimator::DEFAULT_MODE;
static StickS3SensorProfile::Mode sensorProfile=StickS3SensorProfile::DEFAULT_MODE;
// Analysis: a running recording or an unsaved archive refuses a restore.
static struct {bool on=false;bool running()const{return on;}}analysis;
static bool calibrationPending=false;static bool calibrationNeedsSave(){return calibrationPending;}
static bool displayFlipped=false,shakeToWake=true,batteryIcon=true,motionPending=false,dirty=false;
static uint8_t minRpmSteps=MinRpm::DEFAULT_STEPS;
static Training::Progress trainingProgress;
static MountOrientation::Mode mountMode=MountOrientation::Mode::Top;

// ---- the loop's surroundings.
struct Snapshot {AnalogTachometer::Phase phase=AnalogTachometer::Phase::Ready;uint32_t launches=0;};
enum class Action {IdleCheckpointBegin,CheckpointEnd};
static struct {bool suspended=false;
  bool request(Action a,uint32_t=0){suspended=a==Action::IdleCheckpointBegin;return true;}} acquisition;
static std::vector<std::string> lines;
static struct {
  std::string input;size_t pos=0;
  bool available(){return pos<input.size();}
  char read(){return input[pos++];}
  void println(const char *s){lines.push_back(s);}
  void printf(const char *f,...){char b[512];va_list a;va_start(a,f);std::vsnprintf(b,sizeof(b),f,a);va_end(a);
    std::string s(b);if(!s.empty() && s.back()=='\n')s.pop_back();lines.push_back(s);}
} Serial;
namespace UsbTx {inline bool drain(uint32_t){return true;}}
static void delay(unsigned){}
static void heapStatus(){}
static unsigned restarts=0;static struct {void restart(){++restarts;}} ESP;
constexpr unsigned MALLOC_CAP_SPIRAM=1,MALLOC_CAP_8BIT=2;
static unsigned buffers=0;
static void *heap_caps_malloc(size_t n,unsigned){++buffers;return std::malloc(n);}
static void heap_caps_free(void *p){if(p){assert(buffers);--buffers;std::free(p);}}
static ShutdownSaveGuard restoreSaves;static uint8_t trainingProgressWaits=0;static bool saveError=false;
static uint32_t now=1000;
static uint32_t millis(){return now;}
// Choices a backup does not carry, still waiting for their save (settings_save.h, rival_book.h).
static BeyCompass::Mode compassMode=BeyCompass::Mode::Right;static bool rivalsPending=false;static SettingsSave settingsSave;
static void writeSettings() {
  assert(acquisition.suspended);const uint32_t items=settingsSave.pending();if(!items)return;
  uint32_t saved=0;
  if((items&SettingsSave::Compass) && CompassSetting::save(prefs,compassMode))saved|=SettingsSave::Compass;
  if((items&SettingsSave::Brightness) && prefs.putUChar(Brightness::KEY,brightnessPercent)==1)saved|=SettingsSave::Brightness;
  if((items&SettingsSave::Training) && TrainingSetting::save(prefs,trainingProgress))saved|=SettingsSave::Training;
  settingsSave.wrote(saved);
}
static bool nvsAvailable(unsigned &available){available=158;return true;}
static bool rivalsUnsaved(){return rivalsPending;}
static bool logRivals(){assert(acquisition.suspended);Battle::Book book;book.begin(7,3,2,6000,5900);if(!historyLog.saveRivals(book))return false;rivalsPending=false;return true;}
static struct {bool mid=false;void refused(uint32_t,bool inside){mid=inside;}}usbCommands;
'''

HARNESS = r'''
// ---- what the sketch's other paths do with these records.
// flushForShutdown's saves (power-off, sleep): the NVS mirror, and with the
// log open the log takes a copy NVS refuses.
static void powerOff() {
  const bool historyFailed=practiceStore.pending(practice) && (!practiceStore.ready() || !practiceStore.save(practice));
  const bool bestFailed=bestStore.pending(personalBests) && (!bestStore.ready() || !bestStore.save(personalBests));
  if((historyFailed || bestFailed) && historyLog.isOpen()){if(historyUnsaved())logHistory();if(bestsUnsaved())logBests();}
}
template<class T> static void fresh(T &t){t.~T();new(&t) T();}
static bool logOpen=true;
// setup()'s loads, in its order. `unread`: the flash does not answer for the log's bests (1), its history (2).
static void boot(unsigned unread=0) {
  cut=false;cutAt=-1;Preferences::failWrite=false;Preferences::failWritePrefixes.clear();spiffsFlash.restore();effectStore.fail=false;
  restarts=0;lines.clear();
  settingsSave={};rivalsPending=false;bootFrom={};restoreSaves={};trainingProgressWaits=0;
  fresh(historyLog);if(logOpen && historyLog.open(spiffsFlash)==HistoryLog::Store<SpiffsFlash>::Log::Open::Failed)std::abort();
  prefs.begin("launchlab-mini",false);
  uint8_t minutes=prefs.getUChar("sleep_min",InactivityTimer::DEFAULT_MINUTES);if(!inactivity.setMinutes(minutes))std::abort();
  Brightness::load(prefs,brightnessPercent);RpmEstimatorSetting::load(prefs,rpmEstimator);SensorProfileSetting::load(prefs,sensorProfile);
  DisplayFlipSetting::load(prefs,displayFlipped);MountOrientationSetting::load(prefs,mountMode);
  shakeToWake=true;ShakeWakeSetting::load(prefs,shakeToWake);batteryIcon=true;BatteryIconSetting::load(prefs,batteryIcon);MinRpmSetting::load(prefs,minRpmSteps);
  appearance={};fresh(appearanceStore);appearanceStore.begin(appearance,"ll-appearance","cfg0","cfg1");
  personalBests={};fresh(bestStore);
  bestStore.begin(personalBests,"ll-bests","best0","best1");
  if(unread&1)spiffsFlash.failReads=1000;
  pickLoggedBests();spiffsFlash.failReads=0;
  themeLibrary={};fresh(themeStore);themeStore.begin(themeLibrary);
  milestones={};fresh(milestoneStore);milestoneStore.begin(milestones);
  effectSet={};fresh(effectSetStore);effectSetStore.begin(effectSet,"ll-appearance","eset0","eset1",true);
  practice={};fresh(practiceStore);if(!practiceStore.begin(practice))std::abort();
  if(unread&2)spiffsFlash.failReads=1000;
  pickLoggedHistory();spiffsFlash.failReads=0;
  referenceMotion={};fresh(motionStore);motionStore.begin(referenceMotion);
}

static LaunchMotion::Trace trace(uint32_t number,float rpm) {
  LaunchMotion::Trace t;t.fused=true;t.quality=LaunchMotion::Quality::Valid;t.count=48;t.number=number;t.rpm=rpm;t.durationMs=400;t.gravity[2]=1;
  for(unsigned i=0;i<t.count;++i)t.points[i].ms=-500+int(i*1150/47);
  t.startLevel={StickS3Level::State::Valid,6,.2f,0};t.endLevel={StickS3Level::State::Valid,15,0,-.5f};
  return t;
}
static std::vector<uint8_t> effectFile(unsigned uid) {
  char text[200];std::snprintf(text,sizeof(text),"effect \"E%u\"\nuid %u\nduration 2000\nfallback \"Tidal\"\nframe {\n  dot(acx, ay1 + 20, accent, 1 - t/2)\n}\n",uid,uid);
  const auto r=FxCompiler::compile(text);if(!r.ok)std::abort();return r.bytes;
}
static const std::vector<uint8_t> deviceEffect=effectFile(21),backupEffect=effectFile(22);
static void pull(PracticeHistory &h,Appearance::Bests &b,float rpm){h.accept(h.size()+1,true,rpm,1000*(h.size()+1));b.observe(0,0,true,rpm);}

// The device's own state: 23 pulls around 8000 (20 mirrored to NVS at an
// earlier sleep, 22 in the log, the last only in RAM), a look, settings, one
// installed effect, no tilt reference and no custom themes.
struct State {
  PracticeHistory practice;Appearance::Config look;Appearance::Bests bests;bool motion=false;
  uint8_t minutes=0,brightness=0;bool flipped=false;
  void take(){practice=::practice;look=appearance;bests=personalBests;motion=referenceMotion.valid();
    minutes=inactivity.minutes();brightness=brightnessPercent;flipped=displayFlipped;}
};
static State device;
static void makeDevice(bool withLog) {
  logOpen=withLog;Preferences::data.clear();fresh(spiffsFlash);ops=0;
  effectStore.slots={{0,deviceEffect}};effectStore.clears=effectStore.writes=0;effectStore.store_={};
  boot();
  appearance.select(Appearance::Theme::Mint,Appearance::Effect(2));if(!appearanceStore.saveViewed(appearance))std::abort();
  inactivity.setMinutes(3);brightnessPercent=50;displayFlipped=true;
  if(prefs.putUChar("sleep_min",3)!=1 || prefs.putUChar(Brightness::KEY,50)!=1 || !DisplayFlipSetting::save(prefs,true))std::abort();
  for(unsigned i=0;i<20;++i)pull(practice,personalBests,8000+10*i);
  if(!practiceStore.save(practice) || !bestStore.save(personalBests))std::abort();
  if(withLog && !(logHistory() && logBests()))std::abort();
  for(unsigned i=0;i<2;++i) {
    pull(practice,personalBests,8200+10*i);
    if(withLog?!(logHistory() && logBests()):!(practiceStore.save(practice) && bestStore.save(personalBests)))std::abort();
  }
  pull(practice,personalBests,8300);
  device.take();
}
static DeviceBackup::Contents backup(bool effects) {
  DeviceBackup::Contents b;
  for(unsigned i=0;i<5;++i)pull(b.practice,b.bests,12000+10*i);
  b.look.select(Appearance::Theme::Classic,Appearance::Effect(4));
  b.hasMotion=true;b.motion=trace(5,12040);
  b.settings.sleepMinutes=7;b.settings.brightness=80;b.settings.flipped=false;
  if(effects){b.loadedCount=1;b.loaded[0]={2,backupEffect.data(),nullptr,uint16_t(backupEffect.size()),0};}
  return b;
}
static std::string restore(const DeviceBackup::Contents &c) {
  std::vector<uint8_t> sent(DeviceBackup::encodedBound(c));sent.resize(DeviceBackup::encode(c,"0.20.10-test",sent.data(),sent.size()));
  if(sent.empty())std::abort();
  lines.clear();Snapshot s;startRestore();
  if(restoreRx.active()){
    Serial.input.clear();Serial.pos=0;
    DeviceBackup::base64Lines(sent.data(),sent.size(),96,[](const char *line){Serial.input+=line;Serial.input+='\n';});
    Serial.input+=".\n";while(restoreRx.active())pollRestore(s);
  }
  assert(!buffers && !restoreRx.buffer());
  for(const auto &l:lines)if(l.rfind("RESTORE_OK",0)==0 || l.rfind("RESTORE_ERROR",0)==0)return l;
  return "none";
}

static bool deviceHistory(const PracticeHistory &h){return h.size()>=22 && h.recent() && h.recent()->rpm>=8000 && h.recent()->rpm<9000;}
static bool backupHistory(const PracticeHistory &h){return h.size()==5 && h.recent() && h.recent()->rpm==12040;}
static bool sameHistory(const PracticeHistory &a,const PracticeHistory &b){return a.size()==b.size() && a.recent()->rpm==b.recent()->rpm && a.sessions()==b.sessions();}
static bool sameBests(const Appearance::Bests &a,const Appearance::Bests &b){return std::equal(a.rpm,a.rpm+4,b.rpm);}
static bool deviceLook(){return appearance.theme==Appearance::Theme::Mint && appearance.effect==Appearance::Effect(2);}
static bool backupLook(){return appearance.theme==Appearance::Theme::Classic && appearance.effect==Appearance::Effect(4);}
static bool deviceSettings(){return inactivity.minutes()==3 && brightnessPercent==50 && displayFlipped;}
static bool backupSettings(){return inactivity.minutes()==7 && brightnessPercent==80 && !displayFlipped;}
// Settings are separate keys: each one is the device's or the backup's.
static bool eachSetting(){return (inactivity.minutes()==3 || inactivity.minutes()==7) && (brightnessPercent==50 || brightnessPercent==80);}
// The device's own records, all of them, and they agree with each other.
static bool deviceShown(){return sameHistory(practice,device.practice) && sameBests(personalBests,device.bests) && deviceLook() && deviceSettings() && !referenceMotion.valid();}
static bool backupShown(){return backupHistory(practice) && personalBests.rpm[0]==12040 && backupLook() && backupSettings() && referenceMotion.valid() && referenceMotion.number==5;}

static unsigned failures=0;
static void check(const char *what,bool ok,const std::string &detail="") {
  std::cout<<(ok?"ok   ":"FAIL ")<<what<<(detail.empty()?"":"  ["+detail+"]")<<"\n";
  if(!ok)++failures;
}
static std::string history(){char b[96];std::snprintf(b,sizeof(b),"history records=%u best_recent=%.0f generation=%u",practice.size(),
  practice.recent()?practice.recent()->rpm:0.0,unsigned(practice.generation()));return b;}

int main() {
  Snapshot idle;
  for(unsigned repeat=0;repeat<3;++repeat) {
    startRestore();assert(buffers==1);restoreRx.cancel();restoreRx.cancel();assert(!buffers && !restoreRx.active());
    startRestore();Serial.input="AB";Serial.pos=0;pollRestore(idle);now+=DeviceBackup::BufferReceiver::IDLE_MS;
    pollRestore(idle);assert(!buffers && usbCommands.mid && lines.back()=="RESTORE_ERROR reason=timeout written=0");
    for(const char *bad:{"*","QQ==\n.\n"}) {
      startRestore();Serial.input=bad;Serial.pos=0;pollRestore(idle);
      assert(!buffers && !restoreRx.active() && lines.back().find("RESTORE_ERROR")==0);
    }
    motionPending=true;assert(restore(backup(false))=="RESTORE_ERROR reason=busy written=0");motionPending=false;
  }
  Preferences::beforeWrite=[]{durable();};

  // 1. The reviewer's case, log closed (as before 0.18): bests are refused
  // after history was restored. The device keeps running on its own records;
  // at power-off and the next boot it must still have them.
  makeDevice(false);
  Preferences::failWritePrefixes={"ll-bestsbest"};
  std::string reply=restore(backup(false));
  check("log closed, bests refused: reported failed, nothing restored, no restart",reply.find("RESTORE_ERROR")==0 && reply.find("written=0")!=std::string::npos && !restarts,reply);
  check("log closed, bests refused: the device still shows its own records",deviceShown(),history());
  Preferences::failWritePrefixes.clear();powerOff();boot();
  check("log closed, bests refused: power-off then boot loads the device's own history, agreeing with its bests",deviceShown(),history());
  makeDevice(false);Preferences::failWritePrefixes={"ll-bestsbest"};restore(backup(false));boot();
  // Bests NVS refused stay pending, as any refused save does (the last pull's best is RAM's alone).
  check("log closed, bests refused: a power cut right after loads the device's own records",sameHistory(practice,device.practice) &&
        deviceLook() && deviceSettings() && !referenceMotion.valid() && personalBests.rpm[0]>=8200 && personalBests.rpm[0]<9000,history());

  // 1b. A running Analysis or its unsaved archive: refused before anything is written.
  for(int pending=0;pending<2;++pending) {
    makeDevice(true);analysis.on=!pending;calibrationPending=pending;
    reply=restore(backup(false));
    check(pending?"Analysis archive unsaved: restore refused, nothing written":"Analysis running: restore refused, nothing written",
          reply.find("RESTORE_ERROR reason=analysis_pending written=0")==0 && !restarts && deviceShown(),reply);
    analysis.on=false;calibrationPending=false;
  }

  // 2. Log open: the tilt reference is refused (a full NVS) after records
  // before it were written.
  makeDevice(true);
  Preferences::failWritePrefixes={"ll-motionref"};
  reply=restore(backup(false));
  check("motion refused: reported failed with nothing restored, no restart",reply.find("RESTORE_ERROR")==0 && reply.find("written=0")!=std::string::npos && !restarts,reply);
  Preferences::failWritePrefixes.clear();powerOff();boot();
  check("motion refused: power-off then boot loads every record of the device's own",deviceShown(),history());

  // 3. The variant: one pull after the failed restore, then a side-key
  // power-off before the log took it (log open: the restore failed before
  // history; log closed: after it).
  for(bool withLog:{true,false}) {
    makeDevice(withLog);
    Preferences::failWritePrefixes={withLog?"ll-motionref":"ll-bestsbest"};
    reply=restore(backup(false));Preferences::failWritePrefixes.clear();
    check(withLog?"one pull after a failed restore (log open): reported failed, no restart":"one pull after a failed restore (log closed): reported failed, no restart",
          reply.find("RESTORE_ERROR")==0 && !restarts,reply);
    pull(practice,personalBests,8400);device.take();powerOff();boot();
    check(withLog?"one pull after a failed restore (log open): power-off then boot keeps the pull and the device's history":
          "one pull after a failed restore (log closed): power-off then boot keeps the pull and the device's history",
          deviceShown() && practice.recent()->rpm==8400,history());
  }

  // 4. A full NVS with the log open: history and bests NVS mirrors are
  // refused, the log takes them; every other record fits. The restore succeeds.
  makeDevice(true);
  Preferences::failWritePrefixes={"ll-practicehistory","ll-bestsbest"};
  reply=restore(backup(false));
  check("full NVS, log open: RESTORE_OK and restart",reply.find("RESTORE_OK")==0 && restarts==1,reply);
  boot();
  check("full NVS, log open: the next boot loads the whole backup",backupShown(),history());
  check("full NVS, log open: NVS keeps the device's mirror, the log wins",practiceStore.savedGeneration()==20,std::to_string(practiceStore.savedGeneration()));

  // 5. A doomed restore does not rewrite the loaded effects; a retry that
  // succeeds replaces them once.
  makeDevice(true);
  Preferences::failWritePrefixes={"ll-motionref"};
  reply=restore(backup(true));
  check("refused restore: the loaded effects are untouched",effectStore.clears==0 && effectStore.writes==0 && effectStore.slots.count(0) && effectStore.slots.size()==1,
        "clears="+std::to_string(effectStore.clears)+" writes="+std::to_string(effectStore.writes));
  Preferences::failWritePrefixes.clear();
  reply=restore(backup(true));
  check("retry: RESTORE_OK, the effects replaced once",reply.find("RESTORE_OK")==0 && effectStore.clears==1 && effectStore.writes==1 &&
        effectStore.slots.size()==1 && effectStore.slots.count(2),reply);
  boot();check("retry: the next boot loads the backup",backupShown(),history());

  // 6. Effects that cannot be stored (the region holds a newer layout):
  // refused before anything is written.
  makeDevice(true);
  effectStore.store_.open=false;effectStore.store_.formattable=false;
  const auto before=Preferences::data;const auto flashBefore=spiffsFlash.bytes;
  reply=restore(backup(true));
  check("effects unavailable: refused, written=0, no restart",reply.find("RESTORE_ERROR")==0 && reply.find("written=0")!=std::string::npos && !restarts,reply);
  check("effects unavailable: NVS, the log and the effects unchanged",Preferences::data==before && spiffsFlash.bytes==flashBefore && effectStore.clears==0);
  effectStore.store_={};

  // 7. The loaded effects fail part way: what was replaced cannot come back,
  // so the device restarts and shows what storage holds; the records are its own.
  makeDevice(true);
  effectStore.fail=true;
  reply=restore(backup(true));
  check("effects fail: reported partial, restart",reply.find("RESTORE_ERROR")==0 && reply.find("written=partial")!=std::string::npos && restarts==1,reply);
  boot();
  check("effects fail: the next boot loads the device's own records",deviceShown(),history());

  // 8. A plain restore: the whole backup, and history agrees with bests.
  makeDevice(true);
  reply=restore(backup(false));
  check("plain restore: RESTORE_OK and restart",reply.find("RESTORE_OK")==0 && restarts==1,reply);
  boot();check("plain restore: the next boot loads the backup",backupShown(),history());

  // 8a. The compass turned and a battle won just before the restore, their saves
  // still waiting for a quiet moment: a backup carries neither, and the restart
  // after the restore must not lose them.
  {
    makeDevice(true);compassMode=BeyCompass::Mode::Left;settingsSave.mark(SettingsSave::Compass);rivalsPending=true;
    reply=restore(backup(false));boot();
    BeyCompass::Mode held;Battle::Book book;
    check("compass choice waiting for its save: there after the restore's restart",CompassSetting::load(prefs,held) && held==BeyCompass::Mode::Left,reply);
    check("battle record waiting for its save: there after the restore's restart",historyLog.loadRivals(book) && book.count()==1);
    check("both waiting: the backup is restored as well",backupShown(),history());
  }

  // 8a'. Their save fails. A fault that passes costs nothing: written again before
  // the restore. One that stays refuses the restore, which can be asked for again
  // and has the choice still in RAM; the third in a row goes ahead, or a unit whose
  // NVS takes nothing more could never be restored. What the backup replaces anyway
  // (the brightness) or carries holds nothing up.
  {
    BeyCompass::Mode held;Battle::Book book;
    const auto turn=[]{makeDevice(true);compassMode=BeyCompass::Mode::Left;settingsSave.mark(SettingsSave::Compass);};
    turn();Preferences::failWrites=1;reply=restore(backup(false));boot();
    check("compass choice refused once: there after the restore's restart",CompassSetting::load(prefs,held) && held==BeyCompass::Mode::Left && backupShown(),reply);
    turn();Preferences::failWritePrefixes={"launchlab-minibey_compass"};
    for(unsigned n=1;n<ShutdownSaveGuard::LIMIT;++n) {
      reply=restore(backup(false));
      check("compass choice refused: the restore too, nothing written",reply=="RESTORE_ERROR reason=choice_unsaved written=0" && !restarts && deviceShown() && !acquisition.suspended,reply);
    }
    auto again=[&]{Preferences::failWritePrefixes.clear();reply=restore(backup(false));const bool restored=reply.find("RESTORE_OK")==0;boot();return restored && backupShown();};
    check("compass choice taken again: restored, the choice kept",again() && CompassSetting::load(prefs,held) && held==BeyCompass::Mode::Left,reply);
    turn();rivalsPending=true;Preferences::failWritePrefixes={"launchlab-minibey_compass"};
    for(unsigned n=1;n<ShutdownSaveGuard::LIMIT;++n)restore(backup(false));
    const bool waited=!restarts;reply=restore(backup(false));
    check("compass choice refused for good: the restore goes ahead at the third",waited && reply.find("RESTORE_OK")==0 && restarts==1,reply);
    boot();check("compass choice refused for good: the battle record beside it is kept",historyLog.loadRivals(book) && book.count()==1 && backupShown());
    makeDevice(true);rivalsPending=true;spiffsFlash.failWrites=100;reply=restore(backup(false));spiffsFlash.failWrites=0;
    check("battle record refused: the restore too, nothing written",reply=="RESTORE_ERROR reason=battles_unsaved written=0" && !restarts && deviceShown(),reply);
    check("battle record taken again: restored, the record kept",again() && historyLog.loadRivals(book) && book.count()==1,reply);
    for(unsigned unread:{1u,2u}) {
      const std::string what=unread==1?"the log's bests":"the log's history";
      makeDevice(true);if(!logHistory() || !logBests())std::abort();
      boot(unread);device.take();spiffsFlash.failReads=1000;reply=restore(backup(false));spiffsFlash.failReads=0;
      check((what+" not loaded: the restore refused, nothing written").c_str(),reply=="RESTORE_ERROR reason=history_unread written=0" && !restarts && deviceShown(),reply);
      check((what+" loaded: restored").c_str(),again(),reply);
    }
    makeDevice(true);settingsSave.mark(SettingsSave::Training);Preferences::failWritePrefixes={"launchlab-minitraining"};reply=restore(backup(false));
    check("Training refused, a backup without it: the restore too, nothing written",reply=="RESTORE_ERROR reason=choice_unsaved written=0" && !restarts,reply);
    makeDevice(true);settingsSave.mark(SettingsSave::Brightness);Preferences::failWrites=1;reply=restore(backup(false));
    check("a setting the backup replaces, refused: restored",reply.find("RESTORE_OK")==0,reply);
    boot();
  }

  // 8a''. The start floor this unit's pulls set (start_mark_reference.h) is not in
  // the backup: learned since the last sleep, it is there after the restart too.
  for(bool refused:{false,true}) {
    makeDevice(true);startMarks.clear(uint8_t(sensorProfile));for(unsigned i=0;i<3;++i)startMarks.add(900);
    startMarksDirty=true;const float learned=startMarks.floor(80);
    if(refused)Preferences::failWrites=1;
    reply=restore(backup(false));boot();loadStartMarks();
    check(refused?"start marks NVS refused once: there after the restore's restart":"start marks learned since the last sleep: there after the restore's restart",
          startMarks.floor(80)==learned && learned==400 && backupShown(),std::to_string(startMarks.floor(80)));
  }

  // 8b. Training's record (format 8): restored with the rest; a restore NVS
  // refuses at it leaves the device's own, in RAM and in NVS.
  {
    Training::Progress own,theirs,held;own.setBase(9000);own.finish(0,2);theirs.setBase(12500);theirs.finish(1,3);
    auto c=backup(false);c.hasTraining=true;c.training=theirs;
    makeDevice(true);trainingProgress=own;if(!TrainingSetting::save(prefs,own))std::abort();
    Preferences::failWritePrefixes={"launchlab-minitraining"};reply=restore(c);Preferences::failWritePrefixes.clear();
    check("Training refused: reported failed, nothing restored, no restart",reply.find("RESTORE_ERROR")==0 && reply.find("record=training")!=std::string::npos &&
          reply.find("written=0")!=std::string::npos && !restarts && deviceShown(),reply);
    check("Training refused: NVS holds the device's own record",TrainingSetting::load(prefs,held) && held==own);
    makeDevice(true);trainingProgress=own;if(!TrainingSetting::save(prefs,own))std::abort();
    reply=restore(c);
    check("Training: RESTORE_OK and restart",reply.find("RESTORE_OK")==0 && restarts==1,reply);
    boot();check("Training: the next boot loads the backup's record with the rest",backupShown() && TrainingSetting::load(prefs,held) && held==theirs,history());
  }

  // 8c. The device's own Training record did not read at boot, so RAM has an empty
  // one: a restore that then fails puts back what NVS held, not the empty one.
  {
    Training::Progress own,theirs,held;own.setBase(9000);own.finish(0,2);theirs.setBase(12500);
    auto c=backup(false);c.hasTraining=true;c.training=theirs;
    for(bool answers:{true,false}) {
      makeDevice(true);if(!TrainingSetting::save(prefs,own))std::abort();
      trainingProgress={};trainingProgressWaits=3;Preferences::failWritePrefixes={"ll-motionref"};
      if(!answers)Preferences::zeroLengthKeys.insert("launchlab-minitraining");
      reply=restore(c);Preferences::failWritePrefixes.clear();Preferences::zeroLengthKeys.clear();
      check(answers?"Training unread at boot, a restore refused later: the device's own record is back":"Training still unread: the restore refused, the device's own record untouched",
            reply.find("written=0")!=std::string::npos && (answers || reply.find("reason=training_unread")!=std::string::npos) && !restarts && TrainingSetting::load(prefs,held) && held==own,reply);
    }
    trainingProgress={};
  }

  // 9. A power cut after every durable write of a restore, of one that fails
  // and rolls back, and of one whose effects fail: each record loads, and is
  // either the device's or the backup's.
  for(int mode=0;mode<3;++mode) {
    unsigned cuts=0,bad=0;
    for(long n=0;;++n) {
      makeDevice(true);
      if(mode==1)Preferences::failWritePrefixes={"ll-bestsbest","ll-motionref"};
      if(mode==2)effectStore.fail=true;
      cutAt=ops+n;restore(backup(true));
      const bool reached=cut;
      boot();++cuts;
      const bool records=(deviceHistory(practice) || backupHistory(practice)) && (deviceLook() || backupLook()) &&
        eachSetting() && practiceStore.ready() && !appearanceStore.damaged() && !bestStore.damaged() && !effectSetStore.damaged();
      if(!records){++bad;std::cout<<"  cut after "<<n<<" writes: "<<history()<<"\n";}
      if(!reached)break;
    }
    check(mode==0?"power cut at every write of a restore: every record loads":mode==1?"power cut at every write of a rolled-back restore: every record loads":
          "power cut at every write of a partial restore: every record loads",!bad,std::to_string(cuts)+" cuts");
  }

  if(failures){std::cout<<"FAIL: "<<failures<<" restore checks\n";return 1;}
  std::cout<<"PASS: restore all or nothing as the device shows it; refusals before effects; full NVS restores through the log; power cuts load\n";
}
'''

START_MARKS = SOURCE[SOURCE.index('static NvsBudget::Room optionalRoom('):SOURCE.index('static void loadStartMarks()')]
HELPERS = ('loadStartMarks', 'saveStartMarks', 'historyUnsaved', 'bestsUnsaved', 'logHistory', 'logBests', 'pickLoggedBests', 'pickLoggedHistory', 'resolveUnread')

with tempfile.TemporaryDirectory() as tmp:
    cpp = pathlib.Path(tmp) / 'restore.cpp'
    receiver = SOURCE[SOURCE.index('struct RestoreReceiver:'):SOURCE.index('static RestoreReceiver restoreRx;') + len('static RestoreReceiver restoreRx;')]
    cpp.write_text(PREFIX + boot_from(SOURCE) + START_MARKS + receiver + '\n' + '\n'.join(function(SOURCE, name) for name in HELPERS) + '\n' + restore_glue(SOURCE) + HARNESS)
    exe = pathlib.Path(tmp) / 'restore'
    subprocess.run(['c++', '-std=c++17', '-O1', '-g', '-DVQF_SINGLE_PRECISION', '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                    '-I' + str(TESTS / 'fakes'), '-I' + str(SKETCH), '-I' + str(SKETCH.parent / 'LaunchLabRpm'), str(cpp),
                    str(SKETCH / 'src/vqf/vqf.cpp'), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)

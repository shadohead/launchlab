#pragma once
#include <cstdint>

// Applied settings take effect in RAM at once; flash follows inside the next
// ADC checkpoint the optical owner grants. A refused checkpoint (a fresh
// optical edge from the button press itself, a capture, an IMU transfer that
// will not yield) or a failed write leaves the item pending: it is retried on
// its own and written again inside the shutdown checkpoint. Applying a setting
// never depends on catching an idle instant.
class SettingsSave {
public:
  // A write that fails RETRIES times in a row (a full NVS, an archive that
  // cannot take the packet) is not a passing fault. Each try stops sampling,
  // so the wait then doubles, up to five minutes; sleep still writes it once more.
  static constexpr uint32_t RETRY_MS=1000,FAILED_RETRY_MS=5000,LONGEST_RETRY_MS=300000;
  static constexpr unsigned RETRIES=3;
  // 32 bits since Min RPM (0.21.0) needed a seventeenth.
  enum Item:uint32_t {Sleep=1,Rpm=2,Brightness=4,Flip=8,Sensor=16,Appearance=32,Mount=64,Pin=128,ExtPower=256,Milestones=512,ShakeWake=1024,BatteryIcon=2048,
    Bluetooth=4096,Bonds=8192,Name=16384,PassConfirmed=32768,MinRpm=65536,
    AnalysisResult=131072,Battles=262144,Training=524288,Compass=1048576,TrainingSetup=2097152,Splash=4194304};
  // What every USB backup carries: a restore writes these over, saved or not.
  static constexpr uint32_t BACKED_UP=Sleep|Rpm|Brightness|Flip|Sensor|Appearance|Mount|ShakeWake|BatteryIcon|MinRpm;
  // Bit for a Controls::Setting row: Sleep, Rpm, Brightness, Flip, Sensor,
  // Theme, BestEffect, Celebrate, Sound, Mount, ShakeWake, then BatteryIcon,
  // Bluetooth, MinRpm, Compass and Splash after Wipe all and About, which save nothing. The
  // three appearance rows share a record; Celebrate is saved with the
  // milestone table.
  static uint32_t item(unsigned row) {
    static constexpr uint32_t items[]={Sleep,Rpm,Brightness,Flip,Sensor,Appearance,Appearance,Milestones,Appearance,Mount,ShakeWake,0,0,BatteryIcon,Bluetooth,MinRpm,Compass,Splash};
    return row<sizeof(items)/sizeof(items[0])?items[row]:0;
  }
  // The owner rechecks everything itself. This only skips a request it would
  // certainly refuse, so a busy optical signal does not cost an IMU quiet
  // window each retry. Hold and Settling wait too: a checkpoint restarts
  // their quiet second, which would lengthen the blind time after a pull. A
  // sensor fault holds Hold indefinitely and no pull can be measured then.
  static bool ownerIdle(bool ready,bool suspended,bool opticalIdle,bool signalFault) {
    return ready && !suspended && (opticalIdle || signalFault);
  }
  // A new choice is tried at the usual pace again.
  void mark(uint32_t items){if(items&~pending_)failures_=0;pending_|=items;}
  uint32_t pending()const{return pending_;}
  bool failed()const{return failed_;}
  // Whether the sensor should stay awake for the save: not for one that keeps failing.
  bool blocksIdle()const{return pending_ && failures_<RETRIES;}
  uint32_t retryMs()const {
    if(!failed_)return RETRY_MS;
    uint32_t wait=FAILED_RETRY_MS;
    for(unsigned n=RETRIES;n<failures_ && wait<LONGEST_RETRY_MS;++n)wait*=2;
    return wait<LONGEST_RETRY_MS?wait:LONGEST_RETRY_MS;
  }
  bool due(uint32_t now)const{return pending_ && (!tried_ || uint32_t(now-lastTry_)>=retryMs());}
  void attempted(uint32_t now){tried_=true;lastTry_=now;}
  void refused(){++refusals_;}
  // Called after writing inside a granted checkpoint. Once all is saved, the
  // next choice is written at once rather than after a retry interval.
  void wrote(uint32_t saved) {
    const bool some=pending_&saved;
    pending_&=uint32_t(~saved);failed_=pending_!=0;tried_=failed_;
    if(!failed_)failures_=0;else if(some)failures_=1;else if(failures_<255)++failures_;
    if(failed_)++errors_;else ++saves_;
  }
  uint32_t saves()const{return saves_;}
  uint32_t errors()const{return errors_;}
  uint32_t refusals()const{return refusals_;}
private:
  uint32_t pending_=0;
  uint32_t lastTry_=0,saves_=0,errors_=0,refusals_=0;
  bool tried_=false,failed_=false;uint8_t failures_=0;
};

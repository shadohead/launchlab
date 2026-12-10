#pragma once
#include <cstdint>

// USB SOF identifies a computer without requiring an open CDC reader. Retain
// that observed host across a bus suspend while checked PM1 VIN is present,
// for at most HOST_RETAIN_MS after its last SOF. PM1's VIN bit alone is not
// proof of a cable: on 2026-12-09 a production unit (0.22.1) read PWR_SRC
// 0x05 for all 92 s it spent on battery after being unplugged from a
// computer, and through 0.22.1 the remembered host then held sleep off until
// the cable came back (40 minutes on battery that morning). Without SOF there
// is no computer using the unit; past the bound it runs its ordinary battery
// timeout from the release edge.
// A charger at boot has no SOF and cannot establish remembered host identity.
class UsbHostAwake {
public:
  static constexpr uint32_t HOST_POLL_MS=250,POWER_POLL_MS=1000;
  static constexpr uint32_t POWER_STALE_MS=2000,UNKNOWN_GRACE_MS=2000;
  // Rides over a bus reset or a hub re-enumeration without a release edge; a
  // computer that sleeps or a pulled cable lets the battery timer run after it.
  static constexpr uint32_t HOST_RETAIN_MS=10000;
  static constexpr uint8_t VIN_MASK=1; // PM1 PWR_SRC 0x04 bit0, not charging.
  bool hostPollDue(uint32_t now)const{return !hostPolled_ || now-lastHostPoll_>=HOST_POLL_MS;}
  bool powerPollDue(uint32_t now)const {
    return (sof_ || remembered_) && (!powerPolled_ || now-lastPowerPoll_>=POWER_POLL_MS);
  }
  void sampleHost(uint32_t now,bool sof) {
    hostPolled_=true;lastHostPoll_=now;sof_=sof;
    if(sof) {
      lastSof_=now;expired_=false;
      // IDF initializes its connection monitor optimistically. Two positive
      // observations separated by 250ms reject that few-tick boot transient.
      if(!confirming_){confirming_=true;confirmAt_=now;}
      else if(now-confirmAt_>=HOST_POLL_MS)remembered_=true;
    } else {
      confirming_=false;
      // Forget the host, which also ends the once-a-second PM1 reads.
      if(remembered_ && now-lastSof_>=HOST_RETAIN_MS){remembered_=false;expired_=true;}
    }
  }
  // An attempt, including a mutex miss, consumes the one-second poll budget.
  // A read failure never masquerades as VIN absent. A remembered host survives
  // unknown status so a later successful read can recover after USB suspend.
  void samplePower(uint32_t now,bool ok,uint8_t bits) {
    powerPolled_=true;lastPowerPoll_=now;lastPowerReadOk_=ok;
    if(ok){powerKnown_=true;powerBits_=bits;lastGoodPower_=now;
      if(!(bits&VIN_MASK) && !sof_)remembered_=false;
    }
  }
  bool inhibited(uint32_t now)const {
    if(sof_)return true;
    if(!remembered_ || now-lastSof_>=HOST_RETAIN_MS)return false;
    if(powerKnown_ && now-lastGoodPower_<=POWER_STALE_MS)return powerBits_&VIN_MASK;
    // Bound uncertain keep-awake on battery after a power-bus failure.
    return now-lastSof_<UNKNOWN_GRACE_MS;
  }
  bool sof()const{return sof_;}
  bool remembered()const{return remembered_;}
  // A host forgotten at HOST_RETAIN_MS with no unplug seen: most likely a
  // computer asleep, or one PM1 still reads as 5VIN. Cleared by the next SOF.
  bool retainExpired()const{return expired_;}
  bool powerKnown(uint32_t now)const{return powerKnown_ && now-lastGoodPower_<=POWER_STALE_MS;}
  bool lastPowerReadOk()const{return lastPowerReadOk_;}
  uint8_t powerBits()const{return powerBits_;}
  const char *reason(uint32_t now)const {
    if(sof_)return "usb_host";
    if(inhibited(now))return powerKnown(now)?"host_seen_vin_present":"host_power_unknown_grace";
    if(expired_ || (remembered_ && now-lastSof_>=HOST_RETAIN_MS))return "host_retain_expired";
    return remembered_?"host_power_unknown_timeout":"battery_or_charger";
  }
private:
  bool hostPolled_=false,powerPolled_=false,sof_=false,remembered_=false;
  bool confirming_=false,powerKnown_=false,lastPowerReadOk_=false,expired_=false;
  uint8_t powerBits_=0;
  uint32_t lastHostPoll_=0,lastPowerPoll_=0,lastSof_=0,confirmAt_=0,lastGoodPower_=0;
};

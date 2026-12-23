#pragma once
#include <algorithm>
#include <cstdint>

// Every limit below that ends a keep-awake path goes through sleepLimit().
// In production it is the limit itself, a constant. A HIL build's
// !sleepscale <n> divides them all by n, so the rig's sleep_blockers waits
// seconds where a unit waits minutes; it is 1 from boot, and !reset and the
// end of every HIL scenario put it back. The host tests pin the real limits
// (test_motion_activity, check_keep_awake.py) and that production has no
// divisor (check_sleep_scale.py).
#if LAUNCHLAB_HIL
#include <atomic>
namespace Hil {inline std::atomic<uint16_t> sleepScale{1};}
inline uint32_t sleepLimit(uint32_t ms){return ms/Hil::sleepScale.load(std::memory_order_relaxed);}
#else
constexpr uint32_t sleepLimit(uint32_t ms){return ms;}
#endif

class InactivityTimer {
public:
  // A unit with no saved choice (1 minute from 0.20.2, 3 before; a saved
  // choice, the old default included, is kept).
  static constexpr uint8_t DEFAULT_MINUTES=1;
  // Shake to wake (shake_wake_setting.h) for a unit with no saved choice: On.
  static constexpr bool SHAKE_WAKE_DEFAULT=true;
  // A shake wake nobody uses sleeps this long after the movement stops
  // (30 s through 0.20.9).
  static constexpr uint32_t UNUSED_SHAKE_MS=15000;
  // Movement extends an unused shake wake, never past this since the wake.
  // Before 0.20.6 it had no limit: a unit shaken awake in a bag stayed awake,
  // screen lit, for as long as the bag kept moving. 2 minutes through 0.20.9:
  // on a unit that ran flat, 12 of 15 boots were shake wakes nobody used and
  // took a fifth to a quarter of the battery (docs/battery/README.md).
  static constexpr uint32_t UNUSED_SHAKE_LIMIT_MS=60000;
  // Movement keeps a used unit awake, but never past this after its last
  // button, pull or command (or the selected timeout, if longer). Before
  // 0.20.6 it had no limit: a unit put in a pocket or bag after practice
  // stayed awake, screen lit, for as long as it kept moving.
  static constexpr uint32_t MOTION_LIMIT_MS=300000;
  static bool validMinutes(uint8_t minutes) {
    return minutes>=1 && minutes<=10;
  }
  static uint8_t nextMinutes(uint8_t minutes) {
    return validMinutes(minutes) && minutes<10 ? minutes+1 : 1;
  }
  bool setMinutes(uint8_t minutes) {
    if(!validMinutes(minutes))return false;
    minutes_=minutes;return true;
  }
  uint8_t minutes()const{return minutes_;}
  uint32_t timeout()const{return sleepLimit(uint32_t(minutes_)*60*1000);}
  // A shake can be transport/handling rather than an intended practice session.
  // Buttons, an accepted pull or an interactive USB command establish use.
  void begin(uint32_t now,bool shakeWake=false){lastActivity_=lastUse_=wokeAt_=now;unusedShake_=shakeWake;}
  void touch(uint32_t now){lastActivity_=lastUse_=now;unusedShake_=false;}
  // Sustained movement keeps the current window open without promoting an
  // unused shake wake to the full selected practice-session timeout, and
  // only up to UNUSED_SHAKE_LIMIT_MS after that wake (MOTION_LIMIT_MS after
  // the last use otherwise).
  void motion(uint32_t now){lastActivity_=now;}
  bool unusedShake()const{return unusedShake_;}
  uint32_t activeTimeout()const{return unusedShake_?std::min(timeout(),sleepLimit(UNUSED_SHAKE_MS)):timeout();}
  uint32_t elapsed(uint32_t now)const{return now-lastActivity_;}
  // Since the last button, pull or command (touch), movement not counted.
  uint32_t sinceUse(uint32_t now)const{return now-lastUse_;}
  uint32_t remaining(uint32_t now)const {
    const uint32_t idle=elapsed(now),limit=activeTimeout();
    const uint32_t left=idle>=limit?0:limit-idle;
    const uint32_t since=unusedShake_?now-wokeAt_:sinceUse(now);
    const uint32_t cap=unusedShake_?sleepLimit(UNUSED_SHAKE_LIMIT_MS):std::max(timeout(),sleepLimit(MOTION_LIMIT_MS));
    return std::min(left,since>=cap?0:cap-since);
  }
  bool due(uint32_t now,bool measuring=false)const{return !measuring && !remaining(now);}
private:
  uint32_t lastActivity_=0,lastUse_=0,wokeAt_=0;
  uint8_t minutes_=DEFAULT_MINUTES;
  bool unusedShake_=false;
};

// A carried unit is shaken awake again as soon as it sleeps, so the limits
// above bound one wake, not the walk. After LIMIT shake wakes in a row that
// nobody used (no button, pull or command), the next sleep leaves the shake
// wake unarmed and only the side key wakes the unit; any use, which that key
// wake is, starts the count again. The count is kept across the power-off.
struct UnusedWakes {
  static constexpr uint8_t LIMIT=3;
  static constexpr const char *KEY="idle_wakes";
  // The count once this awake period ends in an inactivity sleep.
  static constexpr uint8_t next(uint8_t stored,bool unusedShake) {
    return !unusedShake?0:stored>=LIMIT?LIMIT:uint8_t(stored+1);
  }
  // Whether that sleep still arms the shake wake.
  static constexpr bool armsShake(uint8_t count){return count<LIMIT;}
};

// Optical activity that is not a pull must not keep the unit awake. A pull's
// Launch phase lasts seconds: past MEASURE_LIMIT_MS it no longer counts as
// use or holds off the sleep. A sleep the detector refuses (strong marks in
// Ready, or such a Launch) retries a minute later, and after FORCE_AFTER
// refusals in a row stops sampling anyway, discarding the marks. Through
// 0.20.5 a steady signal, such as a light flickering into the sensor or a
// fan, kept the unit awake until flat.
class OpticalSleepGuard {
public:
  static constexpr uint32_t MEASURE_LIMIT_MS=30000;
  static constexpr uint8_t FORCE_AFTER=2;
  // Whether the detector's current phase is a pull still being measured.
  bool measuring(uint32_t now,bool launch) {
    if(!launch){inLaunch_=false;return false;}
    if(!inLaunch_){inLaunch_=true;launchSince_=now;}
    return now-launchSince_<sleepLimit(MEASURE_LIMIT_MS);
  }
  void refused(){if(refusals_<FORCE_AFTER)++refusals_;}
  // A sleep that went ahead, or use since: the count starts again.
  void clear(){refusals_=0;}
  bool force()const{return refusals_>=FORCE_AFTER;}
  uint8_t refusals()const{return refusals_;}
private:
  uint32_t launchSince_=0;bool inLaunch_=false;uint8_t refusals_=0;
};

// A button held down is use for LIMIT_MS at most (the longest control is a
// 3-second hold); its release is use again. Through 0.20.5 a button pressed
// in a pocket or bag kept the unit awake for as long as it stayed pressed.
class HeldButtonUse {
public:
  static constexpr uint32_t LIMIT_MS=30000;
  bool use(uint32_t now,bool held,bool released) {
    if(!held){holding_=false;return released;}
    if(!holding_){holding_=true;since_=now;}
    return released || now-since_<sleepLimit(LIMIT_MS);
  }
private:
  uint32_t since_=0;bool holding_=false;
};

// A connected phone (Bluetooth, 0.20.9) holds the sleep off, but only for
// LIMIT_MS after the last button or accepted pull on the stick. What the phone
// sends is not use: an app left open, or a phone left in range, would repeat
// it until the battery is flat. The prototype stayed awake for as long as a
// phone stayed connected. The sleep then ends the link.
struct PhoneLinkAwake {
  static constexpr uint32_t LIMIT_MS=600000;
  static bool holds(bool connected,uint32_t sinceUse){return connected && sinceUse<sleepLimit(LIMIT_MS);}
  // Until the sleep, given what the timer itself has left.
  static uint32_t remaining(bool connected,uint32_t sinceUse,uint32_t timerLeft) {
    return holds(connected,sinceUse)?std::max(timerLeft,sleepLimit(LIMIT_MS)-sinceUse):timerLeft;
  }
};

// A pull or best no store takes holds a power-off back (with the history log
// open the log takes it and NVS holds only a copy, 0.20.6). With the log
// closed (a newer layout, a flash failure) NVS is the only store, and through
// 0.20.10 one that refused the write (full) deferred every sleep and every
// side-key power-off, until flat. After LIMIT refusals in a row a power-off
// goes ahead anyway, the unsaved RAM lost as a flat battery loses it. A
// Bluetooth restart is not a power-off and never counts. A power-off flush
// with nothing refused starts the count again.
class ShutdownSaveGuard {
public:
  static constexpr uint8_t LIMIT=3;
  // One more refusal: whether this power-off goes ahead unsaved.
  bool refused(){if(refusals_<LIMIT)++refusals_;return refusals_>=LIMIT;}
  void clear(){refusals_=0;}
  uint8_t refusals()const{return refusals_;}
  bool captureLost=false;  // The frozen trace outlasted its allocation deadline.
private:
  uint8_t refusals_=0;
};

// A wipe that failed, or a boot that found a wipe marker it cannot resume,
// blocks every save until restart (docs/FIRMWARE_WIPE_ALL.md). Through
// 0.20.10 that page also ignored the side key and never slept: only PM1's
// double click turned the unit off, and the next boot blocked again, so the
// battery ran flat. It now powers off at the side key, or IDLE_MS after the
// last button, and that power-off writes nothing: it is the restart the page
// offers (B), left off. A computer attached (USB power) keeps it on, as it
// keeps any unit on; a power-off PM1 refused, or a HIL dry run, is retried
// RETRY_MS later. The side key is always honoured.
class WipeBlockedPower {
public:
  static constexpr uint32_t IDLE_MS=120000,RETRY_MS=60000;
  enum class Off:uint8_t {Stay,Key,Idle};
  Off decide(uint32_t now,bool key,uint32_t sinceUse,bool host)const {
    if(key)return Off::Key;
    if(host || (tried_ && now-triedAt_<sleepLimit(RETRY_MS)) || sinceUse<sleepLimit(IDLE_MS))return Off::Stay;
    return Off::Idle;
  }
  void tried(uint32_t now){tried_=true;triedAt_=now;}
  static const char *name(Off off){return off==Off::Key?"power_key":off==Off::Idle?"inactivity":"none";}
private:
  uint32_t triedAt_=0;bool tried_=false;
};

// How an inactivity sleep wakes. On: the IMU's motion interrupt is armed and
// its supply held (PM1 GPIO4 wake), and the side key wakes too. Off: the
// side key's power-off state, a deeper sleep with the IMU unpowered on
// battery; only the side key wakes (on USB power through its IRQ on G13).
struct SleepPlan {bool armImu;const char *wake,*mode;};
constexpr SleepPlan sleepPlan(bool shakeToWake) {
  return shakeToWake?SleepPlan{true,"imu_motion","imu_only"}:SleepPlan{false,"side_key","power_off"};
}
// A standby the ESP32 survived because USB kept its rail up (shake_wake.h),
// kept in RTC memory: whether only the side key wakes it (the power key's
// off, Shake to wake Off, an IMU that could not be armed), so the unplug that
// wakes it can finish that same power-off on battery. Lost, as it should be,
// when PM1 really powers off. recheckUs: how often its timer looks at the
// cable; what it was begun on is not known again after a wake.
struct UsbStandby {static constexpr uint32_t MAGIC=0x55534232;uint32_t magic;bool keyOnly;uint64_t recheckUs;};
// How a boot out of a USB-retained standby goes on. finish: unplugged (PM1's
// 5VIN-removed IRQ woke it, or the timer re-check found no 5 V) and 5 V
// checked absent now, so power off again by the same path, on battery; a
// latched removal with 5 V back (unplugged and replugged) must not re-enter
// the standby. keyWake: the side key ended a key-only standby, a full session
// rather than an unused shake wake.
struct UsbStandbyWake {bool finish=false,keyWake=false;};
constexpr uint8_t PM1_VIN_REMOVED_IRQ=0x02;  // PM1 IRQ_STATUS2 (0x41) bit 1
inline UsbStandbyWake usbStandbyWake(const UsbStandby &receipt,bool ext0,bool timerFinish,bool irqRead,uint8_t systemIrq,bool vinAbsent) {
  UsbStandbyWake w;
  if(receipt.magic!=UsbStandby::MAGIC)return w;
  w.finish=vinAbsent && (timerFinish || (ext0 && irqRead && (systemIrq&PM1_VIN_REMOVED_IRQ)));
  w.keyWake=receipt.keyOnly && !w.finish && ext0;
  return w;
}

namespace IdlePowerPolicy {
static constexpr uint32_t DIM_MS=30000,LEVEL_POLL_MS=20,UI_POLL_MS=5;
static constexpr uint8_t DIM_PERCENT=10;
inline uint8_t brightness(uint8_t selected,uint32_t idle,bool host,bool feedback,uint32_t dimMs=DIM_MS) {
  return !host && !feedback && idle>=dimMs?std::min(selected,DIM_PERCENT):selected;
}
}

struct StickS3Battery {
  static constexpr uint32_t STALE_MS=15000;
  uint16_t millivolts=0;
  int percent=-1;
  bool voltageOk=false,chargeKnown=false,charging=false;
  uint16_t estimateMillivolts=0;
  uint32_t sampledAt=0;
  void update(uint16_t mv,bool voltageRead,bool chargeRead,uint8_t gpioBits,uint32_t now) {
    const bool fresh=valid(now);
    const bool wasChargeKnown=chargeKnown,wasCharging=charging;
    const int wasPercent=percent;
    sampledAt=now;millivolts=mv;
    voltageOk=voltageRead && mv>=2500 && mv<=4350;
    chargeKnown=chargeRead;charging=chargeRead && !(gpioBits&1); // PM1 G0 active low.
    if(!voltageOk){percent=-1;return;}
    // Reject a brief sag in the percentage, while always showing raw voltage.
    // Do not mix charging and battery-only samples or hide critically low voltage.
    // This remains an approximate voltage estimate, not a calibrated fuel gauge.
    const bool changed=chargeKnown && wasChargeKnown && charging!=wasCharging;
    if(!fresh || changed)count_=next_=0;
    if(changed && wasPercent>=0){holding_=true;hold_=wasPercent;holdSince_=now;}
    samples_[next_]=mv;next_=(next_+1)%5;count_=std::min(5u,count_+1);
    uint16_t sorted[5];std::copy(samples_,samples_+count_,sorted);std::sort(sorted,sorted+count_);
    estimateMillivolts=mv<=3300?mv:sorted[count_/2];
    const int estimate=percentFor(estimateMillivolts,charging);
    if(holding_ && (now-holdSince_>=HOLD_MS || mv<=3300 || (charging?estimate>=hold_:(estimate<=hold_ || estimate==100))))holding_=false;
    int shown=!holding_?estimate:charging?std::max(estimate,hold_):std::min(estimate,hold_);
    // The load moves the reading too: without this the number ticked back up
    // after a sound or a dim. A change against the current that small is not one.
    if(fresh && !changed && chargeKnown && wasPercent>=0 && mv>3300) {
      const int back=charging?wasPercent-shown:shown-wasPercent;
      if(back>0 && back<NOISE_PERCENT)shown=wasPercent;
    }
    percent=shown;
  }
  // CHARGE_RISE_MV is the rise over a charge, not at the plug. The one
  // recorded plug-in (0.10.8, awake, firmware/evidence/
  // sticks3-0.10.10-install-20261006) read 3,536 mV on battery, then 3,606,
  // 3,626 and 3,632 mV charging in the next three one-minute records, so
  // through 0.22.0 the percentage fell 10 points at the plug and caught up
  // over minutes, and rose a few at an unplug. Across a charging change it
  // now keeps the value shown, as a floor while charging and a ceiling once
  // not, until the estimate reaches it: about 13 minutes at the 2026-11-12
  // charge's 5 mV a minute. Plugged in near full, the charger's taper reads
  // 93% for about 21 minutes before it finishes. HOLD_MS covers both and
  // bounds the hold, so a drop the charger cannot keep up with still shows.
  // The charger finishing on USB reads 100% at once.
  static constexpr uint32_t HOLD_MS=1800000;
  // While the charger runs, the cell reads above what it holds. Through
  // 0.20.8 the percentage took that reading as it was and showed 20 to 26
  // points too many for most of a charge (50% at 26% of the charge, 100% from
  // 84%), so a unit taken off the charger early looked far fuller than it
  // was. A StickS3 charged from flat at constant current (2026-11-12,
  // docs/battery/README.md) puts the rise at about 150 mV: with it taken
  // off, the percentage follows the charge put in, and reads 100% only once
  // the charger has finished.
  static constexpr uint16_t CHARGE_RISE_MV=150;
  static constexpr int NOISE_PERCENT=3;
  // What a cell holds at the voltage it shows with the unit awake. Through
  // 0.22.2 this was one line from 3,300 to 4,100 mV: 22% at 3,480 mV, where a
  // unit ran 25 more minutes, the last seventh of a charge (2026-11-12). The
  // points follow that unit's charge from flat, less CHARGE_RISE_MV, within 2
  // points; 4,124 to 3,956 mV in 41 minutes awake (2026-12-09) is a fifth on
  // it too. One unit's cell, so still an estimate and not a fuel gauge.
  struct Point {uint16_t mv;uint8_t percent;};
  static constexpr Point CURVE[]={{3300,0},{3480,15},{3600,32},{3750,49},{3860,66},{3980,84},{4100,100}};
  static int percentFor(uint16_t estimateMv,bool chargerRunning) {
    const int mv=int(estimateMv)-(chargerRunning?CHARGE_RISE_MV:0);
    if(mv<=CURVE[0].mv)return 0;
    for(unsigned i=1;i<sizeof(CURVE)/sizeof(CURVE[0]);++i) {
      const Point &a=CURVE[i-1],&b=CURVE[i];
      if(mv<b.mv)return a.percent+(mv-a.mv)*(b.percent-a.percent)/(b.mv-a.mv);
    }
    return 100;
  }
  bool valid(uint32_t now)const{return voltageOk && now-sampledAt<=STALE_MS;}
  const char *chargeName()const{return !chargeKnown?"unknown":charging?"charging":"not_charging";}
private:
  uint16_t samples_[5]={};unsigned count_=0,next_=0;
  uint32_t holdSince_=0;int hold_=0;bool holding_=false;
};

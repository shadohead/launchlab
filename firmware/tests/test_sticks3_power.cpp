#include "../LaunchLabMini/power_status.h"
#include <cassert>
#include <iostream>

int main() {
  InactivityTimer timer;timer.touch(1000);
  assert(timer.minutes()==1 && timer.timeout()==60000);
  assert(timer.remaining(1000)==60000 && !timer.due(60999));
  assert(timer.due(61000) && timer.remaining(61000)==0);
  assert(!timer.due(61000,true)); // active measured burst is protected
  for(uint8_t minutes=1;minutes<=10;++minutes) {
    assert(timer.setMinutes(minutes));timer.touch(1000);
    assert(!timer.due(1000+timer.timeout()-1));assert(timer.due(1000+timer.timeout()));
    timer.touch(1000+timer.timeout());assert(timer.remaining(1000+timer.timeout())==timer.timeout());
    timer.touch(UINT32_MAX-50000);
    assert(!timer.due(uint32_t(UINT32_MAX-50000+timer.timeout()-1)));
    assert(timer.due(uint32_t(UINT32_MAX-50000+timer.timeout())));
  }
  for(uint8_t bad:{0,11,15,30,255})assert(!timer.setMinutes(bad) && timer.minutes()==10);
  uint8_t minutes=1;for(unsigned i=0;i<10;++i)minutes=InactivityTimer::nextMinutes(minutes);
  assert(minutes==1);

  timer.setMinutes(3);timer.begin(UINT32_MAX-10000,true);
  assert(timer.unusedShake() && timer.activeTimeout()==15000 && timer.timeout()==180000);
  assert(!timer.due(4998) && timer.due(4999) && !timer.due(4999,true));
  timer.touch(4999);assert(!timer.unusedShake() && timer.remaining(4999)==180000);
  timer.begin(100,true);timer.setMinutes(10);assert(timer.activeTimeout()==15000);
  timer.begin(100,false);assert(timer.activeTimeout()==600000);
  assert(IdlePowerPolicy::brightness(40,29999,false,false)==40);
  assert(IdlePowerPolicy::brightness(40,30000,false,false)==10);
  assert(IdlePowerPolicy::brightness(5,30000,false,false)==5);
  assert(IdlePowerPolicy::brightness(40,30000,true,false)==40);
  assert(IdlePowerPolicy::brightness(40,30000,false,true)==40);
  // The battery savers' dim delay (power_savers.h).
  assert(IdlePowerPolicy::brightness(40,9999,false,false,10000)==40 && IdlePowerPolicy::brightness(40,10000,false,false,10000)==10);
  // Movement keeps the inactivity window open but is not use: sinceUse()
  // counts only begin() and touch(), for a dim that ignores motion.
  timer.begin(1000);timer.motion(20000);
  assert(timer.elapsed(25000)==5000 && timer.sinceUse(25000)==24000);
  timer.touch(30000);timer.motion(40000);assert(timer.sinceUse(45000)==15000 && timer.elapsed(45000)==5000);
  timer.begin(UINT32_MAX-1000);assert(timer.sinceUse(1000)==2001);

  StickS3Battery b;
  assert(!b.valid(0) && b.percent==-1);
  // On the charger the reading is 150 mV above the cell: 3,700 mV is 24%, not 43%.
  b.update(3700,true,true,0,100);assert(b.valid(100) && b.percent==24 && b.charging);
  assert(b.valid(15100) && !b.valid(15101));
  b.update(4200,true,true,1,200);assert(b.percent==100 && !b.charging);
  b.update(3000,true,true,1,200);assert(b.percent==0);
  for(unsigned mv:{0u,2400u,4400u,65535u}) {
    b.update(mv,true,true,0,300);assert(!b.valid(300) && b.percent==-1);
  }
  b.update(3700,false,false,0,400);assert(!b.valid(400) && !b.chargeKnown && !b.charging);
  b.update(3900,true,false,0,500);assert(b.valid(500) && b.percent==72 && !b.chargeKnown);
  b.update(3900,true,true,1,UINT32_MAX-1000);assert(b.valid(1000));
  StickS3Battery smooth;
  for(unsigned i=0;i<5;++i)smooth.update(3900,true,true,1,i*5000);
  smooth.update(3700,true,true,1,25000);
  assert(smooth.millivolts==3700 && smooth.estimateMillivolts==3900 && smooth.percent==72);
  smooth.update(3700,true,true,1,30000);assert(smooth.percent==72);
  smooth.update(3700,true,true,1,35000);assert(smooth.percent==43);
  smooth.update(3250,true,true,1,40000);assert(smooth.percent==0 && smooth.estimateMillivolts==3250);
  smooth.update(4100,true,true,0,45000);assert(smooth.percent==79); // charger change resets history
  smooth.update(3900,true,true,1,50000);assert(smooth.percent==72);
  smooth.update(3500,true,true,1,66000);assert(smooth.percent==17); // stale samples reset
  smooth.update(0,false,false,0,67000);assert(smooth.percent==-1);
  smooth.update(3700,true,true,1,68000);assert(smooth.percent==43); // error recovery resets
  {  // The percentage while charging follows the charge put in, not the charger's voltage.
    // A unit charged from flat on 2026-11-12: the reading and
    // the share of the charge delivered by then (constant current for 130
    // minutes, then the taper).
    static constexpr struct {uint16_t mv;int charged;} measured[]={
      {3630,15},{3684,22},{3702,26},{3748,33},{3812,40},{3894,48},{3946,55},
      {4008,65},{4060,73},{4092,76},{4127,84},{4174,91}};
    for(const auto &m:measured) {
      const int shown=StickS3Battery::percentFor(m.mv,true);
      assert(shown-m.charged<=8 && m.charged-shown<=8);
    }
    // The charger's own reading (through 0.20.9) shows far too much, and full at 84%.
    assert(StickS3Battery::percentFor(3702,false)-26>=15 && StickS3Battery::percentFor(4127,false)==100);
    // Full only once the charger has finished: the charger holds 4,200 mV for the taper.
    assert(StickS3Battery::percentFor(4200,true)<100 && StickS3Battery::percentFor(4190,false)==100);
    // A flat cell on the charger reads 0.
    assert(StickS3Battery::percentFor(3700,false)==43 && StickS3Battery::percentFor(3338,true)==0);
    StickS3Battery unplug;
    for(unsigned i=0;i<5;++i)unplug.update(3900,true,true,0,i*5000);
    assert(unplug.percent==49);
    unplug.update(3760,true,true,1,25000);assert(unplug.percent==49 && !unplug.charging); // off the charger: no jump
  }
  {  // A charging change keeps the percentage shown until the estimate reaches it.
    using B=StickS3Battery;
    auto feed=[](B &b,uint32_t &t,uint16_t mv,bool charging){b.update(mv,true,true,charging?0:1,t);t+=5000;};
    // The one recorded plug-in (0.10.8's power log, firmware/evidence/sticks3-0.10.10-install-20261006):
    // on battery 3,532 to 3,542 mV, then charging 3,606, 3,626, 3,632 and 3,636 mV a minute apart.
    B b;uint32_t t=1000;
    for(uint16_t mv:{3542,3532,3538,3536,3536})feed(b,t,mv,false);
    assert(b.percent==22 && !b.charging);
    assert(B::percentFor(3606,true)==13);  // through 0.22.0 a fall like this one showed at the plug
    int last=b.percent;
    for(uint16_t mv:{3606,3626,3632,3636})for(int i=0;i<12;++i) {
      feed(b,t,mv,true);assert(b.charging && b.percent>=last);last=b.percent;
    }
    assert(b.percent==22);
    // Then the 2026-11-12 charge's 5 mV a minute: the estimate reaches the held
    // value in about 13 minutes from the plug, and from there it is 0.20.10's.
    const uint32_t plugged=1000+5*5000;uint32_t caught=0;
    for(int i=0;i<12*40;++i) {
      feed(b,t,uint16_t(3636+i*5/12),true);assert(b.percent>=last);last=b.percent;
      const bool own=b.percent==B::percentFor(b.estimateMillivolts,true);
      assert(!caught || own);if(own && !caught)caught=t-5000;
    }
    assert(caught && caught-plugged<15*60000 && caught-plugged<B::HOLD_MS && b.percent>40);
    // Unplugged mid-charge: the battery reading falls less than 150 mV, so through
    // 0.22.0 it rose. It stays at 49% until the discharge reaches it.
    B u;t=1000;
    for(int i=0;i<5;++i)feed(u,t,3900,true);
    assert(u.percent==49 && B::percentFor(3800,false)==56);
    last=u.percent;caught=0;
    for(int i=0;i<12*30;++i) {
      feed(u,t,uint16_t(3800-i*4/12),false);assert(!u.charging && u.percent<=last);last=u.percent;
      const bool own=u.percent==B::percentFor(u.estimateMillivolts,false);
      assert(!caught || own);if(own && !caught)caught=t;
    }
    assert(caught && caught<B::HOLD_MS && u.percent<45);
    // The charger finishing on USB still reads 100% at once: 93% in its taper, then full.
    B full;t=1000;
    for(int i=0;i<5;++i)feed(full,t,4200,true);
    assert(full.percent==93);feed(full,t,4196,false);assert(full.percent==100);
    // Plugged in full: 100% through the charger's 21-minute taper, not 93%, then full when it finishes.
    B topped;t=1000;
    for(int i=0;i<5;++i)feed(topped,t,4120,false);
    for(int i=0;i<12*21;++i){feed(topped,t,4200,true);assert(topped.percent==100);}
    feed(topped,t,4196,false);assert(topped.percent==100);
    // Every hold ends on its own. A charger that cannot keep up with the load:
    // the floor holds HOLD_MS from the plug at most, across a millis wrap, then the drop shows.
    B weak;t=UINT32_MAX-60000;
    for(int i=0;i<5;++i)feed(weak,t,3536,false);
    const uint32_t weakPlug=t;
    while(t-weakPlug<B::HOLD_MS){feed(weak,t,3600,true);assert(weak.percent==22);}
    feed(weak,t,3600,true);assert(weak.percent==12);
    // A ceiling the discharge never reaches ends the same way.
    B idle;t=1000;
    for(int i=0;i<5;++i)feed(idle,t,3900,true);
    const uint32_t idleUnplug=t;
    while(t-idleUnplug<B::HOLD_MS){feed(idle,t,3800,false);assert(idle.percent==49);}
    feed(idle,t,3800,false);assert(idle.percent==56);
    // Critically low on the charger is never held up.
    B low;t=1000;
    for(int i=0;i<5;++i)feed(low,t,3536,false);
    feed(low,t,3600,true);assert(low.percent==22);
    feed(low,t,3290,true);assert(low.percent==0);
    // A plug and an unplug inside one hold keep the value shown.
    B both;t=1000;
    for(int i=0;i<5;++i)feed(both,t,3536,false);
    feed(both,t,3606,true);assert(both.percent==22);
    feed(both,t,3540,false);assert(both.percent==22);
  }
  {  // The curve (1.0.0). Through 0.22.2 it was one line from 3,300 to 4,100 mV, which showed
    // 22% at 3,480 mV: the unit that stood there on 2026-11-12 ran 25 minutes more, the
    // last seventh of a charge. The points are that unit's charge, 150 mV below the charger.
    using B=StickS3Battery;
    static constexpr struct {uint16_t mv;int left;} cell[]={
      {3480,15},{3534,22},{3552,26},{3598,33},{3662,40},{3744,48},{3796,55},{3858,66},{3910,73},{3942,76},{3977,84},{4024,91},{4050,94}};
    for(const auto &c:cell) {
      const int shown=B::percentFor(c.mv,false);
      assert(shown-c.left<=3 && c.left-shown<=3);
      assert(B::percentFor(uint16_t(c.mv+B::CHARGE_RISE_MV),true)==shown);
    }
    assert(B::percentFor(3300,false)==0 && B::percentFor(2900,false)==0 && B::percentFor(4100,false)==100 && B::percentFor(4350,false)==100);
    for(int mv=2500;mv<4350;++mv) {  // never backwards, and no step a player would see
      const int step=B::percentFor(uint16_t(mv+1),false)-B::percentFor(uint16_t(mv),false);
      assert(step==0 || step==1);
    }
  }
  {  // On battery the percentage never ticks up with the load's noise, nor down on the charger.
    using B=StickS3Battery;
    B b;uint32_t t=1000;int last=101;
    // 3,750 mV and a slow fall, with the 10 to 15 mV a sound, the backlight or the radio moves it.
    for(int i=0;i<12*30;++i) {
      const uint16_t mv=uint16_t(3750-i/12*4+((i/4)%2?12:0));
      b.update(mv,true,true,1,t);t+=5000;
      assert(b.percent<=last);last=b.percent;
      assert(b.percent<=B::percentFor(b.estimateMillivolts,false) && b.percent>=B::percentFor(b.estimateMillivolts,false)-(B::NOISE_PERCENT-1));
    }
    B up;t=1000;last=-1;
    for(int i=0;i<12*30;++i){up.update(uint16_t(3750+i/12*5-((i/4)%2?12:0)),true,true,0,t);t+=5000;assert(up.percent>=last);last=up.percent;}
    // A real rise shows: a cell that recovers more than the noise, and any reading after a gap.
    B back;t=1000;
    for(int i=0;i<5;++i){back.update(3700,true,true,1,t);t+=5000;}
    const int before=back.percent;
    for(int i=0;i<5;++i){back.update(3760,true,true,1,t);t+=5000;}
    assert(back.percent==B::percentFor(3760,false) && back.percent>=before+B::NOISE_PERCENT);
    t+=B::STALE_MS;back.update(3768,true,true,1,t);assert(back.percent==B::percentFor(3768,false));
  }
  {  // A boot out of a USB-retained standby.
    const UsbStandby none{},shake{UsbStandby::MAGIC,false},key{UsbStandby::MAGIC,true};
    const uint8_t removed=PM1_VIN_REMOVED_IRQ;
    auto w=usbStandbyWake(none,true,false,true,removed,true);assert(!w.finish && !w.keyWake);  // no receipt: an ordinary wake
    w=usbStandbyWake(shake,true,false,true,removed,true);assert(w.finish && !w.keyWake);       // unplugged
    w=usbStandbyWake(key,true,false,true,removed|0x01,true);assert(w.finish && !w.keyWake);
    w=usbStandbyWake(shake,true,false,true,removed,false);assert(!w.finish && !w.keyWake);     // replugged, or PM1's own event: 5 V is there
    w=usbStandbyWake(key,true,false,true,removed,false);assert(!w.finish && w.keyWake);
    w=usbStandbyWake(shake,true,false,true,0,true);assert(!w.finish && !w.keyWake);            // a shake
    w=usbStandbyWake(key,true,false,true,0,false);assert(!w.finish && w.keyWake);              // the side key on USB
    w=usbStandbyWake(key,true,false,false,removed,true);assert(!w.finish && w.keyWake);        // IRQ unreadable: not proof of unplug
    w=usbStandbyWake(shake,false,true,false,0,true);assert(w.finish && !w.keyWake);            // the timer found no 5 V
    w=usbStandbyWake(shake,false,true,false,0,false);assert(!w.finish && !w.keyWake);          // ... but 5 V is there now
    w=usbStandbyWake(key,false,false,true,removed,true);assert(!w.finish && !w.keyWake);       // not an ext0 wake
  }
  std::cout<<"PASS: USB standby wake decisions, 1-minute default, all 1–10 minute timeouts, invalid-value rejection, activity reset, active-burst guard, millis wrap, checked battery voltage, estimate limits, stale/error handling, charging GPIO and the held percentage across a plug-in or unplug\n";
}

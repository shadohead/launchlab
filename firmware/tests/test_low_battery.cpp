#include "../LaunchLabMini/low_battery.h"
#include "../LaunchLabMini/power_status.h"
#include <cassert>
#include <iostream>
using Step=EmptyBattery::Step;
int main() {
  // The 2026-11-12 rundown's end: 3,480 mV down to 3,146 mV in 25 minutes. The unit
  // is off, saved, before the voltage it stopped dead at.
  {
    EmptyBattery e;StickS3Battery b;uint16_t mv=3480;uint32_t t=0;bool off=false;uint16_t warnedAt=0;
    for(;mv>3146 && !off;t+=5000) {
      mv=uint16_t(3480-t*334ull/1500000);b.update(mv,true,true,1,t);
      const auto step=e.sample(b.millivolts,b.voltageOk && b.chargeKnown && !b.charging);
      if(step==Step::Warn)warnedAt=mv;
      off=step==Step::Off;
    }
    assert(off && mv>3146 && mv<=EmptyBattery::OFF_MV && warnedAt>=mv && b.percent==0);
  }
  // One or two low readings under a load are not an empty battery.
  {EmptyBattery e;for(int i=0;i<50;++i){assert(e.sample(3190,true)==Step::None && e.sample(3180,true)==Step::None && e.sample(3210,true)==Step::None && !e.warned());}}
  {EmptyBattery e;for(int i=0;i<100;++i)assert(e.sample(3201,true)==Step::None);assert(!e.warned());}
  // The notice, one more reading, then off at every reading until it is: a refused
  // power-off is asked for again.
  {EmptyBattery e;assert(e.sample(3200,true)==Step::None && e.sample(3200,true)==Step::None && e.sample(3200,true)==Step::Warn && e.warned());
   for(int i=0;i<300;++i)assert(e.sample(3190,true)==Step::Off && e.warned());}
  // A charger or a computer plugged in while the notice shows keeps the unit on, and
  // so does a reading that fails; the count then starts again.
  {EmptyBattery e;for(int i=0;i<3;++i)e.sample(3200,true);assert(e.sample(3200,false)==Step::Cleared && !e.warned());
   assert(e.sample(3200,false)==Step::None && e.sample(3200,true)==Step::None && e.sample(3200,true)==Step::None && e.sample(3200,true)==Step::Warn);}
  // The notice does not flicker with a reading either side of the threshold.
  {EmptyBattery e;for(int i=0;i<3;++i)e.sample(3200,true);
   assert(e.sample(3240,true)==Step::Off && e.warned() && e.sample(3251,true)==Step::Cleared && !e.warned());}
  std::cout<<"PASS: an empty battery warns after three low readings and powers off at the next, above the voltage a unit stopped dead at; sags, chargers, computers and failed reads do not\n";
}

#include "../LaunchLabMini/ble_advertising.h"
#include <cassert>
#include <iostream>
struct Radio {
  uint16_t min=0,max=0;unsigned starts=0,stops=0;bool on=true;
  void setMinInterval(uint16_t v){min=v;}
  void setMaxInterval(uint16_t v){max=v;}
  void stop(){assert(on);on=false;++stops;}
  void start(){assert(!on && min && min<=max);on=true;++starts;}
};
int main() {
  using namespace BleAdvertising;
  assert(!slow(0,false) && !slow(29999,false) && slow(30000,false) && !slow(3600000,true));
  // The bounds Bluetooth sets (20 ms to 10.24 s), and what a phone needs to find it.
  static_assert(FAST.min>=0x20 && SLOW.max<=0x4000 && SLOW.max*625<=250000 && SLOW.min>=4*(FAST.min+FAST.max)/2);
  Pace p;Radio r;
  // Untouched at first: the library's own interval is the fast one.
  for(int i=0;i<100;++i)assert(!p.tick(r,false,true,true));assert(!r.stops && !r.min);
  // Slow once, not once a pass; it restarts the running advertisement.
  assert(p.tick(r,true,true,true) && p.slow() && r.stops==1 && r.starts==1 && r.min==SLOW.min && r.max==SLOW.max);
  for(int i=0;i<100;++i)assert(!p.tick(r,true,true,true));assert(r.starts==1);
  // A use during a pull or a battle's window waits for its end.
  for(int i=0;i<100;++i)assert(!p.tick(r,false,true,false));assert(r.starts==1 && p.slow());
  assert(p.tick(r,false,true,true) && r.starts==2 && r.min==FAST.min && r.max==FAST.max && r.on);
  // With a phone connected, or before the first start, only the interval is set.
  r.on=false;assert(p.tick(r,true,false,true) && r.starts==2 && r.stops==2 && r.min==SLOW.min);
  assert(p.tick(r,false,false,true) && !r.on && r.min==FAST.min);
  std::cout<<"PASS: the stick advertises every 211 ms once unused for 30 s, every 30-60 ms on use and on the Bluetooth pages, never changing it in a pull or a battle's window\n";
}

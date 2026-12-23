#include "../LaunchLabMini/dark_display.h"
#include <cassert>
#include <iostream>
int main() {
  DarkDisplay d;
  // The panel follows dark(), as tickDisplayPower has it.
  const auto press=[&](uint32_t now){d.panelAsleep=d.dark(now);return d.press(now);};
  // Lit until asked, and a press then does what it always did.
  assert(!d.dark(0));assert(!press(0));assert(!d.dark(1));
  d.set(true);assert(d.dark(100));
  // The press that wakes it does nothing else; the next one in the window counts.
  assert(press(1000));assert(!d.dark(1000));
  assert(!press(5000));
  // A press in the window starts it again.
  assert(!d.dark(5000+DarkDisplay::WAKE_MS-1));assert(d.dark(5000+DarkDisplay::WAKE_MS));
  d.tick(5000+DarkDisplay::WAKE_MS);assert(!d.woken);
  assert(press(20000));
  // Ending it takes the window with it, and asking again starts dark.
  d.set(false);assert(!d.dark(20001));assert(!press(20002));
  d.set(true);assert(d.dark(20003));
  // Across the clock's wrap.
  assert(press(0xFFFFFFF0u));assert(!d.dark(5));assert(d.dark(0xFFFFFFF0u+DarkDisplay::WAKE_MS));
  // A press that found the panel asleep is the screen's until every button is
  // up, the pass of its release included; a press before that joins it.
  d={};d.set(true);d.panelAsleep=true;
  assert(!d.wakes(false,false,1));
  assert(d.wakes(true,true,10));d.panelAsleep=false;
  assert(d.wakes(false,true,2000) && d.wakes(true,true,2010) && d.wakes(false,false,2100));
  assert(!d.wakes(false,false,2105) && !d.wakes(true,true,2200) && !d.wakes(false,false,2300));
  // A panel kept lit past the window (a wipe, a pairing number) hides nothing,
  // and the press starts the window again.
  assert(d.dark(30000) && !d.wakes(true,true,30000) && !d.dark(30001));
  // One still asleep after the first press, until the light under the launcher allows it.
  d.panelAsleep=true;assert(!d.wakes(false,false,30100) && d.wakes(true,true,30200));
  std::cout<<"dark display tests passed\n";
}

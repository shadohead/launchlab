#!/usr/bin/env python3
"""The production recheckUsbStandby(): the first thing setup() runs after a
timer wake out of a USB-retained standby (0.20.6, shake_wake.h). With 5 V
still there it deep-sleeps again before anything starts; unplugged, or with
PM1 unreadable, the boot goes on to finish the power-off on battery. Every
path releases the internal I2C bus that M5.begin() then takes."""
from pathlib import Path
import os
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
sketch = (root / "firmware/LaunchLabMini/LaunchLabMini.ino").read_text()


def function(source, name):
    match = re.search(r"(?:LOOP_HELPER )?static [^\n{;]+\b" + name + r"\([^;]*?\)\s*\{", source)
    if not match:
        raise RuntimeError(f"Production function missing: {name}")
    cursor = source.index("{", match.start()) + 1
    depth = 1
    while depth:
        depth += (source[cursor] == "{") - (source[cursor] == "}")
        cursor += 1
    return source[match.start():cursor]


# The re-check must come before anything else in setup().
setup = sketch[sketch.index("void setup() {"):]
period = function(sketch, "standbyRecheckUs")
assert re.search(r"sof\(\) \|\| usbAwake.remembered\(\) \|\| usbAwake.retainExpired\(\)\?StickS3ShakeWake::HOST_RECHECK_US:StickS3ShakeWake::USB_RECHECK_US;", period)
assert sketch.count("shakeWake.sleep(usbStandby.recheckUs)") == sketch.count("shakeWake.sleep(") == 3  # every standby keeps its period
assert setup.index("recheckUsbStandby(wakeCause);") < setup.index("Serial.") < setup.index("M5.begin(cfg);")

prefix = r'''
#include "power_status.h"
#include "usb_awake.h"
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <iostream>
enum esp_sleep_wakeup_cause_t {ESP_SLEEP_WAKEUP_UNDEFINED=0,ESP_SLEEP_WAKEUP_EXT0=2,ESP_SLEEP_WAKEUP_TIMER=4};
enum {I2C_NUM_1=1,POWER_KEY_IRQ_PIN=13,INPUT_PULLUP=1};
static bool irqHigh=true;
static void pinMode(int pin,int mode){assert(pin==13 && mode==INPUT_PULLUP);}
static bool digitalRead(int pin){assert(pin==13);return irqHigh;}
enum {GPIO_NUM_47=47,GPIO_NUM_48=48};
struct Off {};     // PM1 cut the rail
struct Asleep {};  // esp_deep_sleep_start() never returns
static unsigned sleeps=0,delays=0;
static void esp_deep_sleep_start(){++sleeps;throw Asleep{};}
static void delay(unsigned){++delays;}
struct InternalI2C {
  bool begun=false,dead=false;unsigned begins=0,releases=0,reads=0,offs=0;bool offRefused=false;int failFirst=0;uint8_t source=0x05,mask=0x3D;
  bool begin(int port,int sda,int scl){assert(port==I2C_NUM_1 && sda==47 && scl==48);begun=true;++begins;return true;}
  bool release(){begun=false;++releases;return true;}
  bool readRegister(uint8_t address,uint8_t reg,uint8_t *out,size_t n,uint32_t){
    assert(begun && address==0x6E && n==1);++reads;
    if(dead)return false;
    if(failFirst>0){--failFirst;return false;}  // an idle PM1's first transaction
    *out=reg==0x04?source:mask;return true;
  }
  // The power-off command, in the bus transaction that read 5 V.
  bool writeRegister8(uint8_t address,uint8_t reg,uint8_t value,uint32_t){
    assert(begun && !dead && address==0x6E && reg==0x0C && value==0xA1);++offs;
    if(offRefused)return false;
    if(cutsRail)throw Off{};
    return true;
  }
  bool cutsRail=false;  // PM1 reads 5 V, but the cable is gone
};
static struct {InternalI2C In_I2C;} M5;
struct StickS3ShakeWake {
  static constexpr uint8_t SYSTEM_IRQ_MASK=0x44;
  static constexpr uint64_t USB_RECHECK_US=15ULL*60*1000000,HOST_RECHECK_US=4ULL*3600*1000000;
  static constexpr uint8_t POWER_COMMAND=0x0C,POWER_OFF=0xA1;
  static inline uint64_t armedUs=0;
  static inline bool irqWake=false;
  static bool deepSleepWakes(uint64_t us,bool irq=true){armedUs=us;irqWake=irq;return true;}
};
static UsbStandby usbStandby{};
static bool finishStandby=false;
static struct {bool ran=false,read=false;uint8_t source=0,mask=0xff;} standbyRecheck;
// The USB policy starts over with every wake, and says "charger": what the
// standby was begun on has to come from its receipt.
static uint64_t standbyRecheckUs(){return StickS3ShakeWake::USB_RECHECK_US;}
'''
tests = r'''
static void reset(){irqHigh=true;M5.In_I2C=InternalI2C{};usbStandby={};finishStandby=false;standbyRecheck={};sleeps=delays=0;StickS3ShakeWake::armedUs=0;}
static bool run(esp_sleep_wakeup_cause_t cause){try{recheckUsbStandby(cause);return false;}catch(Asleep&){return true;}}
int main(){
  // No standby receipt, or not a timer wake: nothing happens here.
  reset();assert(!run(ESP_SLEEP_WAKEUP_TIMER) && !M5.In_I2C.begins && !finishStandby);
  reset();usbStandby={UsbStandby::MAGIC,false};
  assert(!run(ESP_SLEEP_WAKEUP_EXT0) && !run(ESP_SLEEP_WAKEUP_UNDEFINED) && !M5.In_I2C.begins && !finishStandby);
  constexpr auto CHARGER=StickS3ShakeWake::USB_RECHECK_US,HOST=StickS3ShakeWake::HOST_RECHECK_US;
  // Still on USB: straight back to sleep, re-check armed, bus released first.
  reset();usbStandby={UsbStandby::MAGIC,true,CHARGER};
  assert(run(ESP_SLEEP_WAKEUP_TIMER) && sleeps==1 && !finishStandby && M5.In_I2C.releases==M5.In_I2C.begins && !M5.In_I2C.begun);
  assert(StickS3ShakeWake::armedUs==StickS3ShakeWake::USB_RECHECK_US && standbyRecheck.ran && standbyRecheck.read && standbyRecheck.mask==0x3D);
  // Begun on a computer: every re-check stays 4 hours apart. A stuck G13 or
  // a masked unplug IRQ cannot end the standby, so the charger's 15 minutes do.
  reset();usbStandby={UsbStandby::MAGIC,true,HOST};assert(run(ESP_SLEEP_WAKEUP_TIMER) && StickS3ShakeWake::irqWake);
  if(StickS3ShakeWake::armedUs!=HOST)std::cout<<"a computer's standby re-checked every "<<StickS3ShakeWake::armedUs/60000000<<" minutes\n";
  assert(StickS3ShakeWake::armedUs==HOST && usbStandby.recheckUs==HOST);
  reset();usbStandby={UsbStandby::MAGIC,true,HOST};irqHigh=false;
  assert(run(ESP_SLEEP_WAKEUP_TIMER) && !StickS3ShakeWake::irqWake && StickS3ShakeWake::armedUs==CHARGER);
  reset();usbStandby={UsbStandby::MAGIC,true,HOST};M5.In_I2C.mask=0xff;
  assert(run(ESP_SLEEP_WAKEUP_TIMER) && StickS3ShakeWake::irqWake && StickS3ShakeWake::armedUs==CHARGER);
  // PM1 may go on reading 5 V after the unplug (2026-12-09), and then raises no
  // IRQ for it: through 0.22.2 the unit slept on with its rail, and the lit
  // emitter, until the cell was flat. Each re-check repeats the power-off,
  // which cuts that rail; with the cable in it changes nothing.
  for(auto period:{CHARGER,HOST}) {
    reset();usbStandby={UsbStandby::MAGIC,true,period};M5.In_I2C.cutsRail=true;bool off=false;
    try{run(ESP_SLEEP_WAKEUP_TIMER);}catch(Off&){off=true;}
    if(!off)std::cout<<"5 V read present after the unplug: the rail stayed on\n";
    assert(off && !sleeps);
    reset();usbStandby={UsbStandby::MAGIC,true,period};assert(run(ESP_SLEEP_WAKEUP_TIMER) && M5.In_I2C.offs==1 && sleeps==1);
    reset();usbStandby={UsbStandby::MAGIC,true,period};M5.In_I2C.offRefused=true;
    assert(run(ESP_SLEEP_WAKEUP_TIMER) && M5.In_I2C.offs==3 && sleeps==1 && StickS3ShakeWake::armedUs==period);
  }
  // An idle PM1 fails its first read: retried, still asleep again.
  reset();usbStandby={UsbStandby::MAGIC,false,CHARGER};M5.In_I2C.failFirst=1;
  assert(run(ESP_SLEEP_WAKEUP_TIMER) && M5.In_I2C.reads==3 && delays==2 && !finishStandby);
  // Unplugged: boot on, to finish the power-off on battery.
  reset();usbStandby={UsbStandby::MAGIC,false};M5.In_I2C.source=0x04;
  assert(!run(ESP_SLEEP_WAKEUP_TIMER) && finishStandby && !sleeps && !M5.In_I2C.begun && standbyRecheck.source==0x04);
  // PM1 unreadable: boot too (setup() re-checks 5 V before finishing).
  reset();usbStandby={UsbStandby::MAGIC,false};M5.In_I2C.dead=true;
  assert(!run(ESP_SLEEP_WAKEUP_TIMER) && finishStandby && !sleeps && M5.In_I2C.reads==3 && !M5.In_I2C.begun && !standbyRecheck.read);
  std::cout<<"PASS: production recheckUsbStandby: USB re-sleeps at once and keeps its period, a 5 V reading stuck after the unplug is powered off, unplugged or unreadable boots to finish, the bus always released\n";
}
'''
with tempfile.TemporaryDirectory(prefix="usb-standby-") as tmp:
    path = Path(tmp)
    source = path / "check.cpp"
    body = function(sketch, "recheckUsbStandby")
    # HIL builds only: never part of this production check.
    body = re.sub(r"#if LAUNCHLAB_HIL.*?#endif\n", "", body, flags=re.S)
    source.write_text(prefix + body + tests)
    subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-O1", "-g", "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                    "-I" + str(root / "firmware/LaunchLabMini"), str(source), "-o", str(path / "check")], check=True)
    subprocess.run([str(path / "check")], check=True)

#!/usr/bin/env python3
"""The splash screen's real sketch code (docs/FIRMWARE_SPLASH.md): what a boot
shows and when it shows nothing, what ends it, and the USB requests, on the NOR
flash model with a display that records what it is sent. Also that the rig's
encoder and the vectors the website tests against are the firmware's, and that
the logo is the brand's."""
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests/fixtures/splash_vectors.json'
PALETTE = [0x0000, 0xF81F, 0x07E0, 0x1234, 0xFFFF]
SOURCE = (ROOT / 'LaunchLabMini/LaunchLabMini.ino').read_text()


def function(signature):
    start = SOURCE.index(signature)
    opening = SOURCE.index('{', start)
    assert ';' not in SOURCE[start:opening], signature
    end, depth = opening + 1, 1
    while depth:
        depth += (SOURCE[end] == '{') - (SOURCE[end] == '}')
        end += 1
    return SOURCE[start:end] + '\n'


PREFIX = r'''
#include <cassert>
#include <cstdarg>
#include <cstdio>
#include <deque>
#include <functional>
#include <iostream>
#include <string>
#include <vector>
#include "nor_flash.h"
namespace lgfx {
struct rgb565_t {uint16_t raw;};
struct LGFXBase {
  int rotation=0,brightness=0,starts=0,ends=0;std::vector<uint16_t> panel=std::vector<uint16_t>(135*240);
  std::function<void()> onRow;
  void pushImage(int x,int y,int w,int h,const rgb565_t *p){assert(!x && w==135 && h==1 && starts==ends+1);for(int i=0;i<w;++i)panel[y*135+i]=p[i].raw;if(onRow)onRow();}
  void startWrite(){++starts;}void endWrite(){++ends;}
  void setRotation(int r){rotation=r;}void setBrightness(int b){brightness=b;}
};
}
#include "splash_store.h"
#include "splash_setting.h"
#include "splash_screen.h"
#include "splash_show.h"
#include "fx_transfer.h"
#include "device_backup.h"
#include "settings_save.h"
#include "controls.h"
#include "display_orientation.h"
#include "analog_tachometer.h"
#define LOOP_HELPER
using SpiffsFlash=NorFlash;
static uint32_t clockMs=1000;static uint32_t millis(){return clockMs;}static int64_t esp_timer_get_time(){return int64_t(clockMs)*1000;}
static unsigned held=0,refuseAlloc=0;
#define MALLOC_CAP_SPIRAM 1
#define MALLOC_CAP_8BIT 2
static void *heap_caps_malloc(size_t n,int){if(refuseAlloc && !--refuseAlloc)return nullptr;++held;return std::malloc(n);}
static void heap_caps_free(void *p){if(p)--held;std::free(p);}
static void vTaskDelay(int){++clockMs;}
struct SerialFake {
  std::string out;std::deque<char> in;
  void println(const char *s){out+=s;out+='\n';}
  void printf(const char *f,...){char b[512];va_list a;va_start(a,f);std::vsnprintf(b,sizeof(b),f,a);va_end(a);out+=b;}
  int available(){return int(in.size());}int read(){const char c=in.front();in.pop_front();return uint8_t(c);}
}Serial;
static bool said(const char *s){return Serial.out.find(s)!=std::string::npos;}
static struct {lgfx::LGFXBase Display;}M5;
struct Snapshot {AnalogTachometer::Phase phase=AnalogTachometer::Phase::Ready;};
static struct {Snapshot now;int boundary=0;unsigned boundaries=0;Snapshot snapshot(){return now;}void displayBoundary(bool on){boundary+=on?1:-1;boundaries+=on;}}acquisition;
static struct {unsigned invalidated=0;void invalidate(){++invalidated;}}frameRows;
static struct {bool on=false;bool warned()const{return on;}}emptyBattery;
static struct {bool panelAsleep=false;}darkDisplay;static bool dark=false;static bool displayDark(uint32_t){return dark;}
static struct {bool on=false;bool running()const{return on;}}analysis;
static bool motionPending=false,powerKeyRequested=false,wipeBlocked=false,tournamentMode=false,finishStandby=false,displayFlipped=false,dirty=false;
namespace BleLink {static bool pairing=false;static bool comparison(uint32_t &,bool &){return pairing;}}
static Palette::Colors ui(){return Palette::builtIn(0x07ff,true);}
static int backlightValue(){return 51;}
enum {ESP_RST_POWERON,ESP_RST_SW,ESP_RST_PANIC,ESP_RST_INT_WDT,ESP_RST_TASK_WDT,ESP_RST_WDT,ESP_RST_DEEPSLEEP,ESP_RST_BROWNOUT};
static int why=ESP_RST_POWERON;static int esp_reset_reason(){return why;}
static Controls::State controls;static SettingsSave settingsSave;static unsigned cancelled=0,synced=0;
static void cancelSettingEdit(){++cancelled;controls.page=Controls::Page::Settings;}static void syncNavigation(){++synced;dirty=true;}
static void effectReply(){}
static struct {unsigned touches=0;void touch(uint32_t){++touches;}}inactivity;
static struct {unsigned refusals=0;bool mid=false;void refused(uint32_t,bool m){++refusals;mid=m;}}usbCommands;
static SpiffsFlash spiffsFlash;
static Splash::Store<SpiffsFlash> splashStore;static Splash::Mode splashMode=Splash::Mode::Off;static SplashShow splashShow;
static FxTransfer::Receiver splashRx;static uint8_t *splashRxBytes=nullptr;
'''

TESTS = r'''
using Splash::Mode;using Op=Splash::Request::Op;using Phase=AnalogTachometer::Phase;
static void loop(){pollSplashRequest(acquisition.now);tickSplash(clockMs,acquisition.now);clockMs+=5;}
static std::vector<uint8_t> picture(unsigned colors,uint32_t seed) {
  std::vector<uint8_t> b(Splash::imageBytes(colors));
  for(size_t i=0;i<b.size();++i){seed=seed*1664525u+1013904223u;b[i]=i<2*colors?uint8_t(seed>>24):uint8_t((seed>>16)%colors);}
  return b;
}
static bool panelIs(const std::vector<uint8_t> &b) {
  const auto i=Splash::Image::of(b.data(),b.size(),unsigned((b.size()-Splash::PIXELS)/2));
  for(unsigned y=0;y<240;++y)for(unsigned x=0;x<135;++x)if(M5.Display.panel[y*135+x]!=i.color(i.row(y)[x]))return false;
  return true;
}
// The logo: the background at the edges, both of the theme's colors inside.
static bool panelIsLogo() {
  bool accent=false,text=false;const auto c=ui();
  for(unsigned x=0;x<135;++x)if(M5.Display.panel[x]!=c.background || M5.Display.panel[239*135+x]!=c.background)return false;
  for(auto p:M5.Display.panel){accent|=p==c.accent;text|=p==c.text;}
  return accent && text;
}
static std::string base64(const std::vector<uint8_t> &b) {
  static const char *d="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";std::string s;
  for(size_t i=0;i<b.size();i+=3) {
    const uint32_t v=uint32_t(b[i])<<16|uint32_t(i+1<b.size()?b[i+1]:0)<<8|(i+2<b.size()?b[i+2]:0);
    s+=d[v>>18];s+=d[v>>12&63];s+=i+1<b.size()?d[v>>6&63]:'=';s+=i+2<b.size()?d[v&63]:'=';
  }
  return s;
}
// A request as the site sends it: each line once the last was acknowledged.
static void send(Op op,Mode mode,const std::vector<uint8_t> &image={}) {
  const unsigned colors=image.empty()?0:unsigned((image.size()-Splash::PIXELS)/2);
  std::vector<uint8_t> frame(Splash::Request::MAX_BYTES);frame.resize(Splash::Request::encode(op,mode,image.data(),colors,frame.data()));
  Serial.out.clear();startSplashRequest();
  assert(said("SPLASH_READY max_chars=") && splashRx.active());
  const auto text=base64(frame);
  for(size_t at=0;at<text.size();at+=96) {
    const auto line=text.substr(at,96)+"\n";for(char c:line)Serial.in.push_back(c);
    Serial.out.clear();for(unsigned n=0;n<9 && !said("SPLASH_CHUNK");++n)loop();
    char want[40];std::snprintf(want,sizeof(want),"SPLASH_CHUNK chars=%u\n",unsigned(std::min(at+96,text.size())));assert(Serial.out==want);
  }
  Serial.out.clear();for(char c:std::string(".\n"))Serial.in.push_back(c);
  pollSplashRequest(acquisition.now);assert(!splashRx.active() && !held && !splashRxBytes && !splashRx.buffer());
}
static void restart(int reason=ESP_RST_POWERON,bool returning=false) {
  why=reason;splashShow=SplashShow();controls={};M5.Display=lgfx::LGFXBase();Serial.out.clear();acquisition={};bootSplash(returning);assert(!held);
}
static bool shownAtBoot(){return splashShow.shown() && M5.Display.starts==1 && M5.Display.ends==1 && M5.Display.brightness==51 && said("shown=1");}
static bool darkAtBoot(){return !splashShow.shown() && !M5.Display.starts && !M5.Display.brightness && said("shown=0");}

// The frames the rig and the website build, for the comparison below.
static void vectors() {
  auto print=[](const char *name,Op op,Mode mode,const std::vector<uint8_t> &b,unsigned colors) {
    std::vector<uint8_t> frame(Splash::Request::MAX_BYTES);const size_t n=Splash::Request::encode(op,mode,b.data(),colors,frame.data());
    std::printf("%s ",name);for(size_t i=0;i<n;++i)std::printf("%02x",frame[i]);std::printf("\n");
  };
  print("off",Op::Select,Mode::Off,{},0);print("launchlab",Op::Select,Mode::LaunchLab,{},0);print("custom",Op::Select,Mode::Custom,{},0);print("clear",Op::Clear,Mode::Off,{},0);
  std::vector<uint8_t> b;
  for(uint16_t c:{0x0000,0xf81f,0x07e0,0x1234,0xffff}){b.push_back(uint8_t(c));b.push_back(uint8_t(c>>8));}
  for(unsigned y=0;y<240;++y)for(unsigned x=0;x<135;++x)b.push_back(uint8_t((x*7+y*13)%5));
  print("put",Op::Put,Mode::Custom,b,5);
}

int main(int argc,char **) {
  if(argc>1){vectors();return 0;}
  {HistoryLog::Store<SpiffsFlash> log;log.open(spiffsFlash);assert(log.isOpen());}
  // Boot. Off, as a new unit is: nothing is drawn or lit, and the log line says so.
  restart();assert(darkAtBoot() && said("SPLASH_BOOT mode=off picture=0 shown=0") && !controls.splashPicture);
  splashMode=Mode::LaunchLab;restart();assert(shownAtBoot() && panelIsLogo() && M5.Display.rotation==DisplayOrientation::rotation(false));
  assert(!acquisition.boundaries);  // the sampler has not started
  displayFlipped=true;restart();assert(shownAtBoot() && M5.Display.rotation==DisplayOrientation::rotation(true));displayFlipped=false;
  // After a crash nothing of it runs, so a fault in it cannot keep the unit from starting.
  for(int r:{ESP_RST_PANIC,ESP_RST_INT_WDT,ESP_RST_TASK_WDT,ESP_RST_BROWNOUT}){restart(r);assert(darkAtBoot());}
  // The updater's restart, a wake, and a wake that returns to a page show it; the Bluetooth restart does not.
  for(int r:{ESP_RST_WDT,ESP_RST_SW,ESP_RST_DEEPSLEEP}){restart(r);assert(shownAtBoot());}
  restart(ESP_RST_DEEPSLEEP,true);assert(shownAtBoot());restart(ESP_RST_POWERON,true);assert(shownAtBoot());
  restart(ESP_RST_SW,true);assert(darkAtBoot());
  finishStandby=true;restart();assert(darkAtBoot());finishStandby=false;
  // Custom with no picture (the choice saved, the picture's save cut short): the logo, and Custom is not offered.
  splashMode=Mode::Custom;restart();assert(shownAtBoot() && panelIsLogo() && said("mode=custom picture=0") && !controls.splashPicture && splashChoice()==Mode::LaunchLab);
  splashMode=Mode::Off;restart();

  // USB `B` on a unit without a picture, then a picture sent: stored, chosen, saved and shown.
  Serial.out.clear();listSplash();
  assert(Serial.out=="SPLASH_LIST version=1 mode=off picture=none crc=00000000 colors=0 width=135 height=240 max_colors=168 show_ms=1500\n");
  const auto a=picture(168,1),b=picture(9,2);
  dirty=false;send(Op::Put,Mode::Custom,a);
  assert(said("SPLASH_OK op=put mode=custom picture=stored crc=") && said("unchanged=0") && splashMode==Mode::Custom && controls.splashPicture);
  assert(settingsSave.pending()==SettingsSave::Splash && splashShow.shown() && panelIs(a) && dirty && inactivity.touches);
  assert(acquisition.boundaries==1 && !acquisition.boundary && frameRows.invalidated);
  // It goes by itself, and the page is drawn next.
  dirty=false;for(unsigned t=0;t<1495;t+=5)loop();
  assert(splashShow.shown() && !dirty);loop();loop();assert(!splashShow.shown() && dirty);
  restart();assert(shownAtBoot() && panelIs(a) && controls.splashPicture);
  Serial.out.clear();listSplash();assert(said("mode=custom picture=stored") && said("colors=168"));
  // The same again: said to be unchanged, no flash work, still shown.
  {const auto w=spiffsFlash.writes,e=spiffsFlash.erases;settingsSave={};splashShow=SplashShow();send(Op::Put,Mode::Custom,a);
   assert(said("unchanged=1") && spiffsFlash.writes==w && spiffsFlash.erases==e && splashShow.shown() && !settingsSave.pending());}
  send(Op::Put,Mode::Custom,b);assert(said("SPLASH_OK op=put") && panelIs(b));
  // Another choice keeps the picture; back to it needs no upload.
  splashShow=SplashShow();send(Op::Select,Mode::Off);assert(said("SPLASH_OK op=select mode=off picture=stored") && !splashShow.shown() && splashMode==Mode::Off);
  send(Op::Select,Mode::LaunchLab);assert(said("mode=launchlab") && splashShow.shown() && panelIsLogo());
  send(Op::Select,Mode::Custom);assert(said("mode=custom") && panelIs(b));
  // An editor open on the device had what was there before.
  controls.page=Controls::Page::Edit;controls.setting=unsigned(Controls::Setting::Splash);cancelled=0;send(Op::Select,Mode::Off);assert(cancelled==1);
  controls.page=Controls::Page::Edit;controls.setting=0;send(Op::Select,Mode::Custom);assert(cancelled==1 && controls.page==Controls::Page::Edit);
  controls={};controls.splashPicture=true;

  // Nothing is written while a pull is measured, and the picture there stays.
  {const auto bytes=spiffsFlash.bytes;acquisition.now.phase=Phase::Launch;send(Op::Put,Mode::Custom,a);
   assert(Serial.out=="SPLASH_ERROR op=put reason=busy written=0\n" && spiffsFlash.bytes==bytes);acquisition.now={};
   motionPending=true;send(Op::Clear,Mode::Off);assert(said("reason=busy") && spiffsFlash.bytes==bytes && splashStore.stored());motionPending=false;}
  // A pull, a pairing number, the empty battery, the power button and a wipe each take the screen at once...
  auto up=[]{splashShow=SplashShow();showSplash();return splashShow.shown();};
  bool wipe=false;
  for(auto [on,off]:std::vector<std::pair<std::function<void()>,std::function<void()>>>{
      {[]{acquisition.now.phase=Phase::Launch;},[]{acquisition.now={};}},{[]{motionPending=true;},[]{motionPending=false;}},
      {[]{BleLink::pairing=true;},[]{BleLink::pairing=false;}},{[]{emptyBattery.on=true;},[]{emptyBattery.on=false;}},
      {[]{powerKeyRequested=true;},[]{powerKeyRequested=false;}},{[]{wipeBlocked=true;},[]{wipeBlocked=false;}},
      {[&]{controls.page=Controls::Page::Wipe;wipe=true;},[]{controls.page=Controls::Page::Main;}}}) {
    assert(up());on();dirty=false;tickSplash(clockMs,acquisition.now);assert(!splashShow.shown() && dirty);
    // ...and keep it from coming up.
    assert(!up());off();
  }
  assert(wipe && up());
  // Nor over a dark screen, in tournament mode, or while Analysis measures.
  for(bool *flag:{&dark,&darkDisplay.panelAsleep,&tournamentMode,&analysis.on}){*flag=true;assert(!up());*flag=false;}
  // A pull that begins while the picture is read keeps the panel to itself.
  {splashShow=SplashShow();const auto starts=M5.Display.starts;acquisition.now.phase=Phase::Launch;assert(!pushSplash(false) && !splashShow.shown() && M5.Display.starts==starts && !held);acquisition.now={};}

  // The picture went bad in flash: the logo, and it says why.
  {auto &byte=spiffsFlash.bytes[0x0E8000+5000];byte^=1;restart();assert(shownAtBoot() && panelIsLogo() && said("SPLASH_NOTICE picture_unreadable_using_logo"));byte^=1;}
  // No memory for it: the logo; none for a request: an error, and nothing held.
  refuseAlloc=1;restart();assert(shownAtBoot() && panelIsLogo());refuseAlloc=0;
  for(unsigned n:{1u,2u}){refuseAlloc=n;Serial.out.clear();startSplashRequest();assert(said("SPLASH_ERROR reason=out_of_memory") && !held && !splashRx.active());refuseAlloc=0;}
  // Removed: off, unless LaunchLab was chosen; asking for Custom then is refused.
  send(Op::Clear,Mode::Off);assert(said("SPLASH_OK op=clear mode=off picture=none") && !controls.splashPicture && splashMode==Mode::Off && !splashStore.stored());
  send(Op::Select,Mode::Custom);assert(Serial.out=="SPLASH_ERROR op=select reason=no_picture written=0\n" && splashMode==Mode::Off);
  send(Op::Put,Mode::Custom,a);send(Op::Select,Mode::LaunchLab);send(Op::Clear,Mode::Off);assert(said("mode=launchlab picture=none") && splashMode==Mode::LaunchLab);

  // A flash fault: an error, no half picture, and the choice in place before stays.
  spiffsFlash.failWriteIn=5;send(Op::Put,Mode::Custom,b);assert(said("SPLASH_ERROR op=put reason=write_failed") && splashMode==Mode::LaunchLab && !splashStore.stored());spiffsFlash.failWriteIn=0;
  // Damaged, cut off, or a byte that is not base64: nothing changes and nothing is held.
  {const auto bytes=spiffsFlash.bytes;
   startSplashRequest();for(char c:std::string("TExTAQAA\n.\n"))Serial.in.push_back(c);Serial.out.clear();loop();loop();assert(said("reason=invalid_request") && !held);
   startSplashRequest();for(char c:std::string("TExTAQAA\nTE"))Serial.in.push_back(c);loop();
   usbCommands={};Serial.out.clear();clockMs+=15000;loop();assert(said("reason=timeout") && !held && usbCommands.refusals==1 && usbCommands.mid);
   startSplashRequest();Serial.in.push_back('!');usbCommands={};Serial.out.clear();loop();assert(said("SPLASH_ERROR reason=") && !held && usbCommands.refusals==1);
   startSplashRequest();assert(held==2);startSplashRequest();assert(held==2);endSplashRequest();assert(!held);  // asked twice; the wipe page's cancel
   assert(spiffsFlash.bytes==bytes);}
  // No partition: said so, and the choices without a picture still work.
  spiffsFlash.bytes.assign(spiffsFlash.bytes.size(),0xff);restart();Serial.out.clear();listSplash();assert(said("picture=unavailable"));
  send(Op::Put,Mode::Custom,a);assert(said("reason=storage_unavailable"));send(Op::Select,Mode::Off);assert(said("SPLASH_OK op=select mode=off"));
  std::cout<<"PASS: what a boot shows, what ends the splash, and its USB requests, with the sketch's own code\n";
}
'''


def main():
    names = ['static Splash::Mode splashChoice(', 'static bool pushSplash(', 'static bool splashInTheWay(', 'static void showSplash(',
             'static void bootSplash(', 'LOOP_HELPER static void tickSplash(', 'LOOP_HELPER static void listSplash(', 'static void endSplashRequest(',
             'LOOP_HELPER static void startSplashRequest(', 'LOOP_HELPER static void runSplashRequest(', 'LOOP_HELPER static void pollSplashRequest(']
    # The first lines setup() shows it with, and the gate that holds the page back meanwhile.
    assert SOURCE.index('openHistoryLog();\n  disownLostNvs') < SOURCE.index('  bootSplash(restoredNavigation);') < SOURCE.index('screenReady=screen.createSprite')
    assert 'if(dirty && labDraw && !splashShow.shown() &&' in SOURCE
    code = PREFIX.replace('#include "nor_flash.h"\n', '#include "nor_flash.h"\n#include "history_log.h"\n', 1) + ''.join(map(function, names)) + TESTS
    with tempfile.TemporaryDirectory(prefix='launchlab-splash-') as temp:
        cpp, exe = Path(temp) / 'test.cpp', Path(temp) / 'test'
        cpp.write_text(code)
        subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++17', '-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                        '-I' + str(ROOT / 'tests/fakes'), '-I' + str(ROOT / 'LaunchLabMini'), '-I' + str(ROOT / 'LaunchLabRpm'), str(cpp), '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)
        frames = {name: bytes.fromhex(data) for name, data in
                  (line.split() for line in subprocess.run([str(exe), 'vectors'], check=True, capture_output=True, text=True).stdout.splitlines())}
    sys.modules.setdefault('serial', type(sys)('serial'))  # the rig modules open ports; the frames need none
    sys.path.insert(0, str(ROOT / 'tools/hil'))
    import splash
    image = b''.join(c.to_bytes(2, 'little') for c in PALETTE) + bytes((x * 7 + y * 13) % 5 for y in range(240) for x in range(135))
    rig = {'off': splash.frame(splash.SELECT, splash.OFF), 'launchlab': splash.frame(splash.SELECT, splash.LAUNCHLAB),
           'custom': splash.frame(splash.SELECT, splash.CUSTOM), 'clear': splash.frame(splash.CLEAR, splash.OFF),
           'put': splash.frame(splash.PUT, splash.CUSTOM, image)}
    assert rig == frames, 'firmware/tools/hil/splash.py frames a request differently'
    assert len(splash.picture()) == 2 * splash.MAX_COLORS + splash.WIDTH * splash.HEIGHT
    fixture = {'palette': PALETTE, 'pixel': '(x*7+y*13)%5', 'put_bytes': len(frames['put']), 'put_hash': frames['put'][-4:].hex(),
               'put_start': frames['put'][:32].hex(), **{name: frames[name].hex() for name in ('off', 'launchlab', 'custom', 'clear')}}
    if '--update' in sys.argv:
        FIXTURE.write_text(json.dumps(fixture, indent=1) + '\n')
    assert json.loads(FIXTURE.read_text()) == fixture, f'{FIXTURE.name} is not what the firmware encodes'
    # The public copy has the logo, not the brand's files it is made from.
    generator = ROOT.parent / 'scripts/build_splash_logo.py'
    if generator.exists():
        subprocess.run([sys.executable, str(generator), '--check'], check=True)


if __name__ == '__main__':
    main()

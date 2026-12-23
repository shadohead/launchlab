#!/usr/bin/env python3
"""The sketch's own part of Analysis's past spins, compiled from the sketch.

When their archive may be read (never beside a pull, a recording or a capture),
how much a loop pass reads, that everything large is asked for in PSRAM and
given back on leaving, that a save between two reads is listed again, and that
the next launch closes the page before its first frame. The buttons are in
check_controls_pipeline.py, the figures in test_spin_history.cpp.
"""
from pathlib import Path
import os
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "LaunchLabMini/LaunchLabMini.ino").read_text()


def function(name):
    match = re.search(r"LOOP_HELPER static [^\n{;]+\b" + name + r"\([^;]*?\)\s*\{", source)
    assert match, f"Production function missing: {name}"
    depth, cursor = 1, match.end()
    while depth:
        depth += (source[cursor] == "{") - (source[cursor] == "}")
        cursor += 1
    return source[match.start():cursor]


packets = source[source.index("struct CalibrationPacket {"):source.index("static uint32_t capturedAnalysisLaunch")]
loop = source[source.index("\nvoid loop() {"):]
# A launch taken in this pass must close the page before the frame it draws.
order = [loop.index(text) for text in ("while(acquisition.takeEvent(event))routeEvent", "  saveSettings(now,s)",
                                       "  tickSpinHistory(s);", "if(draw(s))")]
assert order == sorted(order), "tickSpinHistory runs after the pass's launches and saves, and before its frame"

prefix = r'''
#define LOOP_HELPER
#include "fakes/nor_flash.h"
#include "analog_tachometer.h"
#include "analysis_mode.h"
#include "controls.h"
#include "spin_history_view.h"
#include "../tools/ui_render/spin_fixture.h"
#include <cassert>
#include <cstdlib>
#include <iostream>
constexpr unsigned MALLOC_CAP_SPIRAM=1,MALLOC_CAP_8BIT=2;
static unsigned held=0,asked=0;static bool full=false;
static void *heap_caps_malloc(size_t n,unsigned caps){++asked;assert(caps==(MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));if(full)return nullptr;++held;return std::malloc(n);}
static void heap_caps_free(void *p){if(p){assert(held);--held;std::free(p);}}
static uint32_t clockMs=5000,lastDraw=0;static uint32_t millis(){return clockMs;}
static struct {template<class...T>void printf(const char*,T...){}size_t write(const uint8_t*,size_t n){return n;}} Serial;
struct Snapshot {AnalogTachometer::Phase phase=AnalogTachometer::Phase::Ready;};
static Controls::State controls;static AnalysisMode::Session analysis;
static bool motionPending=false,calibrationCapturePending=false,dirty=false;
static SpinHistory::Browser spinBrowser;static SpinHistory::Store *spinHistory=nullptr;
struct Flash:NorFlash {unsigned bytesRead=0;bool read(uint32_t at,void *out,size_t n){bytesRead+=unsigned(n);return NorFlash::read(at,out,n);}} static spiffsFlash;
'''

tests = r'''
using SpinFixture::Made;
static Made spin(float seconds){Made m;m.launchRpm=9000;m.seconds=seconds;return m;}
static void save(const Made &m){auto b=SpinFixture::packet(m);assert(Calibration::Archive::append(spiffsFlash,b.data(),b.size()));}
static CalibrationPacket *capture(const Made &m) {  // a stopped spin, still in RAM
  auto b=SpinFixture::packet(m);auto *p=new(std::malloc(sizeof(CalibrationPacket)+b.size())) CalibrationPacket;
  std::copy(b.begin(),b.end(),p->data());p->raw=b.size();
  if(latestCalibration)latestCalibration->next=p;else firstCalibration=p;
  return latestCalibration=p;
}
static unsigned pass(const Snapshot &s={}) {  // one loop pass, 20 ms, with a frame when one is due
  spiffsFlash.bytesRead=0;clockMs+=20;tickSpinHistory(s);
  if(dirty){lastDraw=clockMs;dirty=false;return 1;}
  return 0;
}
static bool reading(){for(unsigned i=0;i<spinHistory->count();++i)if(spinHistory->waiting(i))return true;return false;}
int main(){
  using Page=Controls::Page;using Phase=AnalogTachometer::Phase;
  auto layout=FlashLayout::historyLayout(1);FlashLayout::Superblock::Image image;layout.encode(image);spiffsFlash.write(0,image.data(),image.size());
  for(unsigned i=0;i<32;++i)save(spin(100+i));

  // Nothing is asked for and nothing read until a page is open.
  for(Page page:{Page::Main,Page::Analysis}){controls.page=page;for(unsigned i=0;i<20;++i){assert(!pass() && !spiffsFlash.bytesRead);}}
  assert(!asked && !spinHistory);

  // Opened beside a pull: the page has its memory and says it is reading, not that there are no spins.
  controls.page=Page::Analysis;spinBrowser.openList();motionPending=true;pass();
  assert(spinHistory && !spinHistory->listed() && !spiffsFlash.bytesRead);
  motionPending=false;spinBrowser.close();controls.page=Page::Main;pass();assert(!spinHistory && !held);asked=0;controls.page=Page::Analysis;

  // Opened: one PSRAM block, listed, then at most 1 KB a pass, and a few frames for 32 spins.
  spinBrowser.openList();
  const unsigned listing=33*16+2*FlashLayout::Superblock::Image().size();
  pass();assert(spinHistory && asked==1 && spinHistory->count()==32 && spiffsFlash.bytesRead<=listing+SpinHistory::Store::STEP_BYTES);
  unsigned frames=0,passes=0;
  while(reading()){frames+=pass();++passes;assert(spiffsFlash.bytesRead<=SpinHistory::Store::STEP_BYTES && passes<1000);}
  for(unsigned i=0;i<10;++i)frames+=pass();
  assert(passes>=64 && frames>2 && frames<=passes/5+2);
  assert(!pass() && !spiffsFlash.bytesRead);  // all read: no more reads and no more frames
  assert(spinHistory->spin(0).durationMs==131000 && spinHistory->spin(31).durationMs==100000);

  // A spin just stopped is there at once; its save is noticed, and it is not read again.
  auto *p=capture(spin(150));
  pass();assert(spinHistory->spin(0).durationMs==150000 && !spinHistory->waiting(0) && spinHistory->spin(0).sequence==33);
  assert(Calibration::Archive::append(spiffsFlash,p->data(),p->raw,&p->stored));
  pass();assert(spiffsFlash.bytesRead && spinHistory->count()==32 && spinHistory->spin(0).sequence==33 && !reading());
  pass();assert(!spiffsFlash.bytesRead);

  // Never beside a pull, a capture of its movement, or a spin still to be captured.
  spinBrowser.close();spinBrowser.openCompare();save(spin(90));p->stored.sequence+=1000;  // the list changed
  Snapshot pull;pull.phase=Phase::Launch;
  for(unsigned i=0;i<5;++i){pass(pull);assert(!spiffsFlash.bytesRead);}
  motionPending=true;pass();assert(!spiffsFlash.bytesRead);motionPending=false;
  calibrationCapturePending=true;pass();assert(!spiffsFlash.bytesRead);calibrationCapturePending=false;
  assert(spinBrowser.open());pass();assert(spiffsFlash.bytesRead);

  // The next launch: the page closes, and nothing is read while it is recorded.
  analysis.begin(1,true,9000,1000);assert(spinBrowser.open());
  pass();assert(!spinBrowser.open() && !spiffsFlash.bytesRead && spinHistory);
  analysis.interrupt(2000);for(unsigned i=0;i<5;++i){pass();assert(!spiffsFlash.bytesRead);}

  // Left while open, by any way out: closed, and the memory given back.
  spinBrowser.openList();pass();controls.page=Page::Main;pass();assert(!spinBrowser.open() && !spinHistory && !held);

  // An archive that could not be read once is read again a second later, on the page as it is and after reopening it.
  controls.page=Page::Analysis;spiffsFlash.failReads=1000000;spinBrowser.openList();
  for(unsigned i=0;i<20;++i)pass();
  assert(spinHistory && spinHistory->listed() && !spinHistory->readable());
  unsigned drawn=0;for(unsigned i=0;i<500;++i)drawn+=pass();assert(drawn<=1);  // still failing: no frames for nothing
  spiffsFlash.failReads=0;for(unsigned i=0;i<60;++i)pass();
  assert(spinHistory->readable() && spinHistory->count()==32);
  spinBrowser.close();controls.page=Page::Main;pass();assert(!spinHistory && !held);

  // No memory: said on the page (SpinHistoryUI), asked for once a second, and then read.
  controls.page=Page::Analysis;spinBrowser.openList();full=true;const unsigned before=asked;clockMs+=2000;
  for(unsigned i=0;i<100;++i)pass();
  assert(!spinHistory && asked-before>=2 && asked-before<=3);
  full=false;for(unsigned i=0;i<60;++i)pass();assert(spinHistory && spinHistory->count()==32);
  controls.page=Page::Main;pass();assert(!held);std::free(firstCalibration);
  std::cout<<"PASS: past spins are read 1 KB a pass in PSRAM, never beside a pull or a recording, and close on the next launch\n";
}
'''

with tempfile.TemporaryDirectory(prefix="launchlab-spin-history-") as directory:
    cpp = Path(directory) / "test.cpp"
    exe = Path(directory) / "test"
    cpp.write_text(prefix + packets + function("tickSpinHistory") + tests)
    subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-O1", "-g", "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                    "-I" + str(root / "tests"), "-I" + str(root / "tests/fakes"), "-I" + str(root / "LaunchLabMini"),
                    "-I" + str(root / "LaunchLabRpm"), str(cpp), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)

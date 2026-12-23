#!/usr/bin/env python3
"""What the sketch draws over a page, and what is left of it afterwards.

Runs draw()'s own Analysis cache and overlay lines on a canvas of real pixels.
Analysis keeps its upper rows from frame to frame (AnalysisUI::Cache), so
after a notice, a phone's banner or a pairing number has gone the page must be
the one a full redraw gives, pixel for pixel. The empty battery's notice is on
top of all of them and leaves a pairing number readable.
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
source = (Path(sys.argv[1]) if len(sys.argv) > 1 else root / 'LaunchLabMini/LaunchLabMini.ino').read_text()


def between(first, last):
    start = source.index(first)
    return source[start:source.index(last, start)]


cache = between('  const bool cacheAnalysis=screenReady', '  const int cx=view.width()/2;')
overlays = between('  BleLink::drawIcon(view', '  // An internal canvas is pushed by DMA')
ble = (root / 'LaunchLabMini/ble_link.h').read_text()
start = ble.index('template<class Canvas>\ninline void drawIcon(') if 'template<class Canvas>\ninline void drawIcon(' in ble else ble.index('inline void drawIcon(')
icon = ble[start:ble.index('\n}\n', start) + 3]

code = r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <iostream>
#include <memory>
#include <string>
#include <vector>
static constexpr uint16_t TFT_BLACK=0,TFT_WHITE=1,TFT_DARKGREY=2,TFT_CYAN=3,TFT_ORANGE=4;
static constexpr int top_center=0,top_left=1,top_right=2;
namespace fonts {static int Font0=0,Font4=4,Font2=2,Font6=6;}
namespace lgfx {
// Every shape lands on its pixels; a glyph is a pattern of its own in its cell.
struct LGFXBase {
  std::vector<uint16_t> at=std::vector<uint16_t>(135*240,0xdead);
  uint16_t ink=0;int datum=top_center;
  int width()const{return 135;}int height()const{return 240;}
  void drawPixel(int x,int y,uint16_t c){if(x>=0 && x<135 && y>=0 && y<240)at[y*135+x]=c;}
  void fillRect(int x,int y,int w,int h,uint16_t c){for(int j=y;j<y+h;++j)for(int i=x;i<x+w;++i)drawPixel(i,j,c);}
  void fillScreen(uint16_t c){fillRect(0,0,135,240,c);}
  void drawFastHLine(int x,int y,int w,uint16_t c){fillRect(x,y,w,1,c);}
  void drawFastVLine(int x,int y,int h,uint16_t c){fillRect(x,y,1,h,c);}
  void drawRect(int x,int y,int w,int h,uint16_t c){drawFastHLine(x,y,w,c);drawFastHLine(x,y+h-1,w,c);drawFastVLine(x,y,h,c);drawFastVLine(x+w-1,y,h,c);}
  void drawRoundRect(int x,int y,int w,int h,int,uint16_t c){drawRect(x,y,w,h,c);}
  void fillRoundRect(int x,int y,int w,int h,int,uint16_t c){fillRect(x,y,w,h,c);}
  void fillCircle(int x,int y,int r,uint16_t c){fillRect(x-r,y-r,2*r+1,2*r+1,c);}
  void drawCircle(int x,int y,int r,uint16_t c){drawRect(x-r,y-r,2*r+1,2*r+1,c);}
  void drawLine(int x0,int y0,int x1,int y1,uint16_t c){const int n=std::max({1,std::abs(x1-x0),std::abs(y1-y0)});for(int i=0;i<=n;++i)drawPixel(x0+(x1-x0)*i/n,y0+(y1-y0)*i/n,c);}
  void fillTriangle(int x0,int y0,int x1,int y1,int x2,int y2,uint16_t c){drawTriangle(x0,y0,x1,y1,x2,y2,c);}
  void drawTriangle(int x0,int y0,int x1,int y1,int x2,int y2,uint16_t c){drawLine(x0,y0,x1,y1,c);drawLine(x1,y1,x2,y2,c);drawLine(x2,y2,x0,y0,c);}
  void setTextDatum(int d){datum=d;}void setTextColor(uint16_t c,uint16_t){ink=c;}
  static int cell(int font){return font==6?27:font==4?14:font==2?7:6;}
  int textWidth(const char *t,const int *font){return int(std::strlen(t))*cell(*font);}
  void drawString(const char *t,int x,int y,int font) {
    const int w=cell(font),h=font==6?48:font==4?26:font==2?16:8,all=int(std::strlen(t))*w;
    x=datum==top_left?x:datum==top_right?x-all:x-all/2;
    for(;*t;++t,x+=w)for(int j=0;j<h;++j)for(int i=0;i<w-1;++i)if((i*7+j*5+*t)%3==0)drawPixel(x+i,y+j,ink);
  }
};
}
#include "analysis_ui.h"
#include "low_battery.h"
#include "bluetooth_setting.h"
namespace BleLink {
enum class State:uint8_t {Off,Ready,Connected};
static State shown=State::Connected;static bool bannerShown=false,bannerConnected=true;
static bool pairing=false;
static bool comparison(uint32_t &number,bool &){number=123456;return pairing;}
''' + icon + r'''
}
static struct {uint8_t getRotation(){return 0;}} Display;
static struct {decltype(Display) &Display=::Display;} M5;
static void heap_caps_free(void *){}
static struct {Controls::Page page=Controls::Page::Analysis;} controls;
static struct {bool open()const{return false;}} spinBrowser;
static AnalysisUI::Cache analysisCache;static uint8_t analysisCacheRotation=0xff;
static bool screenReady=true,diagnostics=false,tournamentMode=false,bluetoothOn=true,bluetoothAtBoot=true;
static EmptyBattery emptyBattery;static AnalysisMode::Session analysis;
static const Palette::Colors colors=Palette::builtIn(0x07ff,true);
// draw(), on Analysis: its cache lines, the page, then its overlay lines.
static void draw(lgfx::LGFXBase &view,uint64_t nowUs) {
''' + cache + r'''
  assert(cacheAnalysis);
  static const LaunchMotion::Trace motion{};static const AnalogTachometer::Curve curve{};
  AnalysisUI::draw(view,analysis,nowUs,nullptr,MicView::Mic::On,motion,false,false,colors,curve,"READY",true,&analysisCache);
''' + overlays + r'''
}
static lgfx::LGFXBase whole(uint64_t now){lgfx::LGFXBase g;analysisCache.invalidate();draw(g,now);analysisCache.invalidate();return g;}
static unsigned rows(const lgfx::LGFXBase &a,const lgfx::LGFXBase &b,int &first) {
  unsigned n=0;first=-1;
  for(int y=0;y<240;++y)if(std::memcmp(&a.at[y*135],&b.at[y*135],270)){++n;if(first<0)first=y;}
  return n;
}
int main() {
  ControlsUI::colors=colors;
  struct Over {const char *name;void (*set)(bool);};
  static const Over over[]={
    {"the empty battery notice",[](bool on){emptyBattery={};for(int i=0;on && i<3;++i)emptyBattery.sample(3190,true);}},
    {"the pairing number",[](bool on){BleLink::pairing=on;}},
    {"the phone banner",[](bool on){BleLink::bannerShown=on;}},
    {"the restart notice",[](bool on){bluetoothOn=!on;}},
  };
  const auto none=[&]{for(const auto &o:over)o.set(false);};
  unsigned left=0;
  // Before a launch, in a spin, and stopped: each kept the rows of its own.
  for(unsigned state=0;state<3;++state) {
    analysis={};uint64_t now=1500000;
    if(state)analysis.begin(1,true,6000,1000000);
    if(state==2){analysis.stop(9000000);now=9500000;}
    none();const auto clean=whole(now);
    for(const auto &o:over) {
      lgfx::LGFXBase view;none();analysisCache.invalidate();draw(view,now);
      o.set(true);draw(view,now);draw(view,now);
      int first=0;assert(rows(view,clean,first));  // it does show
      none();draw(view,now);
      if(const unsigned n=rows(view,clean,first)) {
        std::cout<<o.name<<" stayed on "<<(state==0?"the ready":state==1?"the running":"the stopped")<<" Analysis page: "<<n<<" rows from "<<first<<"\n";++left;
      }
    }
  }
  assert(!left);
  // The notice is the player's five seconds to plug in: over everything else,
  // and clear of a pairing number, which A may be about to confirm.
  none();over[1].set(true);const auto number=whole(1500000);
  over[0].set(true);const auto both=whole(1500000);
  none();over[0].set(true);const auto alone=whole(1500000);
  int first=0;
  if(!rows(both,number,first))std::cout<<"a pairing number hid the empty battery notice\n";
  assert(rows(both,number,first)>=50 && first>=122);
  assert(!std::memcmp(&both.at[225*135],&number.at[225*135],15*270));  // the pairing keys too
  over[3].set(true);const auto restart=whole(1500000);
  assert(!std::memcmp(&restart.at[86*135],&alone.at[86*135],48*270));
  std::cout<<"PASS: a notice, a banner or a pairing number leaves nothing on the cached Analysis page; the empty battery notice is always seen\n";
}
'''
with tempfile.TemporaryDirectory(prefix='launchlab-overlays-') as directory:
    build = Path(directory)
    (build / 'overlays.cpp').write_text(code)
    subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++17', '-O1', '-g', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-DVQF_SINGLE_PRECISION', '-I' + str(root / 'tests/fakes'), '-I' + str(root / 'LaunchLabMini'),
                    '-I' + str(root / 'LaunchLabRpm'), str(build / 'overlays.cpp'), '-o', str(build / 'overlays')], check=True)
    subprocess.run([str(build / 'overlays')], check=True)

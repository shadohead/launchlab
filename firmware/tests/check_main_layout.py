#!/usr/bin/env python3
"""Exercise extracted main-screen layout with synthetic states and geometry.

This host contract test uses conservative font envelopes, not raster pixels.
It extracts the production status and drawing functions.
"""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / "firmware/LaunchLabMini/LaunchLabMini.ino").read_text()
acquisition = (root / "firmware/LaunchLabMini/acquisition.h").read_text()

def function(text, signature):
    start = text.index(signature)
    opening = text.index("{", start)
    depth = 0
    for cursor in range(opening, len(text)):
        depth += (text[cursor] == "{") - (text[cursor] == "}")
        if depth == 0:
            return text[start:cursor + 1]
    raise RuntimeError("Unbalanced production function")

draw = function(source, "static bool draw(const Snapshot &s)")
assert draw.count("view.fillScreen(colors.background)") == 1
assert "if(!cacheAnalysis)view.fillScreen(colors.background)" in draw
start = source.index("    const bool sessionNotice=")
end = source.index("\n  }\n  if(!tournamentMode", start)
main = source[start:end]
prefix = r'''
#include "appearance.h"
#include "analog_tachometer.h"
#include "launch_motion.h"
#include "mount_orientation.h"
#include <cassert>
#include <cmath>
#include <cstring>
#include <string>
#include <vector>
#include <iostream>
static constexpr uint16_t TFT_BLACK=0,TFT_WHITE=0xffff,TFT_DARKGREY=0x7bef,TFT_ORANGE=0xfd20,TFT_GREEN=0x07e0;
static constexpr int top_center=0,top_left=1;
// No battle is open here: the main screen as it is without one. The battle
// cards have their own checks (test_battle_ui, check_ui_render).
namespace Battle {struct Rival {};struct Session {enum class View:uint8_t {None,Versus,Pick,Result};};}
namespace BattleUI {template<class G,class C,class T>void versus(G &,const C &,const char *,T,const Battle::Rival &){assert(false);}}
static const Battle::Rival *battleRival=nullptr;static const auto battleCard=Battle::Session::View::None;
namespace fonts {static int Font6=6,Font4=4,Font2=2;}
namespace lgfx {
class LGFXBase {
public:
  struct Text {std::string value; int x,y,font; uint16_t color;};
  std::vector<Text> texts;
  std::vector<std::pair<int,int>> bubbles;
  uint16_t color=0;
  int width()const{return 135;}
  void setTextDatum(int){}
  void setTextColor(uint16_t c,uint16_t){color=c;}
  int textWidth(const char *s,const int *font)const{return int(std::strlen(s))*(*font==6?30:*font==4?20:6);}
  void drawString(const char *s,int x,int y,int font){
    const int w=textWidth(s,&font),h=font==6?48:font==4?26:16;
    assert(x-w/2>=0 && x+(w+1)/2<=135 && y>=0 && y+h<=240);
    texts.push_back({s,x,y,font,color});
  }
  void drawCircle(int x,int y,int r,uint16_t){assert(x-r>=0 && x+r<135 && y-r>=0 && y+r<240);}
  void drawFastHLine(int x,int y,int w,uint16_t){assert(x>=0 && x+w<=135 && y>=0 && y<240);}
  void drawFastVLine(int x,int y,int h,uint16_t){assert(x>=0 && x<135 && y>=0 && y+h<=240);}
  std::vector<std::pair<int,int>> arrow;
  void fillTriangle(int a,int b,int c,int d,int e,int f,uint16_t){
    for(auto point:{std::make_pair(a,b),std::make_pair(c,d),std::make_pair(e,f)}){
      const auto [x,y]=point;
      assert(x>=0 && x<135 && y>=115 && y<213 && std::hypot(x-67,y-164)>39);
      arrow.push_back(point);
    }
  }
  void fillCircle(int x,int y,int r,uint16_t){drawCircle(x,y,r,0);bubbles.emplace_back(x,y);}
};
}
#include "palette.h"
#include "theme_library.h"
#include "screens_ui.h"
static uint32_t hostNow=2000,newSessionAt=0;
static uint32_t millis(){return hostNow;}
static BeyCompass::Mode compassMode=BeyCompass::Mode::Right;static bool drawnArrow=false;
static StickS3Level level;static MountOrientation::Mode liveMount=MountOrientation::Mode::Top;
static StickS3Level::Reading drawnLevel;
static bool flip=false;
static Appearance::Theme theme=Appearance::Theme::Classic;
static bool visibleDisplayFlipped(){return flip;}
static Appearance::Theme visibleTheme(){return theme;}
static uint16_t themeAccent(){return Appearance::accent(theme);}
static Palette::Colors ui(){return Themes::builtIn(theme);}
struct Snapshot {
  bool ready=true,suspended=false,resting=false,valid=false,signalFault=false,belowMinLatest=false;
  float resultRpm=0;
  AnalogTachometer::Phase phase=AnalogTachometer::Phase::Ready;
'''
prefix += function(acquisition, "const char *stateName() const")
prefix += function(acquisition, "bool tooSlow() const")
prefix += function(acquisition, "const char *statusName() const") + "\n};\n"
prefix += function(source, "static void drawLiveLevel(")
prefix += "\nstatic void drawMain(lgfx::LGFXBase &view,const Snapshot &s){const int cx=67;const Palette::Colors colors=ui();" + main + "\n}\n"
# Run both display paths with a pull arriving after composition. Every bus
# transaction needs two recorder marks and must finish its DMA before closing.
prefix += r'''
#include "frame_rows.h"
static int pushes=0,marks=0;
static bool stress=false,writing=false,boundary=false,queued=false;
static uint8_t frameRotation=0;
static int64_t effectReadUs=0;
static struct {
  Snapshot state;
  Snapshot snapshot(){return state;}
  void displayBoundary(bool on){assert(on!=boundary && !writing);boundary=on;++marks;}
} acquisition;
static struct {
  struct {
    void startWrite(){assert(boundary && !writing);writing=true;}
    void endWrite(){assert(boundary && writing && !queued);writing=false;}
    int getRotation(){return 0;}
    void setClipRect(int,int,int,int){assert(writing);}
    void clearClipRect(){assert(writing && !queued);}
    void waitDMA(){assert(writing && queued);queued=false;}
  } Display;
} M5;
static struct {
  uint32_t pixels[8]={};
  void *getBuffer(){return pixels;}
  int width(){return 4;}int height(){return 4;}
  void pushSprite(int,int){assert(boundary && writing);queued=true;++pushes;}
} screen;
namespace PowerSavers {static struct {bool changedRowsOnly=true;}settings;}
static FrameRows frameRows;
static bool present(bool screenReady,bool launchAfterComposition=false){
'''
prefix += draw[draw.index("  auto beginPush="):draw.index("  const bool cacheAnalysis=")]
prefix += 'if(launchAfterComposition)acquisition.state.phase=AnalogTachometer::Phase::Launch;\n'
prefix += draw[draw.index("  if(screenReady) {", draw.index("// An internal canvas")):draw.index("  if(effectReadUs)")]
prefix += 'return true;}\n'
assert draw.index("frameRows.present(")<draw.index("bestEffect.presented(")<draw.index("bestEffect.takeCue()")
for clock in ("editorEffect","bestEffect"):
    prepared=draw.index(f"prepareEffect({clock}.effect())")
    assert prepared<draw.index("effectStarted=esp_timer_get_time()",prepared)<draw.index("drawEffect(effect,",prepared)
tests = r'''
int main(){
  using Mode=BeyCompass::Mode;using State=StickS3Level::State;
  for(int i=0;i<360;++i)for(bool reverse:{false,true})for(Mode mode:{Mode::Right,Mode::Left,Mode::Off}) {
    const float a=i*0.017453293f;
    const auto r=StickS3Level::forDisplay({State::Valid,30,cosf(a),sinf(a)},reverse);
    lgfx::LGFXBase g; ScreensUI::level(g,ui(),67,r,mode);
    assert(g.bubbles.size()==1 && g.bubbles[0]==std::make_pair(67+int(lroundf(32*r.right)),164+int(lroundf(32*r.down))));
    if(mode==Mode::Off){assert(g.arrow.empty());continue;}
    // The head sits at the travel bearing and points radially outward.
    assert(g.arrow.size()==3);  // Exactly one triangle, with no trailing arc.
    const auto [x,y]=g.arrow[0];const auto [u,v]=g.arrow[1];const auto [w,z]=g.arrow[2];
    const float dx=x-(u+w)/2.f,dy=y-(v+z)/2.f;
    const auto dir=BeyCompass::travel(r,mode);
    assert((x-67)*dir.x+(y-164)*dir.y>47 && dx*dir.x+dy*dir.y>7);
    assert(std::fabs(dir.x*r.right+dir.y*r.down)<1e-5f);
    assert((dir.y*r.right-dir.x*r.down)*(mode==Mode::Right?1:-1)>.999f);
  }
  // Independent physical cases. A positive Y rotation lowers the right edge,
  // and a positive X rotation raises the far edge. Project world UP exactly
  // as motion acquisition does. Do not infer the expectation from the dot.
  const float c=std::cos(.16f),s=std::sin(.16f),up[]={0.f,0.f,1.f};
  struct Case {LaunchMotion::Quaternion pose;int rightX,rightY;};
  const Case casesByEdge[]={
    {{c,0,s,0},0,-1},  // right down -> away
    {{c,0,-s,0},0,1},  // left down -> toward
    {{c,s,0,0},1,0},   // near down -> right
    {{c,-s,0,0},-1,0}  // far down -> left
  };
  for(auto e:casesByEdge)for(bool flip:{true,false})for(auto mode:{Mode::Right,Mode::Left}){
    const auto r=StickS3Level::forDisplay(LaunchMotion::levelAt(e.pose,up),flip);
    const int sign=(flip?1:-1)*(mode==Mode::Right?1:-1);
    lgfx::LGFXBase g;ScreensUI::level(g,ui(),67,r,mode);
    assert(g.arrow.size()==3);
    assert(g.arrow[0]==std::make_pair(67+48*sign*e.rightX,164+48*sign*e.rightY));
  }
  for(auto state:{State::Moving,State::Unavailable,State::Valid}){
    lgfx::LGFXBase g;ScreensUI::level(g,ui(),67,{state,state==State::Valid?2.f:20.f,.03f,0});assert(g.arrow.empty());
  }
  const StickS3Level::Reading flat{State::Valid,2,.066f,0},near{State::Valid,2.01f,.067f,0},turned{State::Valid,2.01f,.067f,.004f};
  const StickS3Level::Reading tilted{State::Valid,2.51f,.0837f,0};
  assert(BeyCompass::changed(tilted,flat,Mode::Right,false) && BeyCompass::changed(flat,near,Mode::Left,true));
  assert(BeyCompass::changed(near,turned,Mode::Right,true) && !BeyCompass::changed(turned,near,Mode::Off,false));
  // Between 2 and 2.5 degrees the arrow stays as it was drawn.
  assert(!BeyCompass::changed(near,flat,Mode::Right,false) && !BeyCompass::changed(near,tilted,Mode::Right,true));
  uint32_t hashes[FrameRows::BYTES/sizeof(uint32_t)];frameRows.begin(hashes);
  assert(!present(true,true) && !marks && !pushes && !present(false) && !marks);
  acquisition.state.phase=AnalogTachometer::Phase::Ready;
  assert(present(true) && marks==2 && pushes==1);
  assert(present(true) && marks==2 && pushes==1);
  screen.pixels[0]++;assert(!present(true,true) && marks==2 && pushes==1);
  stress=true;assert(present(true) && marks==4 && pushes==2);
  assert(present(false) && marks==6 && !boundary);
  PowerSavers::settings.changedRowsOnly=false;stress=false;
  assert(!present(true) && marks==6);
  unsigned cases=0;
  for(unsigned state=0;state<10;++state)for(unsigned rpm=0;rpm<3;++rpm)
  for(bool reversed:{false,true})for(unsigned palette=0;palette<Appearance::THEMES;++palette)
  for(unsigned feed=0;feed<5;++feed)for(unsigned notice:{0u,1000u,1500u}){
    Snapshot s;s.suspended=state==0 || state==8;s.resting=state==8;s.ready=state!=1;s.signalFault=state==2;
    s.phase=state==3?AnalogTachometer::Phase::Paused:state==4?AnalogTachometer::Phase::Settling:
      state==6?AnalogTachometer::Phase::Launch:state==7 || state==9?AnalogTachometer::Phase::Hold:AnalogTachometer::Phase::Ready;
    s.belowMinLatest=state==9;  // a pull Min RPM kept back, rearming
    s.valid=rpm!=0;s.resultRpm=rpm==1?8123:99999;
    flip=reversed;theme=Appearance::Theme(palette);newSessionAt=notice?hostNow-notice:0;level={};
    if(feed==0)level.feed(0,0,1,hostNow);
    if(feed==1)level.feed(.5f,0,std::sqrt(.75f),hostNow);
    if(feed==2)level.feed(.35355339f,.35355339f,std::sqrt(.75f),hostNow);
    if(feed==3)level.feed(0,0,0,hostNow);
    if(feed==4)level.feed(0,0,1,hostNow-StickS3Level::STALE_MS-1);
    lgfx::LGFXBase g;drawMain(g,s);
    // Five digits are drawn one by one, 26 px apart, in the same big font as
    // four (10,000 RPM and up used to drop to the small one): join them.
    if(rpm==2) {
      assert(g.texts.size()==8);
      for(int i=1;i<5;++i)assert(g.texts[1+i].font==6 && g.texts[1+i].y==47 && g.texts[1+i].x==g.texts[i].x+26 && g.texts[1+i].color==g.texts[1].color);
      assert(g.texts[3].x==67);
      for(int i=0;i<4;++i){g.texts[1].value+=g.texts[2].value;g.texts.erase(g.texts.begin()+2);}
    }
    assert(g.texts.size()==4);
    const bool shown=notice && notice<1500 && state==5;
    assert(g.texts[0].value==(shown?"New session ready":state==9?"TOO SLOW":s.stateName()));
    if(state==7)assert(g.texts[0].value=="REARM" && g.texts[0].color==ui().ready);
    if(state==9)assert(g.texts[0].color==ui().warning);
    assert(g.texts[0].y==8 && g.texts[0].font==2);
    assert(g.texts[1].value==(rpm==0?"--":rpm==1?"8123":"99999") && g.texts[1].y==47);
    assert(g.texts[1].font==6);
    assert(g.texts[1].color==(palette==0?TFT_WHITE:Appearance::accent(theme)));
    assert(g.texts[2].value=="RPM" && g.texts[2].y==99 && g.texts[2].font==2);
    assert(g.texts[3].y==213 && g.texts[3].font==2);
    assert(g.arrow.empty()==(feed!=1 && feed!=2));
    assert(g.bubbles.size()==(feed<3?1u:0u));
    if(drawnLevel.valid())assert(std::hypot(drawnLevel.right*32,drawnLevel.down*32)+5<=38.001f);
    ++cases;
  }
  std::cout<<"PASS: "<<cases<<" extracted production main-screen layout states, small status, TOO SLOW after a pull below Min RPM, notice gating, one RPM size/accent, enlarged level bounds, both flips and all ten themes\n";
}
'''
# The canvas prefers PSRAM, leaving internal RAM for BLE, and falls back to internal.
canvas=source[source.index("screen.setColorDepth(16);"):source.index('DISPLAY_NOTICE direct_draw_fallback')]
sprite="screenReady=screen.createSprite("
assert canvas.index("screen.setPsram(canvasPsram);")<canvas.index(sprite)<canvas.index("if(!screenReady){screen.setPsram(!canvasPsram);"+sprite)
# Bluetooth at boot: read before the canvas and the IMU owner allocate; nothing of
# BLE starts from it being off, and the restart waits for a pull and saves first.
assert source.index("bluetoothAtBoot=bluetoothOn;")<source.index("screen.setPsram(canvasPsram);")<source.index("for(unsigned attempt=0;attempt<3 && !startMotion();")
# Nor does a phone reach a stick from its wipe on (check_wipe_pipeline).
assert "BleLink::tick(millis(),bluetoothAtBoot && !wipeBlocked," in source
restart=source[source.index("LOOP_HELPER static void restartForBluetooth("):]
restart=restart[:restart.index("ESP.restart();")]
assert restart.index("BleLink::replyFlushed(now)")<restart.index("flushForShutdown(now,s,ShutdownWhy::Restart)!=ShutdownFlush::Ready")
assert restart.index("s.phase==AnalogTachometer::Phase::Launch || motionPending")<restart.index("flushForShutdown(now,s,ShutdownWhy::Restart)!=ShutdownFlush::Ready")<restart.index("settingsSave.pending()&SettingsSave::Bluetooth")<restart.index("BLUETOOTH_RESTART")
# From the Bluetooth page it comes back to that page; only a restart does, not a wake from sleep.
assert restart.index("settingsSave.pending()&SettingsSave::Bluetooth")<restart.index("controls.page==Controls::Page::Bluetooth && !saveWakeNavigation()")<restart.index("BLUETOOTH_RESTART")
assert "if(valid && esp_reset_reason()==ESP_RST_SW)Controls::afterRestart(restored);\n    if(valid && consumed){controls=restored;" in source
with tempfile.TemporaryDirectory(prefix="launchlab-main-layout-") as directory:
    build=Path(directory); cpp=build/"test.cpp"; exe=build/"test"
    cpp.write_text(prefix+tests)
    subprocess.run([os.environ.get("CXX","c++"),"-std=c++17","-O1","-g","-fsanitize=address,undefined",
                    "-fno-omit-frame-pointer","-I"+str(root/"firmware/tests/fakes"),
                    "-I"+str(root/"firmware/LaunchLabMini"),"-I"+str(root/"firmware/LaunchLabRpm"),
                    str(cpp),"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)

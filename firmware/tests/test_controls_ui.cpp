// Bounds checks for the actual compact renderers. Device fonts are inspected
// after flashing; these deliberately conservative host metrics catch overflow.
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <cstdint>
#include <array>
#include <iostream>
#include <memory>
#include <string>
#include <vector>
static constexpr uint16_t TFT_BLACK=0,TFT_WHITE=1,TFT_DARKGREY=2,TFT_CYAN=3,TFT_ORANGE=4;
static constexpr int top_center=0,top_left=1,top_right=2;
namespace fonts {static int Font4=4,Font2=2;}
namespace lgfx {
struct LGFXBase {
  unsigned strings=0,footers=0;
  uint16_t ink=0;
  int datum=top_center;
  std::vector<int> valueEdges;
  std::vector<int> valueFonts;
  std::vector<std::array<int,4>> spans; // left, right, y and font of every string
  std::vector<std::string> texts;
  bool drew(const char *text)const{return std::find(texts.begin(),texts.end(),text)!=texts.end();}
  int width(){return 135;}
  void setTextDatum(int d){datum=d;}void setTextColor(uint16_t color,uint16_t){ink=color;}
  std::vector<std::array<int,4>> fills,frames; // x, y, width and height of filled and outlined rectangles
  void bounds(int x,int y,int w,int h){assert(x>=0 && y>=0 && x+w<=135 && y+h<=240);}
  void fillRect(int x,int y,int w,int h,uint16_t){bounds(x,y,w,h);fills.push_back({x,y,w,h});}
  void drawFastHLine(int x,int y,int w,uint16_t){bounds(x,y,w,1);}
  void drawFastVLine(int x,int y,int h,uint16_t){bounds(x,y,1,h);}
  void drawLine(int a,int b,int c,int d,uint16_t){bounds(a,b,1,1);bounds(c,d,1,1);}
  void fillScreen(uint16_t){}
  void fillRoundRect(int x,int y,int w,int h,int,uint16_t){fillRect(x,y,w,h,0);}
  void drawRoundRect(int x,int y,int w,int h,int,uint16_t){bounds(x,y,w,h);frames.push_back({x,y,w,h});}
  // Filled circles are counted: the Beyblade X page fills its button while held.
  std::vector<std::array<int,2>> bubbles;
  void drawCircle(int x,int y,int r,uint16_t){assert(x-r>=0 && x+r<135 && y-r>=0 && y+r<240);}
  void fillCircle(int x,int y,int r,uint16_t){drawCircle(x,y,r,0);bubbles.push_back({x,y});}
  int textWidth(const char *text,const int *font){return int(std::strlen(text))*(*font==4?18:8);}
  // Font 2 is proportional: 8 px a glyph, but 5 for i, l, space and narrow
  // punctuation. Every glyph's estimate is at or above M5GFX Font2's own
  // width: "String wear check" draws 110 px and estimates 127, "Tournament"
  // 69 and 80. check_ui_render pins the real pixels.
  static int font2Width(const char *text) {
    int width=0;
    for(const char *c=text;*c;++c)width+=std::strchr("il .,:;'!|",*c)?5:8;
    return width;
  }
  void drawString(const char *text,int x,int y,int font) {
    const int glyph=font==4?18:6,height=font==4?26:font==2?16:8;
    const int width=font==2?font2Width(text):int(std::strlen(text))*glyph;
    const int left=datum==top_left?x:datum==top_right?x-width:x-width/2;
    const int right=datum==top_left?x+width:datum==top_right?x:x+(width+1)/2;
    assert(left>=0 && right<=135 && y>=0 && y+height<=240);
    spans.push_back({left,right,y,font});texts.push_back(text);
    ++strings;if(y==231)++footers;
    if(y>=86 && y<=96){valueEdges.push_back(left);valueEdges.push_back(right);valueFonts.push_back(font);}
  }
};
}
#include "controls_ui.h"
#include "practice_ui.h"
int main() {
  using namespace Controls;unsigned renders=0;
  for(unsigned row=0;row<MENU_COUNT;++row){lgfx::LGFXBase g;ControlsUI::list(g,"Menu",ControlsUI::MENU,MENU_COUNT,row,MENU_GROUPS);assert(g.footers==1);++renders;}
  uint8_t values[]={10,0,100,1,0,0,0,2,2,0,1,0,0,1,1,MinRpm::DEFAULT_STEPS,0,0};
  static_assert(sizeof(values)==SETTING_COUNT,"a value for every row");
  for(unsigned row=0;row<=SETTING_COUNT;++row){lgfx::LGFXBase g;State state;state.setting=row;ControlsUI::settings(g,state,values);assert(g.footers==1);++renders;
    // Every page says how to turn it, and what A does on this row.
    const bool opens=row==unsigned(Setting::WipeAll) || row==unsigned(Setting::About) || row==unsigned(Setting::Bluetooth);
    assert(g.drew("Hold A Next page") && g.drew(row==SETTING_COUNT?"A Back  B Next":opens?"A Open  B Next":"A Edit  B Next"));
    // The chosen row's two lines stay clear of its frame (the value was a pixel from it).
    assert(g.frames.size()==1);const auto &frame=g.frames[0];
    for(const auto &span:g.spans)if(span[2]>=frame[1] && span[2]<frame[1]+frame[3])
      assert(span[2]>frame[1] && span[2]+(span[3]==2?16:8)<=frame[1]+frame[3]-3);
  }
  // Lowest and highest draft for each setting. A named array keeps the values
  // alive for the loop; a conditional initializer_list would dangle.
  const unsigned extremes[][2]={{1,10},{0,1},{10,100},{0,1},{0,1},{0,Appearance::THEMES-1},{0,Appearance::EFFECTS-1},{0,2},{0,2},{0,1},{0,1},
    {0,0},{0,0},{0,1},{0,1},{MinRpm::MIN_STEPS,MinRpm::MAX_STEPS},{0,2},{0,2}};  // Wipe all and About have no editor
  static_assert(sizeof(extremes)/sizeof(extremes[0])==SETTING_COUNT,"one range per setting");
  for(unsigned row=0;row<SETTING_COUNT;++row)if(editable(row))for(unsigned value:extremes[row]) {
    lgfx::LGFXBase g;State state;state.setting=row;state.draft=value;
    ControlsUI::editor(g,state,true,row==1 || row==4);
    assert(g.footers==1 && g.drew("A Save  B Next") && g.drew("Hold: A Prev  B Back") && g.drew("Not saved. Try again"));
    if(row==1 || row==4)assert(g.drew("Starts a new session"));
    assert(g.valueEdges.size()==2 && g.valueEdges[0]>=8 && g.valueEdges[1]<=127);++renders;
  }
  WipeConfirmation wipe;wipe.begin(1000);
  for(unsigned stage=0;stage<3;++stage) {
    wipe.tick(1001+stage,false,false);
    for(bool failed:{false,true})for(bool blocked:{false,true}) {
      lgfx::LGFXBase g;ControlsUI::wipe(g,wipe,1001+stage,failed,blocked,false);assert(g.footers==1);++renders;
    }
    if(stage<2)assert(wipe.confirm(1001+stage));
  }
  wipe.tick(1010,false,false);wipe.tick(1011,true,false);
  for(unsigned ms=1012;ms<4011;ms+=100) {
    assert(!wipe.tick(ms,true,false));lgfx::LGFXBase g;ControlsUI::wipe(g,wipe,ms,false,false,false);assert(g.footers==1);++renders;
  }
  wipe.cancel();
  for(bool complete:{false,true}){lgfx::LGFXBase g;ControlsUI::wipe(g,wipe,5000,true,true,complete);assert(g.footers==1);++renders;}
  // Every named palette value stays visible in its Settings row and editor.
  for(unsigned theme=0;theme<Appearance::THEMES;++theme) {
    State state;state.setting=unsigned(Setting::Theme);state.draft=theme;values[state.setting]=theme;
    lgfx::LGFXBase row;ControlsUI::settings(row,state,values);assert(row.footers==1);++renders;
    lgfx::LGFXBase editor;ControlsUI::editor(editor,state,false,false);
    assert(editor.footers==1 && editor.valueEdges.size()==2);
    assert(editor.valueFonts.size()==1 && editor.valueFonts[0]==2);
    assert(editor.valueEdges[0]>=8 && editor.valueEdges[1]<=127);++renders;
  }
  // Custom theme names (up to 14 characters) keep the built-ins' size when
  // they fit and drop to the small font when not, inside the card either way.
  for(const char *name:{"Dragoon Storm","WWWWWWWWWWWWWW","A"}) {
    static const char *shown;shown=name;
    ControlsUI::themeLabel=[](Appearance::Theme t){return Appearance::custom(t)?shown:Appearance::label(t);};
    State state;state.setting=unsigned(Setting::Theme);state.draft=uint8_t(Appearance::THEMES);values[state.setting]=state.draft;
    lgfx::LGFXBase row;ControlsUI::settings(row,state,values);assert(row.footers==1);++renders;
    lgfx::LGFXBase editor;ControlsUI::editor(editor,state,false,false);
    assert(editor.valueFonts.size()==1 && editor.valueFonts[0]==(std::strlen(name)*8<=119?2:1));
    assert(editor.valueEdges[0]>=8 && editor.valueEdges[1]<=127);++renders;
  }
  ControlsUI::themeLabel=nullptr;values[unsigned(Setting::Theme)]=0;
  // The Celebrate editor summarizes the milestone table: the defaults, one
  // row, and the widest thresholds the table allows, all inside the screen.
  {
    using Milestones::Row;using Appearance::Effect;
    Milestones::Config defaults,one,wide;
    const Row single[]={{12500,Effect::Slash}};assert(one.set(Milestones::Mode::Both,single,1)==Milestones::Problem::None);
    Row rows[Milestones::MAX_ROWS];for(unsigned i=0;i<Milestones::MAX_ROWS;++i)rows[i]={uint16_t(10001+1818*i),Effect::Orbit};
    assert(wide.set(Milestones::Mode::Milestones,rows,Milestones::MAX_ROWS)==Milestones::Problem::None);
    for(const Milestones::Config *table:{(const Milestones::Config *)nullptr,(const Milestones::Config *)&defaults,(const Milestones::Config *)&one,(const Milestones::Config *)&wide})for(unsigned mode=0;mode<Milestones::MODES;++mode) {
      ControlsUI::milestones=table;
      State state;state.setting=unsigned(Setting::Celebrate);state.draft=mode;values[state.setting]=mode;
      lgfx::LGFXBase row;ControlsUI::settings(row,state,values);assert(row.footers==1);++renders;
      lgfx::LGFXBase editor;ControlsUI::editor(editor,state,false,false);
      assert(editor.footers==1 && editor.valueEdges.size()==2);++renders;
      if(table==&defaults && mode)assert(editor.drew("7 from 9K to 15K"));
    }
    ControlsUI::milestones=nullptr;
  }
  // The corner battery (Battery icon, 0.20.8): its fill follows the charge,
  // a sliver even at 0%, the warning color at 20% or less as on the Battery
  // page, the ready color while charging, and nothing without a reading.
  {
    using ControlsUI::CornerBattery;using ControlsUI::cornerBattery;
    assert(cornerBattery(false,72,false).fill==0 && cornerBattery(true,-1,true).fill==0 && cornerBattery(false,72,false)==CornerBattery{});
    assert(cornerBattery(true,0,false).fill==1 && cornerBattery(true,100,false).fill==CornerBattery::FILL && cornerBattery(true,140,false).fill==CornerBattery::FILL);
    assert(cornerBattery(true,72,false).fill==10 && cornerBattery(true,72,false).tone==CornerBattery::Normal);
    assert(cornerBattery(true,20,false).tone==CornerBattery::Low && cornerBattery(true,21,false).tone==CornerBattery::Normal);
    assert(cornerBattery(true,15,true).tone==CornerBattery::Charging && cornerBattery(true,15,true)!=cornerBattery(true,15,false));
    // The charging bolt (0.20.9): ten rows from a row above the outline to a
    // row below, inside its width, each row touching the next.
    static_assert(CornerBattery::BOLT_ROWS==CornerBattery::HEIGHT+2 && CornerBattery::TOP>=2);
    for(int row=0;row<CornerBattery::BOLT_ROWS;++row) {
      const int left=CornerBattery::BOLT_LEFT+CornerBattery::BOLT[row][0],right=left+CornerBattery::BOLT[row][1];
      assert(left>=3 && right<=CornerBattery::WIDTH-3 && CornerBattery::BOLT[row][1]>=2);
      if(row)assert(left<CornerBattery::BOLT_LEFT+CornerBattery::BOLT[row-1][0]+CornerBattery::BOLT[row-1][1] &&
        right>CornerBattery::BOLT_LEFT+CornerBattery::BOLT[row-1][0]);
    }
    for(int percent=0;percent<=100;++percent)for(bool charging:{false,true}) {
      const auto b=cornerBattery(true,percent,charging);assert(b.fill>=1 && b.fill<=CornerBattery::FILL);
      lgfx::LGFXBase g;ControlsUI::cornerBattery(g,b);++renders;  // every rectangle on screen
    }
  }
  {
    WearCheck::Session wear;
    const WearCheck::Tilt tilts[]={
      {false,0.0f,0.0f,0.0f},
      {true,0.8f,0.05f,-0.02f},
      {true,18.5f,0.8f,0.6f},
      {true,87.9f,0.0f,1.0f},
      {true,88.4f,0.0f,-1.0f}
    };
    for(const auto &t:tilts){lgfx::LGFXBase g;ControlsUI::wearCheck(g,wear,t,t);assert(g.footers==1 && g.drew("Hold B Back"));++renders;}
    // On target the label is the pull's step (0.20.4): PULL OUT only while
    // the detector would measure (WAIT in its rearm second), HOLD with the
    // string out, then LET GO.
    for(bool detectorReady:{true,false}) {
      lgfx::LGFXBase g;ControlsUI::wearCheck(g,wear,tilts[1],tilts[1],detectorReady);assert(g.footers==1);++renders;
      assert(g.drew("PULL OUT")==detectorReady && g.drew("WAIT")==!detectorReady && g.drew("Pull, hold, let go"));
    }
    {lgfx::LGFXBase g;ControlsUI::wearCheck(g,wear,tilts[2],tilts[2],false);assert(g.drew("HOLD LEVEL") && !g.drew("WAIT"));++renders;}
    {
      WearCheck::Session steps;uint64_t t=1000000;uint32_t turns=0;
      steps.observeOptics(t,turns,true);
      steps.observeOptics(t+=WearCheck::STILL_US,turns+=WearCheck::RUN_TURNS,true);
      for(bool detectorReady:{true,false}) {
        lgfx::LGFXBase g;ControlsUI::wearCheck(g,steps,tilts[1],tilts[1],detectorReady);++renders;
        assert(g.drew("HOLD") && !g.drew("WAIT") && !g.drew("PULL OUT"));
      }
      steps.observeOptics(t+=WearCheck::HOLD_US,turns,true);
      {lgfx::LGFXBase g;ControlsUI::wearCheck(g,steps,tilts[1],tilts[1],true);assert(g.drew("LET GO"));++renders;}
      {lgfx::LGFXBase g;ControlsUI::wearCheck(g,steps,tilts[2],tilts[2],true);assert(g.drew("HOLD LEVEL") && !g.drew("LET GO"));++renders;}
      // Marks after LET GO that never become a result: not measured.
      steps.observeOptics(t+=WearCheck::STILL_US,turns+=WearCheck::RUN_TURNS,true);
      assert(steps.observeOptics(t+=WearCheck::MISSED_US,turns,true)==WearCheck::Outcome::Missed);
      {lgfx::LGFXBase g;ControlsUI::wearCheck(g,steps,tilts[1],tilts[1],true);assert(g.drew("Retry: not measured") && g.drew("PULL OUT"));++renders;}
      steps.observeOptics(t+=WearCheck::STILL_US,turns+=WearCheck::RUN_TURNS,true);
      steps.observeOptics(t+=WearCheck::STILL_US,turns,false);
      assert(steps.observeOptics(t+=20000,turns+=WearCheck::RUN_TURNS,false)==WearCheck::Outcome::EarlyRelease);
      {lgfx::LGFXBase g;ControlsUI::wearCheck(g,steps,tilts[1],tilts[1],false);assert(g.drew("Retry: hold longer") && g.drew("WAIT"));++renders;}
    }
    uint32_t launches=0;
    // Rejections and stage transitions through all 3 stages and summary.
    wear.observePull(++launches,false,0,tilts[1]);
    {lgfx::LGFXBase g;ControlsUI::wearCheck(g,wear,tilts[1],tilts[1]);assert(g.footers==1);++renders;}
    wear.observePull(++launches,true,3200,tilts[0]);
    {lgfx::LGFXBase g;ControlsUI::wearCheck(g,wear,tilts[0],tilts[0]);assert(g.footers==1);++renders;}
    wear.observePull(++launches,true,3200,tilts[2]);
    {lgfx::LGFXBase g;ControlsUI::wearCheck(g,wear,tilts[2],tilts[2]);assert(g.footers==1);++renders;}
    for(unsigned i=0;i<3;++i){wear.observePull(++launches,true,3250+i*10,tilts[1]);lgfx::LGFXBase g;ControlsUI::wearCheck(g,wear,tilts[3],tilts[3]);assert(g.footers==1);++renders;}
    // A takes back the last pull, once there is one.
    {lgfx::LGFXBase g;ControlsUI::wearCheck(g,wear,tilts[3],tilts[3]);assert(g.drew("A Undo  Hold B Back"));++renders;}
    wear.observePull(++launches,true,2029,tilts[1]);
    {lgfx::LGFXBase g;ControlsUI::wearCheck(g,wear,tilts[1],tilts[1]);assert(g.footers==1);++renders;}
    wear.observePull(++launches,true,2029,tilts[3]);
    wear.observePull(++launches,true,2029,tilts[4]);
    {lgfx::LGFXBase g;ControlsUI::wearCheck(g,wear,tilts[4],tilts[4]);assert(g.footers==1);++renders;}
    wear.observePull(++launches,true,2040,tilts[3]);
    wear.observePull(++launches,true,2020,tilts[3]);
    for(unsigned i=0;i<3;++i){wear.observePull(++launches,true,3700+i*15,tilts[4]);lgfx::LGFXBase g;ControlsUI::wearCheck(g,wear,tilts[4],tilts[4]);assert(g.footers==1);++renders;}
    assert(wear.complete());
    // Every line of the result stays inside its 8..127 card, with five-digit pulls too.
    WearCheck::Session fast;uint32_t n=0;
    for(unsigned i=0;i<3;++i)fast.observePull(++n,true,12345+i*1111,tilts[1]);
    for(unsigned i=0;i<3;++i)fast.observePull(++n,true,29876-i*1111,tilts[3]);
    for(unsigned i=0;i<3;++i)fast.observePull(++n,true,10001+i,tilts[4]);
    assert(fast.complete());
    for(const auto *done:{&wear,&fast}) {
      lgfx::LGFXBase g;ControlsUI::wearCheck(g,*done,tilts[4],tilts[4]);assert(g.footers==1);++renders;
      // Font 1 (GLCD) is exactly 6 px a glyph; Font 2 widths here are only an upper bound.
      for(const auto &span:g.spans)if(span[3]==1 && span[2]>=31 && span[2]<213)assert(span[0]>=10 && span[1]<=125);
    }
  }
  for(const char *label:{"Enter tournament","Exit tournament","Cancel change","Next page","Previous","Back"})for(unsigned elapsed:{0u,60u,249u,250u,999u,1000u,10000u}) {
    // A tap keeps the page's own footer; the hold shows from 250 ms.
    lgfx::LGFXBase g;ControlsUI::hold(g,label,elapsed,1000);assert(g.footers==(elapsed>=250) && g.drew(label)==(elapsed>=250));++renders;
    if(elapsed<250){assert(g.fills.empty());continue;}
    // Only the footer's own rows: the bar was at 225 and struck through
    // Main's degrees, whose ink reaches row 228.
    for(const auto &fill:g.fills)assert(fill[1]>=229);
    // And clear of its own label, whose ink is seven rows and a descender.
    assert(g.fills.back()[1]>=g.spans.back()[2]+8);
  }
  auto noOverlap=[](const lgfx::LGFXBase &g){for(unsigned i=0;i<g.spans.size();++i)for(unsigned j=i+1;j<g.spans.size();++j){auto a=g.spans[i],b=g.spans[j];int ah=a[3]==4?26:a[3]==2?16:8,bh=b[3]==4?26:b[3]==2?16:8;assert(a[1]<=b[0] || b[1]<=a[0] || a[2]+ah<=b[2] || b[2]+bh<=a[2]);}};
  assert(!strcmp(ControlsUI::MENU[Controls::TRAINING_ROW],"Training") && !strcmp(ControlsUI::MENU[Controls::WEAR_ROW],"String wear check"));
  assert(!strcmp(ControlsUI::SETTINGS[unsigned(Setting::About)],"Device"));
  ControlsUI::runtime="1.0.0-sticks3-songs-pm";
  for(auto flash:{ControlsUI::FlashInfo{8388608,1900000,0x330000},ControlsUI::FlashInfo{},ControlsUI::FlashInfo{8388608,0,0x330000},ControlsUI::FlashInfo{8388608,0x340000,0x330000},ControlsUI::FlashInfo{8388608,0x330000,0x330000}})
    for(bool valid:{false,true})for(int percent:{0,20,100})for(bool charging:{false,true})for(unsigned launches:{0u,128u}){
      lgfx::LGFXBase g;ControlsUI::device(g,valid,percent,4100,valid,charging,flash,"MM:MM:MM:SS:SS:SS",launches);noOverlap(g);
      assert(g.drew("Device") && g.drew("1.0.0") && g.drew("sticks3-songs-pm") && g.drew("MM:MM:MM:SS:SS:SS") && g.drew(launches?"128":"0"));
      assert(g.footers==1 && g.drew("A Back") && g.drew("--")==(!valid || !flash.appKnown()));++renders;
    }
  ControlsUI::runtime="";
  for(int percent:{0,9,20,61,62,99,100,140}){
    lgfx::LGFXBase g;ControlsUI::list(g,"Menu",ControlsUI::MENU,Controls::MENU_COUNT,2);
    ControlsUI::cornerBattery(g,ControlsUI::cornerBattery(true,percent,false),true);
    char value[8];snprintf(value,sizeof(value),"%d%%",std::min(percent,100));assert(g.drew(value));noOverlap(g);
  }
  assert(ControlsUI::cornerBattery(true,61,false)!=ControlsUI::cornerBattery(true,62,false));
  {lgfx::LGFXBase g;ControlsUI::cornerBattery(g,ControlsUI::CornerBattery{},true);assert(g.texts.empty());}
  {lgfx::LGFXBase r;ControlsUI::restarting(r);assert(r.drew("Saving, restarting"));++renders;}
  {lgfx::LGFXBase r;ControlsUI::batteryEmpty(r);assert(r.drew("Battery empty") && r.drew("Saving, then off"));++renders;}
  {lgfx::LGFXBase r;ControlsUI::batteryEmpty(r,true);assert(r.drew("Battery empty") && r.drew("Saving, then off"));++renders;}
  // The Bluetooth page: every row and state fits, the longest name too.
  for(const char *name:{"BEYBLADE_TOOL01"})for(unsigned row=0;row<4;++row)for(bool on:{false,true})for(bool linked:{false,true})for(int bonds:{0,1,3}) {
    lgfx::LGFXBase g;ControlsUI::bluetoothPage(g,row,on,linked,name,bonds);
    assert(g.footers==1 && g.drew("Appears as") && g.drew(name) && g.drew("Beyblade X") && g.drew("Forget phones") && g.drew(on?"On, experimental":"Off"));++renders;
    // A radio that did not start says so, and only while it should be on.
    lgfx::LGFXBase f;ControlsUI::bluetoothPage(f,row,on,false,name,bonds,true);
    assert(f.drew("Could not start")==on && f.drew("Radio off")==!on && !f.drew("No phone connected"));
  }
  // The Beyblade X page: every state fits, the button filled while held, and
  // the counts in words.
  for(bool on:{false,true})for(bool app:{false,true})for(bool button:{false,true})for(bool tournament:{false,true})
    for(unsigned waiting:{0u,1u,50u,65535u})for(unsigned synced:{0u,1u,50u}) {
      ControlsUI::PassView v;v.on=on;v.app=app && on;v.phone=v.app;v.button=button;v.tournament=tournament;v.waiting=waiting;v.synced=synced;
      lgfx::LGFXBase g;ControlsUI::beybladeX(g,v);
      assert(g.footers==1 && g.drew("Beyblade X") && g.drew("PASS") && g.drew(button?"pressed":"hold A"));
      assert(g.bubbles.size()==(button?1u:0u));
      assert(g.drew(!on?"Bluetooth is off":tournament?"Tournament: no RPM":v.app?"App connected":"Waiting for app"));
      assert(g.drew(waiting==1?"To sync: 1":waiting==50?"To sync: 50":waiting?"To sync: 65535":"To sync: 0"));
      assert(g.drew("Last sync: 50")==(synced==50) && g.drew("Last sync: 1")==(synced==1));
      for(const auto &span:g.spans)if(span[3]==1 && span[2]>=31 && span[2]<213)assert(span[0]>=10 && span[1]<=125);
      ++renders;
    }
  // A pull slower than Min RPM says so here as on Main, over the link's state.
  {
    ControlsUI::PassView v;v.on=v.app=v.phone=v.tooSlow=true;lgfx::LGFXBase g;ControlsUI::beybladeX(g,v);
    assert(g.drew("TOO SLOW") && !g.drew("App connected"));++renders;
  }
  // Before it turns on, the page says it is experimental (0.20.9) and that it restarts; every line fits.
  {
    lgfx::LGFXBase g;ControlsUI::enableBluetooth(g);
    assert(g.footers==1 && g.drew("Turn on?") && g.drew("Experimental") && g.drew("Uses more battery") && g.drew("Restarts the stick") && g.drew("A Turn on  B Back"));++renders;
    for(const auto &span:g.spans)if(span[3]==1 && span[2]>=31 && span[2]<213)assert(span[0]>=10 && span[1]<=125);
  }
  for(bool forget:{false,true}){lgfx::LGFXBase g;ControlsUI::forgetPhones(g,forget);assert(g.footers==1);++renders;}
  // The number keeps its leading zeros; with no bond, only B is offered.
  {lgfx::LGFXBase g;ControlsUI::comparison(g,7042,false);assert(g.drew("007 042") && g.footers==1 && g.drew("A confirm, B reject"));++renders;}
  {lgfx::LGFXBase g;ControlsUI::comparison(g,999999,true);assert(g.drew("999 999") && g.drew("B reject") && !g.drew("A confirm, B reject"));++renders;}
  // History: every view, at every page back, from no launches to a full ring
  // with the largest numbers. The stub's bounds catch a clipped column.
  {
    using PracticeUI::View;
    const auto colors=Themes::builtIn(Themes::FALLBACK);
    auto fill=[](PracticeHistory &h,unsigned sessions,unsigned each,float rpm){
      static uint32_t device=0;uint32_t now=1000;
      for(unsigned i=0;i<sessions;++i){h.newSession();for(unsigned j=0;j<each;++j)assert(h.accept(++device,true,rpm+float((j*7)%5)*100,now+=2000));}
    };
    for(const auto &shape:{std::array<unsigned,3>{0,0,0},{1,1,5000},{1,4,9800},{2,3,12000},{4,12,29000},{30,9,29500},{1,200,12345}}) {
      auto h=std::make_unique<PracticeHistory>();fill(*h,shape[0],shape[1],float(shape[2]));
      for(const View view:{View::Recent,View::Pulls,View::Sessions}) {
        const unsigned total=PracticeUI::count(*h,view),step=PracticeUI::window(view);
        for(unsigned offset=0;offset==0 || offset<total;offset+=step) {
          lgfx::LGFXBase g;PracticeUI::draw(g,*h,view,offset,false,colors);++renders;
          assert(g.footers==1);noOverlap(g);
          if(!total){assert(g.drew("No launches yet") && g.drew("Hold B Back") && g.texts.size()==3);continue;}
          // The footer offers B only where it does something, and says where it goes.
          const std::string next=view==View::Recent?"A Trend":view==View::Pulls?"A Sessions":"A Launches";
          assert(g.drew((next+(total<=step?"":offset+step<total?"  B Older":"  B Newest")).c_str()));
        }
      }
    }
    // The summary is the shown launches' own session, not always the newest.
    PracticeHistory two;fill(two,1,6,5000);fill(two,1,5,8000);
    {lgfx::LGFXBase g;PracticeUI::draw(g,two,View::Recent,0,false,colors);
     assert(g.drew("Session 2") && g.drew("Avg RPM, 5 launches") && g.drew("8200") && g.drew("Low 8000  Best 8400"));}
    {lgfx::LGFXBase g;PracticeUI::draw(g,two,View::Recent,5,false,colors);
     assert(g.drew("Session 1") && g.drew("Avg RPM, 6 launches") && g.drew("5167") && g.drew("Low 5000  Best 5400") && !g.drew("S1"));}
    // The low is left out once the ring has dropped some of the session.
    PracticeHistory full;fill(full,1,200,5000);
    {lgfx::LGFXBase g;PracticeUI::draw(g,full,View::Recent,0,false,colors);assert(g.drew("Avg RPM, 200 launches") && g.drew("Best 5400"));}
  }
  std::cout<<"PASS: "<<renders<<" actual menu/editor/confirmation/hold renders fit135x240; one-line footers, conservative glyph bounds\n";
}

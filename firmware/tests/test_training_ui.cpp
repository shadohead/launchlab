// Training's pages (training_ui.h) with every drill, every target a player
// can choose and the largest values a run can hold: nothing leaves the
// screen, no two lines of text share pixels, and nothing but the footer is
// under the body's last row. Device fonts are pinned by check_ui_render;
// these deliberately conservative host metrics catch text that outgrows its page.
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>
static constexpr int top_center=0,top_left=1,top_right=2;
namespace fonts {static int Font6=6,Font4=4,Font2=2;}
namespace lgfx {
struct LGFXBase {
  struct Text {int left,right,top,bottom;std::string value;};
  std::vector<Text> texts;unsigned footers=0,triangles=0,circles=0;int datum=top_center;
  bool drew(const char *text)const{for(const auto &t:texts)if(t.value==text)return true;return false;}
  bool wrote(const char *part)const{for(const auto &t:texts)if(t.value.find(part)!=std::string::npos)return true;return false;}
  int width()const{return 135;}
  void setTextDatum(int d){datum=d;}void setTextColor(uint16_t,uint16_t){}
  void fillScreen(uint16_t){}
  static void inside(int x,int y){if(x<0 || x>=135 || y<0 || y>=240)std::fprintf(stderr,"off screen: point %d,%d\n",x,y);assert(x>=0 && x<135 && y>=0 && y<240);}
  void fillRect(int x,int y,int w,int h,uint16_t){assert(x>=0 && y>=0 && w>=0 && h>=0 && x+w<=135 && y+h<=240);}
  void drawRoundRect(int x,int y,int w,int h,int,uint16_t){fillRect(x,y,w,h,0);}
  void fillRoundRect(int x,int y,int w,int h,int,uint16_t){fillRect(x,y,w,h,0);}
  void drawCircle(int x,int y,int r,uint16_t){inside(x-r,y-r);inside(x+r,y+r);++circles;rings.push_back({x,y,r});}
  struct Dot {int x,y,r;};std::vector<Dot> dots,rings;
  void fillCircle(int x,int y,int r,uint16_t){inside(x-r,y-r);inside(x+r,y+r);++circles;dots.push_back({x,y,r});}
  void drawFastHLine(int x,int y,int w,uint16_t){inside(x,y);inside(x+w-1,y);}
  void drawFastVLine(int x,int y,int h,uint16_t){inside(x,y);inside(x,y+h-1);}
  void drawLine(int x0,int y0,int x1,int y1,uint16_t){inside(x0,y0);inside(x1,y1);}
  void fillTriangle(int x0,int y0,int x1,int y1,int x2,int y2,uint16_t){inside(x0,y0);inside(x1,y1);inside(x2,y2);++triangles;}
  // At or above M5GFX's own widths: Font 1 is 6 px a glyph; Font 2 is
  // proportional, 8 at most and 5 for the narrow ones; Font 4's digits and
  // capitals are 14 to 18, its space, comma, point and dash 7 to 8.
  static int measure(const char *text,int font) {
    if(font==2){int w=0;for(const char *c=text;*c;++c)w+=std::strchr("il .,:;'!|",*c)?5:8;return w;}
    if(font==4){int w=0;for(const char *c=text;*c;++c)w+=std::strchr(" ,.-",*c)?10:18;return w;}
    return int(std::strlen(text))*(font==6?30:6);
  }
  int textWidth(const char *text,const int *font)const{return measure(text,*font);}
  void drawString(const char *text,int x,int y,int font) {
    const int w=measure(text,font),h=font==6?48:font==4?26:font==2?16:8;
    const int left=datum==top_left?x:datum==top_right?x-w:x-w/2,right=left+w;
    if(left<0 || right>135 || y<0 || y+h>240)std::fprintf(stderr,"off screen: \"%s\" font %d at %d..%d, %d..%d\n",text,font,left,right,y,y+h);
    assert(left>=0 && right<=135 && y>=0 && y+h<=240);
    // The footer clears its band (229 down) before it is drawn: nothing else may reach it.
    if(y!=231 && y+h>229)std::fprintf(stderr,"into the footer: \"%s\" ends at %d\n",text,y+h);
    assert(y==231 || y+h<=229);
    for(const auto &t:texts) {
      const bool overlap=left<t.right && t.left<right && y<t.bottom && t.top<y+h;
      if(overlap)std::fprintf(stderr,"\"%s\" overlaps \"%s\"\n",text,t.value.c_str());
      assert(!overlap);
    }
    texts.push_back({left,right,y,y+h,text});
    if(y==231)++footers;
  }
};
}
#include "training_ui.h"

using namespace Training;
static unsigned pages=0;

// A launch that meets the run's target, and one that misses it.
static Launch good(const Run &run){const Target &t=run.target();return {float(t.power.min?t.power.min:5000)+400,true,float(t.tilt.min)+1,1};}
static Launch worst(const Run &run){return {30000,true,run.target().tilt.max?89.0f:0.0f,180};}
// The setups each drill is drawn with: as it is, moved both ways, in the
// longest and the shortest set, at the highest power there is, and My drill with one target off.
static std::vector<Setup> setups(const Drill &d) {
  std::vector<Setup> out(1);
  {Setup s;s.stepTilt(d,false);s.stepPower(d,false);s.stepMatch(d,false);s.stepLaunches(false);out.push_back(s);}
  {Setup s;s.stepTilt(d,true);s.stepPower(d,true);s.stepMatch(d,true);s.stepLaunches(true);out.push_back(s);}
  if(d.target.power.scored()){Setup s;while(std::max(s.target(d).power.min,s.target(d).power.max)<14000)s.stepPower(d,false);out.push_back(s);}
  if(d.flags&OWN) {
    Setup s;while(s.target(d).power.scored())s.stepPower(d,false);out.push_back(s);
    Setup t;while(t.target(d).tilt.scored())t.stepTilt(d,false);out.push_back(t);
  }
  return out;
}
static void open(Run &run,const Drill &d,const Setup &s,float floor=0){run.setFloor(floor);run.open(d,s.target(d),s.launches,s.ranked(d));}
static void page(lgfx::LGFXBase &g,const Run &run,const Setup &s,float degrees=2,float right=0,float down=0,bool ready=true,bool valid=true) {
  TrainingUI::training(g,run,s,Progress{},valid,degrees,right,down,ready);++pages;
}

static void the_list_shows_every_drill_and_its_stars() {
  Progress none,all;
  for(unsigned i=0;i<DRILL_COUNT;++i)all.finish(drill(i).id,STARS);
  for(const Progress *p:{&none,&all})for(unsigned row=0;row<DRILL_COUNT;++row) {
    lgfx::LGFXBase g;TrainingUI::drills(g,*p,row);++pages;
    assert(g.footers==1 && g.drew("Drills") && g.drew("A Start  B Next"));
    for(unsigned d=0;d<DRILL_COUNT;++d)assert(g.drew(drill(d).name));
    // Ten triangles a star; the player's own drill has none to win.
    assert(g.triangles==(p==&all?10*STARS*(DRILL_COUNT-1):0));
  }
  Progress two;two.finish(drill(4).id,2);
  lgfx::LGFXBase g;TrainingUI::drills(g,two,0);assert(g.triangles==20);
}

static void the_launch_page_shows_the_target_and_the_tilt() {
  for(unsigned i=0;i<DRILL_COUNT;++i)for(float floor:{0.0f,10000.0f})for(const Setup &s:setups(drill(i))) {
    const Drill &d=drill(i);
    for(unsigned made=0;made<s.launches;++made) {
      Run run;open(run,d,s,floor);
      for(unsigned n=0;n<made;++n){run.launch(n%2?worst(run):good(run),0);run.advance();}
      // Level, at the rim and past it in each direction, and no tilt at all.
      for(float degrees:{0.0f,7.0f,90.0f})for(float right:{-1.0f,0.0f,1.0f})for(float down:{-1.0f,0.0f,1.0f}) {
        const bool ready=right>=0;
        lgfx::LGFXBase g;page(g,run,s,degrees,right,down,ready);
        assert(g.footers==1 && g.drew(d.name) && g.drew(ready?"LAUNCH":"WAIT") && g.drew("A Targets  B Drills"));
        // One line of teaching, no more.
        assert(g.drew(d.cue) && std::strlen(d.cue)<=21);
      }
      lgfx::LGFXBase g;page(g,run,s,0,0,0,true,false);assert(g.drew("--") && g.drew("deg"));
    }
    // A pull whose tilt was not read says so, and so does one Min RPM hid; the next counted launch clears it.
    Run run;open(run,d,s,floor);
    if(run.target().needsMotion()){run.launch({6000,false,0,0},0);lgfx::LGFXBase g;page(g,run,s);assert(g.drew("Tilt not read: again"));}
    run.underMin();
    {lgfx::LGFXBase g;page(g,run,s);assert(g.drew("Under Min RPM: again") && !g.drew(d.cue));}
    run.launch(good(run),0);run.advance();
    {lgfx::LGFXBase g;page(g,run,s);assert(!g.drew("Under Min RPM: again"));}
  }
  // What to hit, in the player's units; the reticle's rim follows the target.
  const Setup as;Run run;open(run,drill(1),as);
  {lgfx::LGFXBase g;page(g,run,as);assert(g.drew("TILT") && g.drew("0-8 deg") && g.drew("RPM") && g.drew("6,000+") && g.drew("2") && g.drew("deg"));}
  assert(TrainingUI::rimDegrees(drill(1).target)==12.0f && TrainingUI::rimDegrees(Target{})==15.0f);
  // The player's own values, not the drill's.
  {Setup s;s.stepTilt(drill(1),false);s.stepPower(drill(1),false);open(run,drill(1),s);
   lgfx::LGFXBase g;page(g,run,s);assert(g.drew("0-10 deg") && g.drew("6,500+"));}
  // Same again says what to repeat once there is a first.
  {Run same;open(same,drill(3),as);lgfx::LGFXBase g;page(g,same,as);assert(g.drew("within 7%"));
   same.launch({6200,false,0,0},0);same.advance();lgfx::LGFXBase then;page(then,same,as);assert(then.drew("6,200 rpm"));}
  // The dot is drawn on the rings' scale: at a band's edge its centre is on that ring, for a level target and a tilted one.
  for(unsigned i=0;i<DRILL_COUNT;++i)for(const Setup &s:setups(drill(i))) {
    Run aim;open(aim,drill(i),s);const Target t=aim.target();
    if(!t.tilt.scored())continue;
    for(unsigned edge:{unsigned(t.tilt.min),unsigned(t.tilt.max)}) {
      if(!edge)continue;
      lgfx::LGFXBase g;page(g,aim,s,float(edge),1,0);
      const auto dot=g.dots.back();bool onRing=false;
      for(const auto &ring:g.rings)if(ring.y==dot.y && ring.x+ring.r==dot.x)onRing=true;
      assert(onRing);
    }
  }
  // Min RPM over a soft drill's whole band: the page says what to change.
  for(unsigned i=0;i<DRILL_COUNT;++i)if(drill(i).target.power.max) {
    assert(drill(i).target.power==(Band{4000,6000}));
    Run soft;open(soft,drill(i),as,6500);assert(soft.floored());
    {lgfx::LGFXBase g;page(g,soft,as);assert(g.drew("Lower Min RPM"));}
    // A launch then is too hard for the drill as it is, and its result says so.
    soft.launch({6500,true,2,0},0);
    {lgfx::LGFXBase g;page(g,soft,as);assert(g.drew("MISS") && g.drew("4,000-6,000") && g.drew("Pull softer"));}
    // Min RPM inside the band: the band starts at it.
    Run cut;open(cut,drill(i),as,5000);assert(!cut.floored() && cut.lowRpm()==5000);
    {lgfx::LGFXBase g;page(g,cut,as);assert(g.drew("5,000-6,000"));}
    // At the band's very top nothing can be expected to hit it.
    Run top;open(top,drill(i),as,6000);{lgfx::LGFXBase g;page(g,top,as);assert(g.drew("Lower Min RPM"));}
    // A result says what the drill asked for, also when Min RPM moves under it.
    Run hit;open(hit,drill(i),as,3000);hit.launch({5000,true,2,0},0);
    for(float floor:{3000.0f,5500.0f,8000.0f}){hit.setFloor(floor);lgfx::LGFXBase g;page(g,hit,as);assert(g.drew("HIT") && g.drew("5,000") && g.drew("4,000-6,000"));}
  }
}

static void results_and_summaries() {
  for(unsigned i=0;i<DRILL_COUNT;++i)for(const Setup &s:setups(drill(i))) {
    const Drill &d=drill(i);
    for(unsigned kind=0;kind<4;++kind) {
      Run run;open(run,d,s);
      const Launch first=good(run);
      for(unsigned n=0;n<s.launches;++n) {
        const Launch l=kind==0?first:kind==1?worst(run):kind==2?Launch{1000,true,0,0}:n%2?worst(run):first;
        assert(run.launch(l,0)==Run::Verdict::Counted);
        lgfx::LGFXBase g;page(g,run,s,2,0,0,n&1);
        assert(g.footers==1 && g.drew(run.last().hit()?"HIT":"MISS") && g.drew("A Next  B Drills") && g.drew(n&1?"LAUNCH":"WAIT"));
        if(!run.last().hit())assert(g.drew(advice(run.last())) && *advice(run.last()));
        run.advance();
      }
      assert(run.phase()==Run::Phase::Summary);
      for(unsigned best:{0u,1u,2u,3u})for(bool ready:{false,true}) {
        lgfx::LGFXBase g;TrainingUI::summary(g,run,std::max(best,run.stars()),ready);++pages;
        assert(g.footers==1 && g.drew("A Next drill  B List") && g.drew("AVG RPM") && g.drew(ready?"LAUNCH":"WAIT"));
        assert(g.drew("FASTEST")==bool(d.flags&FASTEST));
        // Stars for the drill as it is, in a full set; otherwise the hits, and why there are none.
        assert(run.ranked()?g.wrote(" hits") && !g.wrote("No stars"):g.drew("hits") && !g.triangles && g.wrote("No stars")==!(d.flags&OWN));
      }
    }
  }
  // Why: the set was short, or the targets the player's.
  const auto summary=[](const Setup &s){Run run;open(run,drill(1),s);while(!run.finished())run.launch(good(run),0);lgfx::LGFXBase g;TrainingUI::summary(g,run,3,true);return g;};
  {Setup s;s.stepLaunches(true);const auto g=summary(s);assert(g.drew("3 of 3") && g.drew("No stars: set of 3"));}
  {Setup s;s.stepTilt(drill(1),false);const auto g=summary(s);assert(g.drew("5 of 5") && g.drew("No stars: own targets"));}
  {const auto g=summary(Setup{});assert(g.drew("5 of 5 hits") && g.drew("Mastered"));}
  // A result reads as its marks do.
  const Setup as;Run run;open(run,drill(1),as);run.launch({6524,true,13.4f,2},0);
  lgfx::LGFXBase g;page(g,run,as);
  assert(g.drew("MISS") && g.drew("6,524") && g.drew("rpm") && g.drew("Tilt") && g.drew("13 deg") && g.drew("Goal") && g.drew("6,000+") && g.drew("Tilt less"));
  // What a result shows is what it was marked on: 8.4 degrees reads "8 deg" and meets "0-8 deg", 5,999.6 rpm reads "6,000" and meets "6,000+".
  {Run edge;open(edge,drill(1),as);assert(drill(1).target.tilt.max==8 && drill(1).target.power.min==6000);
   edge.launch({5999.6f,true,8.4f,0},0);lgfx::LGFXBase hit;page(hit,edge,as);
   assert(hit.drew("HIT") && hit.drew("8 deg") && hit.drew("6,000"));
   edge.launch({5999.4f,true,8.6f,0},0);lgfx::LGFXBase miss;page(miss,edge,as);
   assert(miss.drew("MISS") && miss.drew("9 deg") && miss.drew("5,999"));}
  // Nothing is drawn without a run.
  {lgfx::LGFXBase none;TrainingUI::training(none,Run{},as,Progress{},true,2,0,0,true);assert(none.texts.empty());}
}

// Every drill's targets at every choice, with the cursor on every row.
static void the_targets_page_holds_every_choice() {
  using Row=Controls::State::TargetRow;
  for(unsigned i=0;i<DRILL_COUNT;++i) {
    Controls::State s;s.openDrill(i);s.tapA();assert(s.page==Controls::Page::Targets);
    for(unsigned presses=0;presses<240;++presses) {
      lgfx::LGFXBase g;TrainingUI::targets(g,s);++pages;
      Row rows[Controls::State::TARGET_ROWS];const unsigned count=s.targetRows(rows);
      assert(g.footers==1 && g.drew(drill(i).name) && g.drew("Launches") && g.drew("Done"));
      assert(g.drew("Reset")==s.training.changed(drill(i)) && g.drew("Tilt")==drill(i).target.tilt.scored() && g.drew("Match")==(drill(i).target.match>0));
      const Row at=rows[s.targetRow];
      assert(g.drew(at==Row::Done?"A Done  B Next":at==Row::Reset?"A Reset  B Next":"A +  Hold A -  B Next"));
      // Every 27 presses on a value, the next row; Reset and Done are walked past.
      if(presses%27==26 || at==Row::Reset || at==Row::Done)s.tapB();else s.tapA();
      assert(s.page==Controls::Page::Targets && s.targetRow<count+1);
    }
  }
  Controls::State s;s.openDrill(2);s.tapA();
  lgfx::LGFXBase g;TrainingUI::targets(g,s);assert(g.drew("0-10 deg") && g.drew("RPM") && g.drew("4,000-6,000") && g.drew("5"));
}

// The RPM on the Targets page is the one a launch made back on the page is
// marked on, moved a step at a time, and no launch moves it.
static void the_targets_page_shows_the_rpm_the_set_is_marked_on() {
  using Page=Controls::Page;
  const auto shows=[](const Controls::State &s,const char *rpm){lgfx::LGFXBase g;TrainingUI::targets(g,s);return g.drew(rpm);};
  const auto hits=[](Controls::State s,float rpm){s.trainingLaunch({rpm,true,2,0},0);return s.run.last().hit();};
  Controls::State s;s.openDrill(1);
  s.trainingLaunch({14000,true,2,0},0);s.tapA();s.tapA();assert(s.page==Page::Targets && shows(s,"6,000+"));
  auto back=s;back.holdB();assert(back.page==Page::Training && back.run.count()==1 && hits(back,6000) && !hits(back,5999));
  // One press up is 500 rpm and a new set; one hold down is the open one again.
  s.tapB();s.tapA();assert(shows(s,"6,500+") && !shows(s,"6,000+"));
  back=s;back.holdB();assert(!back.run.count() && hits(back,6500) && !hits(back,6499));
  s.holdA();assert(shows(s,"6,000+"));s.holdB();assert(s.run.count()==1);
}

static void text_helpers() {
  char out[24];
  assert(!strcmp(TrainingUI::rpmText(out,sizeof(out),999.4f),"999") && !strcmp(TrainingUI::rpmText(out,sizeof(out),8423.6f),"8,424"));
  assert(!strcmp(TrainingUI::rpmText(out,sizeof(out),30000),"30,000") && !strcmp(TrainingUI::rpmText(out,sizeof(out),-5),"0"));
  assert(!strcmp(TrainingUI::powerText(out,sizeof(out),14000,0),"14,000+") && !strcmp(TrainingUI::powerText(out,sizeof(out),12000,14000),"12,000-14,000"));
}

int main() {
  the_list_shows_every_drill_and_its_stars();
  the_launch_page_shows_the_target_and_the_tilt();
  results_and_summaries();
  the_targets_page_holds_every_choice();
  the_targets_page_shows_the_rpm_the_set_is_marked_on();
  text_helpers();
  std::cout<<"PASS: "<<pages<<" Training pages across "<<DRILL_COUNT<<" drills and the targets a player can choose stay on screen, clear of the footer and of each other, at the largest values\n";
}

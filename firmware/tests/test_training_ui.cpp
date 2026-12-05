// Training's pages (training_ui.h) with every drill's own text and the
// largest values a run can hold: nothing leaves the screen, no two lines of
// text share pixels, and nothing but the footer is under the body's last
// row. Device fonts are pinned by check_ui_render; these deliberately
// conservative host metrics catch a drill whose text outgrows its page.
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
  // capitals are 14 to 18.
  static int measure(const char *text,int font) {
    if(font==2){int w=0;for(const char *c=text;*c;++c)w+=std::strchr("il .,:;'!|",*c)?5:8;return w;}
    return int(std::strlen(text))*(font==6?30:font==4?18:6);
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

// A launch that meets the drill's target, and ones that miss it each way.
static Launch good(const Drill &d,float base){return {base*float(d.target.power.min?d.target.power.min+5:60)/100,true,float(d.target.tilt.min)+1,1};}
static Launch worst(const Drill &d){return {30000,true,d.target.tilt.max?89.0f:0.0f,180};}

static void lists() {
  Progress none,all;all.setBase(65000);
  for(unsigned i=0;i<DRILL_COUNT;++i){all.finish(drill(i).id,STARS);}
  for(const Progress *p:{&none,&all}) {
    for(unsigned row=0;row<=PLAYLISTS;++row) {
      lgfx::LGFXBase g;TrainingUI::home(g,*p,row);++pages;
      assert(g.footers==1 && g.drew("Training") && g.drew("Back") && g.drew(row==PLAYLISTS?"A Back  B Next":"A Open  B Next"));
      for(unsigned l=0;l<PLAYLISTS;++l)assert(g.drew(playlist(l).name));
    }
    for(unsigned l=0;l<PLAYLISTS;++l)for(unsigned row=0;row<=playlist(l).count;++row) {
      lgfx::LGFXBase g;TrainingUI::drills(g,*p,l,row);++pages;
      assert(g.footers==1 && g.drew(playlist(l).name) && g.drew("Back"));
      for(unsigned d=0;d<playlist(l).count;++d)assert(g.drew(drill(playlist(l).drills[d]).name));
    }
  }
  // The playlist's stars are those of its own drills.
  Progress one;one.finish(drill(playlist(0).drills[0]).id,2);
  lgfx::LGFXBase g;TrainingUI::home(g,one,0);
  char line[32];snprintf(line,sizeof(line),"%u drills  2/%u",unsigned(playlist(0).count),unsigned(playlist(0).count)*STARS);assert(g.drew(line));
}

// Every drill, every page of its explanation, with no base, a usual one and
// the largest; with Min RPM in the way; with and without a best.
static void every_drill_explains_itself_on_its_pages() {
  for(unsigned i=0;i<DRILL_COUNT;++i)for(float base:{0.0f,8400.0f,65000.0f})for(float floor:{0.0f,4000.0f,10000.0f})for(unsigned best:{0u,3u}) {
    const Drill &d=drill(i);Run run;run.open(d,base,floor);
    for(unsigned page=0;page<Run::BRIEF_PAGES;++page,run.nextPage()) {
      lgfx::LGFXBase g;TrainingUI::brief(g,run,best);++pages;
      assert(g.footers==1 && g.drew(d.name) && g.drew("A Start  B More"));
      if(page==2) {
        assert(g.triangles==(best?30u:0u));
        if(d.target.power.scored())assert(g.wrote(base>0?run.floored()?"Lower Min RPM":" rpm":"Marked after"));
      }
    }
  }
  // The pages say what they are.
  Run run;run.open(drill(0),8400);
  {lgfx::LGFXBase g;TrainingUI::brief(g,run,0);assert(g.drew("WHAT  1/3"));}
  run.nextPage();{lgfx::LGFXBase g;TrainingUI::brief(g,run,0);assert(g.drew("HOW  2/3") && g.drew("1") && g.drew("3"));}
  run.nextPage();{lgfx::LGFXBase g;TrainingUI::brief(g,run,0);assert(g.drew("GOAL  3/3") && g.drew("YOU JUDGE"));}
}

static void the_launch_page_shows_the_target_and_the_tilt() {
  for(unsigned i=0;i<DRILL_COUNT;++i)for(float base:{0.0f,8400.0f,65000.0f})for(float floor:{0.0f,10000.0f}) {
    const Drill &d=drill(i);
    for(unsigned made=0;made<d.reps;++made) {
      Run run;run.open(d,base,floor);run.begin();
      for(unsigned n=0;n<made;++n){run.launch(n%2?worst(d):good(d,base>0?base:8000),0);run.advance();}
      // Level, at the rim and past it in each direction, moving, and no tilt at all.
      for(float degrees:{0.0f,7.0f,30.0f,90.0f})for(float right:{-1.0f,0.0f,1.0f})for(float down:{-1.0f,0.0f,1.0f})for(bool ready:{false,true}) {
        lgfx::LGFXBase g;TrainingUI::ready(g,run,true,degrees,right,down,ready);++pages;
        assert(g.footers==1 && g.drew(d.name) && g.drew(ready?"LAUNCH":"WAIT") && g.drew("A How  Hold B Back"));
      }
      lgfx::LGFXBase g;TrainingUI::ready(g,run,false,0,0,0,true);++pages;assert(g.drew("-- deg"));
    }
    // A pull whose tilt was not read says so.
    if(d.target.needsMotion()) {
      Run run;run.open(d,base,floor);run.begin();run.launch({6000,false,0,0},0);
      lgfx::LGFXBase g;TrainingUI::ready(g,run,true,3,0,0,true);++pages;assert(g.drew("Tilt not read: again"));
    }
    // So does a pull Min RPM hid, and the next counted launch clears it.
    {Run run;run.open(d,base,floor);run.begin();run.underMin();
     lgfx::LGFXBase g;TrainingUI::ready(g,run,true,3,0,0,true);++pages;assert(g.drew("Under Min RPM: again"));
     run.launch(good(d,base>0?base:8000),0);run.advance();
     lgfx::LGFXBase after;TrainingUI::ready(after,run,true,3,0,0,true);assert(!after.drew("Under Min RPM: again"));
     // The explanation over a set already begun offers the way back to it.
     run.review();lgfx::LGFXBase how;TrainingUI::brief(how,run,0);++pages;assert(how.drew("A Resume  B More") && how.drew("HOW  2/3"));}
  }
  // What to hit, in the player's units; the reticle's rim follows the target.
  Run run;run.open(drill(1),8400);run.begin();
  {lgfx::LGFXBase g;TrainingUI::ready(g,run,true,2,0,0,true);assert(g.drew("TILT UNDER 8") && g.drew("5,900+ RPM") && g.drew("2 deg"));}
  assert(TrainingUI::rimDegrees(drill(1).target)==12.0f && TrainingUI::rimDegrees(Target{})==15.0f);
  // The dot is drawn on the rings' scale: at a band's edge its centre is on that ring, for a level target and a tilted one.
  for(unsigned i=0;i<DRILL_COUNT;++i)if(drill(i).target.tilt.scored()) {
    const Target &t=drill(i).target;Run aim;aim.open(drill(i),8400);aim.begin();
    for(unsigned edge:{unsigned(t.tilt.min),unsigned(t.tilt.max)}) {
      if(!edge)continue;
      lgfx::LGFXBase g;TrainingUI::ready(g,aim,true,float(edge),1,0,true);
      // The pips come first; the live dot is the last filled circle, the reticle's rim the first ring after the pips'.
      const auto dot=g.dots.back();bool onRing=false;
      for(const auto &ring:g.rings)if(ring.y==dot.y && ring.x+ring.r==dot.x)onRing=true;
      assert(onRing);
    }
  }
  // Min RPM over a soft drill's whole band: the page says what to change.
  for(unsigned i=0;i<DRILL_COUNT;++i)if(drill(i).target.power.max) {
    Run soft;soft.open(drill(i),6000,5000);assert(soft.floored());soft.begin();
    lgfx::LGFXBase g;TrainingUI::ready(g,soft,true,2,0,0,true);assert(g.drew("LOWER MIN RPM"));
    // Min RPM inside the band: the band starts at it.
    Run cut;cut.open(drill(i),8400,5000);assert(!cut.floored() && cut.lowRpm()==5000);
  }
}

static void results_and_summaries() {
  for(unsigned i=0;i<DRILL_COUNT;++i)for(float base:{0.0f,8400.0f,65000.0f}) {
    const Drill &d=drill(i);
    for(unsigned kind=0;kind<4;++kind) {
      Run run;run.open(d,base);run.begin();
      const Launch first=good(d,base>0?base:8000);
      for(unsigned n=0;n<d.reps;++n) {
        const Launch l=kind==0?first:kind==1?worst(d):kind==2?Launch{1000,true,0,0}:n%2?worst(d):first;
        assert(run.launch(l,0)==Run::Verdict::Counted);
        lgfx::LGFXBase g;TrainingUI::result(g,run);++pages;
        assert(g.footers==1 && g.drew(run.last().hit()?"HIT":"MISS") && g.drew("A Next  Hold B Back"));
        if(!run.last().hit())assert(g.drew(advice(run.last())) && *advice(run.last()));
        run.advance();
      }
      assert(run.phase()==Run::Phase::Summary);
      for(unsigned best:{0u,1u,2u,3u})for(bool next:{false,true}) {
        lgfx::LGFXBase g;TrainingUI::summary(g,run,std::max(best,run.stars()),next);++pages;
        assert(g.footers==1 && g.drew(next?"A Next drill  B Again":"A Done  B Again") && g.drew("AVG RPM"));
        assert(g.drew("POWER BASE")==bool(d.flags&SETS_BASE));
      }
    }
  }
  // A result reads as its marks do.
  Run run;run.open(drill(1),8000);run.begin();run.launch({6524,true,13.4f,2},0);
  lgfx::LGFXBase g;TrainingUI::result(g,run);
  assert(g.drew("MISS") && g.drew("6,524 RPM") && g.drew("Tilt") && g.drew("13 deg") && g.drew("Power") && g.drew("82%") && g.drew("Tilt less"));
  // What a result shows is what it was marked on: 8.4 degrees reads "8 deg" and meets "under 8", 69.6% reads "70%" and meets "70%+".
  {Run edge;edge.open(drill(1),8400);edge.begin();assert(drill(1).target.tilt.max==8 && drill(1).target.power.min==70);
   edge.launch({5850,true,8.4f,0},0);lgfx::LGFXBase page;TrainingUI::result(page,edge);
   assert(page.drew("HIT") && page.drew("8 deg") && page.drew("70%"));
   edge.launch({5830,true,8.6f,0},0);lgfx::LGFXBase miss;TrainingUI::result(miss,edge);
   assert(miss.drew("MISS") && miss.drew("9 deg") && miss.drew("69%"));}
  // The drill page draws whichever part of the run is up.
  Progress progress;
  {lgfx::LGFXBase page;TrainingUI::drill(page,run,progress,true,true,2,0,0,true);assert(page.drew("MISS"));}
  run.advance();{lgfx::LGFXBase page;TrainingUI::drill(page,run,progress,true,true,2,0,0,true);assert(page.drew("LAUNCH"));}
}

static void text_helpers() {
  char out[24];
  assert(!strcmp(TrainingUI::rpmText(out,sizeof(out),999.4f),"999") && !strcmp(TrainingUI::rpmText(out,sizeof(out),8423.6f),"8,424"));
  assert(!strcmp(TrainingUI::rpmText(out,sizeof(out),30000),"30,000") && !strcmp(TrainingUI::rpmText(out,sizeof(out),-5),"0"));
  assert(!strcmp(TrainingUI::bandText(out,sizeof(out),Band{6,18}),"6-18") && !strcmp(TrainingUI::bandText(out,sizeof(out),Band{70,0}),"70+"));
  // A paragraph breaks at spaces, never inside a word, and keeps every word.
  lgfx::LGFXBase g;
  const int end=TrainingUI::paragraph(g,"The launcher dead level, aimed at the centre.",6,42,123);
  std::string joined;for(const auto &t:g.texts){assert(t.right-t.left<=123);joined+=(joined.empty()?"":" ")+t.value;}
  assert(joined=="The launcher dead level, aimed at the centre." && g.texts.size()>=3 && end==42+int(g.texts.size())*16);
  // A word wider than the line still goes on a line of its own.
  lgfx::LGFXBase narrow;TrainingUI::paragraph(narrow,"a MMMMMMMMMMMMMMMM b",6,42,123);
  assert(narrow.texts.size()==3 && narrow.texts[1].value=="MMMMMMMMMMMMMMMM");
}

int main() {
  lists();
  every_drill_explains_itself_on_its_pages();
  the_launch_page_shows_the_target_and_the_tilt();
  results_and_summaries();
  text_helpers();
  std::cout<<"PASS: "<<pages<<" Training pages across "<<DRILL_COUNT<<" drills stay on screen, clear of the footer and of each other, at the largest values\n";
}

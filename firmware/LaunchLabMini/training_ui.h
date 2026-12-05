#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include "controls_ui.h"
#include "training_drills.h"

// Training's pages (docs/FIRMWARE_TRAINING.md): the playlists, a playlist's
// drills, and a drill being played: its three pages of explanation, the
// launch page with the live tilt against the drill's target, each launch's
// result and the set's summary. Pure drawing from the run and the record, so
// the host renderer draws exactly what the device does.
namespace TrainingUI {
static constexpr int WIDTH=135,LINE=16;
// The widest text a page's body may hold, and where it may end: above the footer.
static constexpr int BODY_LEFT=6,BODY_WIDTH=WIDTH-2*BODY_LEFT,BODY_BOTTOM=226;
inline int textWidth(lgfx::LGFXBase &g,const char *text,int font){return font==2?g.textWidth(text,&fonts::Font2):int(std::strlen(text))*6;}
// `text` in lines no wider than `width`, broken at spaces, from (x,y) down,
// left aligned. Returns the y under the last line. Nothing is cut: the host
// test holds every drill's text to its page (test_training_ui.cpp).
inline int paragraph(lgfx::LGFXBase &g,const char *text,int x,int y,int width,int font=2) {
  char line[48];unsigned length=0;
  const int pitch=font==2?LINE:10;
  g.setTextDatum(top_left);
  auto flush=[&]{if(!length)return;line[length]=0;g.drawString(line,x,y,font);y+=pitch;length=0;};
  for(const char *word=text;*word;) {
    while(*word==' ')++word;
    const char *end=word;while(*end && *end!=' ')++end;
    const unsigned letters=unsigned(end-word);
    if(!letters)break;
    char tried[48];
    const unsigned joined=length?length+1+letters:letters;
    if(joined<sizeof(tried)) {
      if(length){std::memcpy(tried,line,length);tried[length]=' ';}
      std::memcpy(tried+(length?length+1:0),word,letters);tried[joined]=0;
    }
    if(length && (joined>=sizeof(tried) || textWidth(g,tried,font)>width))flush();
    const unsigned start=length?length+1:0,take=std::min<unsigned>(letters,unsigned(sizeof(line))-1-start);
    if(length)line[length]=' ';
    std::memcpy(line+start,word,take);length=start+take;
    word=end;
  }
  flush();
  g.setTextDatum(top_center);
  return y;
}
// A five-pointed star of radius r about (cx,cy): filled, or its outline.
inline void star(lgfx::LGFXBase &g,int cx,int cy,int r,bool filled,uint16_t color) {
  int x[10],y[10];
  for(unsigned i=0;i<10;++i) {
    const float angle=-1.5707963f+float(i)*0.62831853f,radius=i%2?float(r)*0.42f:float(r);
    x[i]=cx+int(std::lround(std::cos(angle)*radius));y[i]=cy+int(std::lround(std::sin(angle)*radius));
  }
  for(unsigned i=0;i<10;++i) {
    const unsigned next=(i+1)%10;
    if(filled)g.fillTriangle(cx,cy,x[i],y[i],x[next],y[next],color);
    else g.drawLine(x[i],y[i],x[next],y[next],color);
  }
}
// Three stars, `won` of them filled, centered on cx.
inline void stars(lgfx::LGFXBase &g,int cx,int cy,int r,unsigned won,uint16_t ink,uint16_t ring) {
  const int pitch=2*r+std::max(2,r/2);
  for(unsigned i=0;i<Training::STARS;++i)star(g,cx+(int(i)-1)*pitch,cy,r,i<won,i<won?ink:ring);
}
// The set so far: a dot for each launch made (a hit in the ready color, a
// miss in the warning color), a ring for each still to make, the next one's
// in the accent.
inline void pips(lgfx::LGFXBase &g,const Palette::Colors &c,const Training::Run &run,int y) {
  const unsigned of=run.reps();
  if(!of)return;
  const int d=10,gap=of>6?4:6,span=int(of)*d+int(of-1)*gap,r=d/2;
  for(unsigned i=0;i<of;++i) {
    const int x=WIDTH/2-span/2+int(i)*(d+gap)+r;
    if(i<run.count())g.fillCircle(x,y+r,r,run.rep(i).hit()?c.ready:c.warning);
    else g.drawCircle(x,y+r,r,i==run.count()?c.accent:c.muted);
  }
}
// "1,234": an RPM with its thousands apart.
inline const char *rpmText(char *out,unsigned length,float rpm) {
  const unsigned long value=static_cast<unsigned long>(std::lround(std::max(0.0f,rpm)));
  if(value>=1000)snprintf(out,length,"%lu,%03lu",value/1000,value%1000);
  else snprintf(out,length,"%lu",value);
  return out;
}
// A band as the player reads it: "0-6", "15-30", "80+".
inline const char *bandText(char *out,unsigned length,const Training::Band &b) {
  if(b.max)snprintf(out,length,"%u-%u",unsigned(b.min),unsigned(b.max));
  else snprintf(out,length,"%u+",unsigned(b.min));
  return out;
}
// The run's power target in RPM, to the nearest hundred and never under
// Min RPM: "6,700+" or "4,000-5,000".
inline const char *powerRpm(char *out,unsigned length,const Training::Run &run) {
  char low[12],high[12];
  rpmText(low,sizeof(low),float(run.lowRpm()));
  if(run.drill().target.power.max)snprintf(out,length,"%s-%s",low,rpmText(high,sizeof(high),float(run.highRpm())));
  else snprintf(out,length,"%s+",low);
  return out;
}

// Training: the playlists, each with the stars won of those it holds, then Back.
inline void home(lgfx::LGFXBase &g,const Training::Progress &progress,unsigned selected) {
  const Palette::Colors &c=ControlsUI::colors;
  ControlsUI::heading(g,"Training");
  const unsigned rows=Training::PLAYLISTS+1;
  for(unsigned i=0;i<rows;++i) {
    const int y=34+int(i)*38;
    const bool back=i==Training::PLAYLISTS;
    if(i==selected)g.drawRoundRect(4,y-4,g.width()-8,back?25:37,4,c.accent);
    g.setTextColor(i==selected?c.accent:c.text,c.background);
    if(back){g.drawString("Back",g.width()/2,y,2);continue;}
    const Training::Playlist &list=Training::playlist(i);
    g.drawString(list.name,g.width()/2,y,2);
    unsigned won=0;for(unsigned d=0;d<list.count;++d)won+=progress.stars(Training::drill(list.drills[d]).id);
    char line[24];snprintf(line,sizeof(line),"%u drills  %u/%u",unsigned(list.count),won,unsigned(list.count)*Training::STARS);
    g.setTextColor(c.muted,c.background);
    const int width=textWidth(g,line,1)+12,left=g.width()/2-width/2;
    g.setTextDatum(top_left);g.drawString(line,left,y+19,1);g.setTextDatum(top_center);
    star(g,left+width-5,y+22,5,won>0,won?c.number:c.muted);
  }
  ControlsUI::footer(g,selected+1==rows?"A Back  B Next":"A Open  B Next");
}
// A playlist: its drills in order, each with its best stars, then Back.
inline void drills(lgfx::LGFXBase &g,const Training::Progress &progress,unsigned playlist,unsigned selected) {
  const Palette::Colors &c=ControlsUI::colors;
  const Training::Playlist &list=Training::playlist(playlist);
  ControlsUI::heading(g,list.name);
  const unsigned rows=unsigned(list.count)+1;
  const int pitch=rows>6?26:28;
  for(unsigned i=0;i<rows;++i) {
    const int y=34+int(i)*pitch;
    if(i==selected)g.drawRoundRect(4,y-4,g.width()-8,24,4,c.accent);
    g.setTextColor(i==selected?c.accent:c.text,c.background);
    if(i==list.count){g.drawString("Back",g.width()/2,y,2);continue;}
    const Training::Drill &d=Training::drill(list.drills[i]);
    g.setTextDatum(top_left);
    g.drawString(d.name,9,textWidth(g,d.name,2)<=86?y:y+4,textWidth(g,d.name,2)<=86?2:1);
    g.setTextDatum(top_center);
    stars(g,g.width()-9-15,y+8,5,progress.stars(d.id),c.number,c.muted);
  }
  ControlsUI::footer(g,selected+1==rows?"A Back  B Next":"A Open  B Next");
}

// The lines that say what a launch must do, one a criterion, from y down.
// Returns the y under the last.
inline int goals(lgfx::LGFXBase &g,const Palette::Colors &c,const Training::Run &run,int y) {
  const Training::Target &t=run.drill().target;
  char line[40],band[24];
  g.setTextColor(c.text,c.background);
  if(t.tilt.scored()) {
    if(!t.tilt.min && t.tilt.max)snprintf(line,sizeof(line),"Tilt under %u deg",unsigned(t.tilt.max));
    else snprintf(line,sizeof(line),"Tilt %s deg",bandText(band,sizeof(band),t.tilt));
    y=paragraph(g,line,BODY_LEFT,y,BODY_WIDTH);
  }
  if(t.power.scored()) {
    if(!t.power.min)snprintf(line,sizeof(line),"Power under %u%%",unsigned(t.power.max));
    else if(!t.power.max)snprintf(line,sizeof(line),"Power %u%%+",unsigned(t.power.min));
    else snprintf(line,sizeof(line),"Power %u-%u%%",unsigned(t.power.min),unsigned(t.power.max));
    y=paragraph(g,line,BODY_LEFT,y,BODY_WIDTH);
    // In RPM, of the player's base; without one the power is not marked yet.
    g.setTextColor(run.floored()?c.warning:c.muted,c.background);
    if(run.floored())snprintf(line,sizeof(line),"Lower Min RPM first");
    else if(run.base()>0)snprintf(line,sizeof(line),"%s rpm",powerRpm(band,sizeof(band),run));
    else snprintf(line,sizeof(line),"Marked after Full power");
    y=paragraph(g,line,BODY_LEFT,y,BODY_WIDTH,1)+2;
    g.setTextColor(c.text,c.background);
  }
  if(t.turn){snprintf(line,sizeof(line),"Turn under %u deg",unsigned(t.turn));y=paragraph(g,line,BODY_LEFT,y,BODY_WIDTH);}
  if(t.match){snprintf(line,sizeof(line),"Within %u%% of first",unsigned(t.match));y=paragraph(g,line,BODY_LEFT,y,BODY_WIDTH);}
  return y;
}
// The explanation: What it is, How to do it, and the Goal the stick marks.
inline void brief(lgfx::LGFXBase &g,const Training::Run &run,unsigned bestStars) {
  const Palette::Colors &c=ControlsUI::colors;
  const Training::Drill &d=run.drill();
  static constexpr const char *PAGES[Training::Run::BRIEF_PAGES]={"WHAT","HOW","GOAL"};
  ControlsUI::heading(g,d.name);
  char label[16];snprintf(label,sizeof(label),"%s  %u/%u",PAGES[run.page()],run.page()+1,Training::Run::BRIEF_PAGES);
  g.setTextColor(c.accent,c.background);g.drawString(label,g.width()/2,28,1);
  int y=42;
  g.setTextColor(c.text,c.background);
  if(run.page()==0) {
    y=paragraph(g,d.what,BODY_LEFT,y,BODY_WIDTH);
  } else if(run.page()==1) {
    for(unsigned i=0;i<Training::STEPS;++i) {
      if(!d.steps[i] || !*d.steps[i])continue;
      char number[4];snprintf(number,sizeof(number),"%u",i+1);
      g.setTextDatum(top_left);g.setTextColor(c.accent,c.background);g.drawString(number,BODY_LEFT,y,2);
      g.setTextColor(c.text,c.background);
      y=paragraph(g,d.steps[i],BODY_LEFT+12,y,BODY_WIDTH-12)+4;
    }
  } else {
    char line[32];snprintf(line,sizeof(line),"%u launches",unsigned(run.reps()));
    y=paragraph(g,line,BODY_LEFT,y,BODY_WIDTH);
    y=goals(g,c,run,y);
    if(d.watch && *d.watch) {
      g.setTextColor(c.muted,c.background);
      y=paragraph(g,"YOU JUDGE",BODY_LEFT,y+5,BODY_WIDTH,1)+1;
      g.setTextColor(c.text,c.background);
      y=paragraph(g,d.watch,BODY_LEFT,y,BODY_WIDTH);
    }
    if(bestStars){g.setTextColor(c.muted,c.background);g.setTextDatum(top_left);g.drawString("BEST",BODY_LEFT,216,1);g.setTextDatum(top_center);
      stars(g,BODY_LEFT+48,219,5,bestStars,c.number,c.muted);}
  }
  ControlsUI::footer(g,run.paused()?"A Resume  B More":"A Start  B More");
}

// The tilt a reticle's rim stands for: the target's upper edge sits at two
// thirds of the radius, and a level target is never smaller than 6 degrees there.
inline float rimDegrees(const Training::Target &t){return std::max(9.0f,float(t.tilt.scored() && t.tilt.max?t.tilt.max:t.tilt.min+10)*1.5f);}
// The launch page: the set's dots, what to hit, and the live tilt against the
// target ring. tiltValid, degrees, right and down are the level as the screen
// shows it (StickS3Level::forDisplay); ready: the detector would measure a pull now.
inline void ready(lgfx::LGFXBase &g,const Training::Run &run,bool tiltValid,float degrees,float right,float down,bool ready) {
  const Palette::Colors &c=ControlsUI::colors;
  const Training::Drill &d=run.drill();const Training::Target &t=d.target;
  const int cx=g.width()/2;
  ControlsUI::heading(g,d.name);
  pips(g,c,run,29);
  char line[40],band[24];
  const int cy=101,radius=42;
  const float rim=rimDegrees(t);
  g.drawCircle(cx,cy,radius,c.muted);
  g.drawFastHLine(cx-radius+3,cy,2*radius-6,c.muted);g.drawFastVLine(cx,cy-radius+3,2*radius-6,c.muted);
  const bool inBand=tiltValid && t.tilt.mark(degrees)==Training::Mark::Hit;
  if(t.tilt.scored()) {
    // The target: inside one ring for a level launch, between two for a tilted one.
    const uint16_t ring=inBand?c.ready:c.accent;
    const int outer=int(std::lround(float(t.tilt.max?t.tilt.max:rim)/rim*float(radius))),inner=int(std::lround(float(t.tilt.min)/rim*float(radius)));
    if(t.tilt.max)g.drawCircle(cx,cy,std::min(outer,radius-1),ring);
    if(t.tilt.min)g.drawCircle(cx,cy,std::max(inner,2),ring);
  }
  if(tiltValid) {
    // right and down are the level's own rim units (StickS3Level::RIM_DEGREES): only their direction is used.
    // On the rings' own scale, so the dot crosses a ring where the mark changes; held inside the rim.
    const float length=std::hypot(right,down),reach=std::min(degrees/rim*float(radius),float(radius-4));
    const int x=cx+(length>1e-4f?int(std::lround(right/length*reach)):0),y=cy+(length>1e-4f?int(std::lround(down/length*reach)):0);
    g.fillCircle(x,y,4,!t.tilt.scored()?c.accent:inBand?c.ready:c.warning);
    snprintf(line,sizeof(line),"%.0f deg",degrees);
    g.setTextColor(!t.tilt.scored()?c.text:inBand?c.ready:c.warning,c.background);
  } else {
    snprintf(line,sizeof(line),"-- deg");g.setTextColor(c.muted,c.background);
  }
  g.drawString(line,cx,148,2);
  // What to hit, in the player's units.
  int y=168;
  g.setTextColor(c.muted,c.background);
  if(t.tilt.scored()) {
    if(!t.tilt.min)snprintf(line,sizeof(line),"TILT UNDER %u",unsigned(t.tilt.max));
    else snprintf(line,sizeof(line),"TILT %s",bandText(band,sizeof(band),t.tilt));
    g.drawString(line,cx,y,1);y+=11;
  }
  if(run.floored()){g.setTextColor(c.warning,c.background);g.drawString("LOWER MIN RPM",cx,y,1);g.setTextColor(c.muted,c.background);y+=11;}
  else if(t.power.scored() && run.base()>0){snprintf(line,sizeof(line),"%s RPM",powerRpm(band,sizeof(band),run));g.drawString(line,cx,y,1);y+=11;}
  if(t.match && run.count()){char first[12];snprintf(line,sizeof(line),"MATCH %s",rpmText(first,sizeof(first),run.rep(0).rpm));g.drawString(line,cx,y,1);y+=11;}
  if(run.notice()!=Training::Run::Notice::None) {
    g.setTextColor(c.warning,c.background);
    g.drawString(run.notice()==Training::Run::Notice::NoTilt?"Tilt not read: again":"Under Min RPM: again",cx,201,1);
  }
  g.setTextColor(ready?c.ready:c.muted,c.background);
  g.drawString(ready?"LAUNCH":"WAIT",cx,211,2);
  ControlsUI::footer(g,"A How  Hold B Back");
}

// One criterion of a result: its name on the left, its value on the right,
// in the ready color for a hit and the warning color for a miss.
inline void resultRow(lgfx::LGFXBase &g,const Palette::Colors &c,const char *name,const char *value,Training::Mark mark,int y) {
  g.setTextColor(mark==Training::Mark::Hit?c.ready:c.warning,c.background);
  g.setTextDatum(top_left);g.drawString(name,10,y,2);
  g.setTextDatum(top_right);g.drawString(value,g.width()-10,y,2);
  g.setTextDatum(top_center);
}
// A launch's result: HIT or MISS, its RPM, each thing the drill marks, and
// after a miss the first thing to change.
inline void result(lgfx::LGFXBase &g,const Training::Run &run) {
  const Palette::Colors &c=ControlsUI::colors;
  const Training::Rep &r=run.last();
  const int cx=g.width()/2;
  ControlsUI::heading(g,run.drill().name);
  pips(g,c,run,29);
  g.setTextColor(r.hit()?c.ready:c.warning,c.background);
  g.drawString(r.hit()?"HIT":"MISS",cx,46,4);
  char line[24],number[12];
  snprintf(line,sizeof(line),"%s RPM",rpmText(number,sizeof(number),r.rpm));
  g.setTextColor(c.number,c.background);g.drawString(line,cx,78,2);
  int y=104;
  if(r.tiltMark!=Training::Mark::Unscored){snprintf(line,sizeof(line),"%.0f deg",r.tilt);resultRow(g,c,"Tilt",line,r.tiltMark,y);y+=21;}
  if(r.powerMark!=Training::Mark::Unscored){snprintf(line,sizeof(line),"%.0f%%",r.power);resultRow(g,c,"Power",line,r.powerMark,y);y+=21;}
  if(r.turnMark!=Training::Mark::Unscored){snprintf(line,sizeof(line),"%.0f deg",r.turn);resultRow(g,c,"Turn",line,r.turnMark,y);y+=21;}
  if(r.matchMark!=Training::Mark::Unscored) {
    snprintf(line,sizeof(line),"%+.0f%%",r.off);resultRow(g,c,"Match",line,r.matchMark,y);y+=21;
  }
  // After a miss, the one thing to change, under what was marked.
  if(!r.hit()){g.setTextColor(c.accent,c.background);g.drawString(Training::advice(r),cx,y+12,2);}
  ControlsUI::footer(g,"A Next  Hold B Back");
}

// The set: its stars, the hits, the averages, and the power base it set.
// next: the playlist has another drill after this one.
inline void summary(lgfx::LGFXBase &g,const Training::Run &run,unsigned bestStars,bool next) {
  const Palette::Colors &c=ControlsUI::colors;
  const int cx=g.width()/2;
  ControlsUI::heading(g,run.drill().name);
  stars(g,cx,50,13,run.stars(),c.number,c.muted);
  char line[32],number[12];
  snprintf(line,sizeof(line),"%u of %u hits",run.hits(),run.reps());
  g.setTextColor(c.text,c.background);g.drawString(line,cx,74,2);
  pips(g,c,run,97);
  int y=120;
  auto row=[&](const char *name,const char *value) {
    g.setTextDatum(top_left);g.setTextColor(c.muted,c.background);g.drawString(name,10,y+4,1);
    g.setTextDatum(top_right);g.setTextColor(c.text,c.background);g.drawString(value,g.width()-10,y,2);
    g.setTextDatum(top_center);y+=21;
  };
  snprintf(line,sizeof(line),"%s",rpmText(number,sizeof(number),run.meanRpm()));row("AVG RPM",line);
  float tilt=0;
  if(run.meanTilt(tilt)){snprintf(line,sizeof(line),"%.0f deg",tilt);row("AVG TILT",line);}
  if(run.drill().flags&Training::SETS_BASE){snprintf(line,sizeof(line),"%s",rpmText(number,sizeof(number),run.bestRpm()));row("POWER BASE",line);}
  if(bestStars>run.stars()) {
    g.setTextDatum(top_left);g.setTextColor(c.muted,c.background);g.drawString("BEST",10,y+4,1);g.setTextDatum(top_center);
    stars(g,g.width()-10-15,y+8,5,bestStars,c.number,c.muted);
  } else if(run.stars() && run.stars()==bestStars) {
    g.setTextColor(c.accent,c.background);g.drawString(run.stars()==Training::STARS?"Mastered":"Your best",cx,y+2,2);
  }
  ControlsUI::footer(g,next?"A Next drill  B Again":"A Done  B Again");
}
// The drill page, whichever part of the run is up.
inline void drill(lgfx::LGFXBase &g,const Training::Run &run,const Training::Progress &progress,bool next,
  bool tiltValid,float degrees,float right,float down,bool detectorReady) {
  switch(run.phase()) {
    case Training::Run::Phase::Brief:brief(g,run,progress.stars(run.drill().id));break;
    case Training::Run::Phase::Ready:ready(g,run,tiltValid,degrees,right,down,detectorReady);break;
    case Training::Run::Phase::Result:result(g,run);break;
    case Training::Run::Phase::Summary:summary(g,run,progress.stars(run.drill().id),next);break;
  }
}
}

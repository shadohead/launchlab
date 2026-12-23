#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include "controls_ui.h"
#include "training_setup.h"

// Training's pages (docs/FIRMWARE_TRAINING.md): the launch page, with the
// live tilt against the drill's target; each launch's result; the set's
// summary; the list of drills; and the open drill's targets. The first three
// are one armed page: each says whether a launch would be measured now. Pure
// drawing from the run, the setup and the record, so the host renderer draws
// exactly what the device does.
namespace TrainingUI {
// The page's side margins and the armed line's place, above the footer.
static constexpr int WIDTH=135,LEFT=10,STATUS_Y=208;
inline int textWidth(lgfx::LGFXBase &g,const char *text,int font){return font==2?g.textWidth(text,&fonts::Font2):int(std::strlen(text))*6;}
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
// The run's power target in RPM, to the nearest hundred and never under Min
// RPM: "6,700+ rpm" or "4,000-5,000". Before there is a base it cannot be
// said: Full power sets one, and the page's cue sends the others there.
inline const char *powerRpm(char *out,unsigned length,const Training::Run &run) {
  char low[12],high[12];
  if(run.floored())snprintf(out,length,"Lower Min RPM");
  else if(run.base()<=0)snprintf(out,length,"%s",run.drill().flags&Training::SETS_BASE?"All out":"--");
  else {
    rpmText(low,sizeof(low),float(run.lowRpm()));
    // Min RPM at the target's very top leaves the one figure.
    if(run.target().power.max && run.highRpm()==run.lowRpm())snprintf(out,length,"%s rpm",low);
    else if(run.target().power.max)snprintf(out,length,"%s-%s",low,rpmText(high,sizeof(high),float(run.highRpm())));
    else snprintf(out,length,"%s+ rpm",low);
  }
  return out;
}
// A label row: a small muted name on the left, its value on the right, in the
// small font too when the two would not fit side by side.
inline void row(lgfx::LGFXBase &g,const Palette::Colors &c,const char *name,const char *value,uint16_t ink,int y) {
  g.setTextDatum(top_left);g.setTextColor(c.muted,c.background);g.drawString(name,LEFT,y+4,1);
  const bool fits=textWidth(g,name,1)+6+textWidth(g,value,2)<=WIDTH-2*LEFT;
  g.setTextDatum(top_right);g.setTextColor(ink,c.background);g.drawString(value,WIDTH-LEFT,fits?y:y+4,fits?2:1);
  g.setTextDatum(top_center);
}
// The page's one big number, with its unit small beside it, centered.
inline void big(lgfx::LGFXBase &g,const Palette::Colors &c,const char *number,const char *unit,uint16_t ink,int y) {
  static constexpr int GAP=5;
  const int wide=g.textWidth(number,&fonts::Font4),x=WIDTH/2-(wide+GAP+textWidth(g,unit,2))/2;
  g.setTextDatum(top_left);g.setTextColor(ink,c.background);
  g.drawString(number,x,y,4);g.drawString(unit,x+wide+GAP,y+6,2);
  g.setTextDatum(top_center);
}
// Whether a launch would be measured now. It would count on every page of a set.
inline void status(lgfx::LGFXBase &g,const Palette::Colors &c,bool ready) {
  g.setTextColor(ready?c.ready:c.muted,c.background);
  g.drawString(ready?"LAUNCH":"WAIT",WIDTH/2,STATUS_Y,2);
}

// The drills in the order they are taught, in groups, each with its best
// stars (a point for each still to win); the player's own earns none. The
// Menu's rows and spacing.
inline void drills(lgfx::LGFXBase &g,const Training::Progress &progress,unsigned selected) {
  const Palette::Colors &c=ControlsUI::colors;
  ControlsUI::heading(g,"Drills");
  int space=0;
  for(unsigned i=0;i<Training::DRILL_COUNT;++i) {
    if((Training::DRILL_GROUPS>>i)&1u)space+=2;
    const Training::Drill &d=Training::drill(i);
    const int y=26+int(i)*18+space;
    if(i==selected)g.drawRoundRect(4,y-1,WIDTH-8,18,4,c.accent);
    g.setTextDatum(top_left);g.setTextColor(i==selected?c.accent:c.text,c.background);
    g.drawString(d.name,8,y,2);
    g.setTextDatum(top_center);
    if(d.flags&Training::OWN)continue;
    for(unsigned n=0;n<Training::STARS;++n) {
      const int x=WIDTH-26+int(n)*8;
      if(n<progress.stars(d.id))star(g,x,y+8,3,true,c.number);
      else g.fillRect(x,y+8,2,2,c.muted);
    }
  }
  ControlsUI::footer(g,"A Start  B Next");
}

// The open drill's targets: what a launch must do, how many make a set. A
// value the player moved is in the accent, and the power's RPM is the one the
// next launch is marked on.
inline void targets(lgfx::LGFXBase &g,const Controls::State &state) {
  using Row=Controls::State::TargetRow;
  const Palette::Colors &c=ControlsUI::colors;
  const Training::Drill &d=Training::drill(state.drillAt());
  const Training::Target t=state.training.target(d);
  const float base=state.nextBase();
  ControlsUI::heading(g,d.name);
  Row rows[Controls::State::TARGET_ROWS];const unsigned count=state.targetRows(rows);
  int y=42;
  for(unsigned i=0;i<count;++i) {
    char text[24]="",rpm[24]="",number[12];const char *name="";bool moved=false;
    const Training::Band &p=t.power;
    switch(rows[i]) {
      case Row::Tilt:name="Tilt";moved=state.training.tilt[d.id];
        if(!t.tilt.scored())snprintf(text,sizeof(text),"Off");
        else snprintf(text,sizeof(text),"%u-%u deg",unsigned(t.tilt.min),unsigned(t.tilt.max));
        break;
      case Row::Power:name="Power";moved=state.training.power[d.id];
        if(!p.scored())snprintf(text,sizeof(text),"Off");
        else {
          if(p.max)snprintf(text,sizeof(text),"%u-%u%%",unsigned(p.min),unsigned(p.max));
          else snprintf(text,sizeof(text),"%u%%+",unsigned(p.min));
          if(base>0) {
            rpmText(number,sizeof(number),float(Training::rpmAt(p.min,base)));
            if(p.max){char high[12];snprintf(rpm,sizeof(rpm),"%s-%s rpm",number,rpmText(high,sizeof(high),float(Training::rpmAt(p.max,base))));}
            else snprintf(rpm,sizeof(rpm),"%s+ rpm",number);
          } else snprintf(rpm,sizeof(rpm),"of your best");
        }
        break;
      case Row::Match:name="Match";moved=state.training.match[d.id];snprintf(text,sizeof(text),"%u%%",unsigned(t.match));break;
      case Row::Launches:name="Launches";moved=state.training.launches!=Training::SET;snprintf(text,sizeof(text),"%u",unsigned(state.training.launches));break;
      case Row::Reset:name="Reset";break;
      case Row::Done:name="Done";break;
    }
    const bool selected=i==state.targetRow,tall=*rpm;
    const int height=tall?36:25;
    if(selected)g.drawRoundRect(4,y-4,WIDTH-8,height,4,c.accent);
    g.setTextColor(selected?c.accent:c.text,c.background);
    if(*text) {
      g.setTextDatum(top_left);g.drawString(name,LEFT,y,2);
      g.setTextDatum(top_right);g.setTextColor(selected || moved?c.accent:c.text,c.background);g.drawString(text,WIDTH-LEFT,y,2);
      if(tall){g.setTextColor(c.muted,c.background);g.drawString(rpm,WIDTH-LEFT,y+18,1);}
      g.setTextDatum(top_center);
    } else g.drawString(name,WIDTH/2,y,2);
    y+=height+3;
  }
  const Row at=rows[state.targetRow<count?state.targetRow:0];
  ControlsUI::footer(g,at==Row::Done?"A Done  B Next":at==Row::Reset?"A Reset  B Next":"A +  Hold A -  B Next");
}

// The tilt a reticle's rim stands for: the target's upper edge sits at two
// thirds of the radius, and a level target is never smaller than 6 degrees there.
inline float rimDegrees(const Training::Target &t){return std::max(9.0f,float(t.tilt.scored() && t.tilt.max?t.tilt.max:t.tilt.min+10)*1.5f);}
// The launch page: the drill and its cue, the set's dots, the live tilt
// against the target ring, and what to hit. tiltValid, degrees, right and
// down are the level as the screen shows it (StickS3Level::forDisplay);
// ready: the detector would measure a pull now.
inline void ready(lgfx::LGFXBase &g,const Training::Run &run,const Training::Setup &setup,bool tiltValid,float degrees,float right,float down,bool ready) {
  const Palette::Colors &c=ControlsUI::colors;
  const Training::Drill &d=run.drill();const Training::Target &t=run.target();
  const int cx=WIDTH/2;
  ControlsUI::heading(g,d.name);
  // Why the last pull did not count takes the cue's line until the next one;
  // so does what a new player should do first, before the power can be marked.
  using Notice=Training::Run::Notice;
  const auto notice=run.notice();
  const bool unset=t.power.scored() && run.base()<=0 && !(d.flags&Training::SETS_BASE);
  g.setTextColor(notice!=Notice::None?c.warning:unset?c.accent:c.muted,c.background);
  g.drawString(notice==Notice::NoTilt?"Tilt not read: again":notice==Notice::UnderMin?"Under Min RPM: again":unset?"First do Full power":d.cue,cx,27,1);
  pips(g,c,run,41);
  char line[40],number[12];
  const int cy=97,radius=39;
  const float rim=rimDegrees(t);
  g.drawCircle(cx,cy,radius,c.muted);
  g.drawFastHLine(cx-radius+3,cy,2*radius-5,c.muted);g.drawFastVLine(cx,cy-radius+3,2*radius-5,c.muted);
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
    snprintf(line,sizeof(line),"%.0f",degrees);
    big(g,c,line,"deg",!t.tilt.scored()?c.text:inBand?c.ready:c.warning,142);
  } else big(g,c,"--","deg",c.muted,142);
  // What to hit, in the player's units; a target they moved in the accent.
  int y=169;
  if(t.tilt.scored()) {
    snprintf(line,sizeof(line),"%u-%u deg",unsigned(t.tilt.min),unsigned(t.tilt.max));
    row(g,c,"TILT",line,setup.tilt[d.id]?c.accent:c.text,y);y+=18;
  }
  if(t.power.scored()) {
    row(g,c,"POWER",powerRpm(line,sizeof(line),run),run.floored()?c.warning:setup.power[d.id]?c.accent:c.text,y);y+=18;
  }
  if(t.match) {
    if(run.count())snprintf(line,sizeof(line),"%s rpm",rpmText(number,sizeof(number),run.rep(0).rpm));
    else snprintf(line,sizeof(line),"within %u%%",unsigned(t.match));
    row(g,c,"MATCH",line,setup.match[d.id]?c.accent:c.text,y);
  }
  status(g,c,ready);
  ControlsUI::footer(g,"A Targets  B Drills");
}

// One criterion of a result: its name on the left, its value on the right,
// in the ready color for a hit and the warning color for a miss.
inline void resultRow(lgfx::LGFXBase &g,const Palette::Colors &c,const char *name,const char *value,Training::Mark mark,int y) {
  g.setTextColor(mark==Training::Mark::Hit?c.ready:c.warning,c.background);
  g.setTextDatum(top_left);g.drawString(name,LEFT,y,2);
  g.setTextDatum(top_right);g.drawString(value,WIDTH-LEFT,y,2);
  g.setTextDatum(top_center);
}
// A launch's result: HIT or MISS, its RPM, each thing the drill marks, and
// after a miss the first thing to change.
inline void result(lgfx::LGFXBase &g,const Training::Run &run,bool ready) {
  const Palette::Colors &c=ControlsUI::colors;
  const Training::Rep &r=run.last();
  const int cx=WIDTH/2;
  ControlsUI::heading(g,run.drill().name);
  pips(g,c,run,41);
  g.setTextColor(r.hit()?c.ready:c.warning,c.background);
  g.drawString(r.hit()?"HIT":"MISS",cx,60,4);
  char line[24];
  big(g,c,rpmText(line,sizeof(line),r.rpm),"rpm",c.number,86);
  int y=118;
  if(r.tiltMark!=Training::Mark::Unscored){snprintf(line,sizeof(line),"%.0f deg",r.tilt);resultRow(g,c,"Tilt",line,r.tiltMark,y);y+=20;}
  if(r.powerMark!=Training::Mark::Unscored){snprintf(line,sizeof(line),"%.0f%%",r.power);resultRow(g,c,"Power",line,r.powerMark,y);y+=20;}
  if(r.turnMark!=Training::Mark::Unscored){snprintf(line,sizeof(line),"%.0f deg",r.turn);resultRow(g,c,"Turn",line,r.turnMark,y);y+=20;}
  if(r.matchMark!=Training::Mark::Unscored) {
    snprintf(line,sizeof(line),"%+.0f%%",r.off);resultRow(g,c,"Match",line,r.matchMark,y);y+=20;
  }
  // After a miss, the one thing to change, under what was marked.
  if(!r.hit()){g.setTextColor(c.accent,c.background);g.drawString(Training::advice(r),cx,180,2);}
  status(g,c,ready);
  ControlsUI::footer(g,"A Next  B Drills");
}

// The set: its stars and hits, the averages, and the power base it set. One
// played with other targets or fewer launches shows its hits alone: stars
// are for the drill as it is.
inline void summary(lgfx::LGFXBase &g,const Training::Run &run,unsigned bestStars,bool ready) {
  const Palette::Colors &c=ControlsUI::colors;
  const int cx=WIDTH/2;
  ControlsUI::heading(g,run.drill().name);
  pips(g,c,run,41);
  char line[32],number[12];
  if(run.ranked()) {
    stars(g,cx,74,13,run.stars(),c.number,c.muted);
    snprintf(line,sizeof(line),"%u of %u hits",run.hits(),run.reps());
    g.setTextColor(c.text,c.background);g.drawString(line,cx,94,2);
  } else {
    snprintf(line,sizeof(line),"%u of %u",run.hits(),run.reps());
    big(g,c,line,"hits",c.number,64);
    if(!(run.drill().flags&Training::OWN)) {
      if(run.reps()<Training::SET)snprintf(line,sizeof(line),"No stars: set of %u",run.reps());
      else snprintf(line,sizeof(line),"No stars: own targets");
      g.setTextColor(c.muted,c.background);g.drawString(line,cx,98,1);
    }
  }
  int y=118;
  row(g,c,"AVG RPM",rpmText(number,sizeof(number),run.meanRpm()),c.text,y);y+=20;
  float tilt=0;
  if(run.meanTilt(tilt)){snprintf(line,sizeof(line),"%.0f deg",tilt);row(g,c,"AVG TILT",line,c.text,y);y+=20;}
  if(run.drill().flags&Training::SETS_BASE){row(g,c,"POWER BASE",rpmText(number,sizeof(number),run.bestRpm()),c.text,y);y+=20;}
  if(run.ranked() && bestStars>run.stars()) {
    g.setTextDatum(top_left);g.setTextColor(c.muted,c.background);g.drawString("BEST",LEFT,y+4,1);g.setTextDatum(top_center);
    stars(g,WIDTH-LEFT-18,y+8,5,bestStars,c.number,c.muted);
  } else if(run.stars() && run.stars()==bestStars) {
    g.setTextColor(c.accent,c.background);g.drawString(run.stars()==Training::STARS?"Mastered":"Your best",cx,y+2,2);
  }
  status(g,c,ready);
  ControlsUI::footer(g,"A Next drill  B List");
}
// The armed page, whichever part of the set is up.
inline void training(lgfx::LGFXBase &g,const Training::Run &run,const Training::Setup &setup,const Training::Progress &progress,
  bool tiltValid,float degrees,float right,float down,bool detectorReady) {
  if(!run.active())return;
  switch(run.phase()) {
    case Training::Run::Phase::Ready:ready(g,run,setup,tiltValid,degrees,right,down,detectorReady);break;
    case Training::Run::Phase::Result:result(g,run,detectorReady);break;
    case Training::Run::Phase::Summary:summary(g,run,progress.stars(run.drill().id),detectorReady);break;
  }
}
}

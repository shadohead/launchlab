#pragma once
#include <cmath>
#include "practice_history.h"
#include "practice_views.h"
#include "palette.h"

namespace PracticeUI {
static constexpr unsigned ROWS=5,PULL_WINDOW=30,SESSION_WINDOW=12;
inline unsigned window(View view){return unsigned(view)>=unsigned(View::Battery)?0:view==View::Recent?ROWS:view==View::Pulls?PULL_WINDOW:SESSION_WINDOW;}
inline unsigned count(const PracticeHistory &h,View view){return unsigned(view)>=unsigned(View::Battery)?0:view==View::Sessions?h.sessions():h.size();}
// One session as the launches page shows it. Its record covers every launch;
// the lowest one is known only while the ring still holds them all.
struct Summary {uint32_t number=0,count=0;float mean=0,best=0,low=0;};
inline Summary summary(const PracticeHistory &h,uint32_t number) {
  Summary s;s.number=number;
  uint32_t held=0;double sum=0;float low=INFINITY,best=0;
  for(unsigned i=0;i<h.size();++i) {
    const auto &r=*h.recent(i);if(r.session!=number)continue;
    ++held;sum+=r.rpm;low=std::min(low,r.rpm);best=std::max(best,r.rpm);
  }
  for(unsigned i=0;i<h.sessions();++i) {
    const auto &record=*h.session(i);if(record.number!=number)continue;
    s.count=record.count;s.mean=record.mean();s.best=record.best;
    if(held==record.count)s.low=low;
    return s;
  }
  // Its record is gone (25 sessions ago): what the launches still say.
  s.count=held;s.mean=held?float(sum/held):0;s.best=best;
  return s;
}
inline void draw(lgfx::LGFXBase &g,const PracticeHistory &h,View mode,unsigned offset,bool demo,const Palette::Colors &c) {
  const int cx=g.width()/2;
  g.setTextDatum(top_center);g.setTextColor(demo?c.warning:c.text,c.background);
  const unsigned total=count(h,mode);
  if(offset>=total)offset=0;
  const unsigned n=std::min(window(mode),total-offset);
  char line[64];
  // The launches are headed by the session of the newest one shown: going
  // back changes it, and its numbers, with them.
  const uint32_t shown=total && mode==View::Recent?h.recent(offset)->session:0;
  if(shown)snprintf(line,sizeof(line),"Session %lu",(unsigned long)shown);
  else snprintf(line,sizeof(line),"%s",mode==View::Recent?"Launches":mode==View::Pulls?"Launch trend":"Session trend");
  g.drawString(demo?"DEMO":line,cx,8,2);
  g.setTextColor(c.text,c.background);
  if(!total) {
    g.drawString("No launches yet",cx,98,2);
    g.setTextColor(c.muted,c.background);
    g.drawString("Hold B Back",cx,231,1);
    return;
  }
  if(mode==View::Recent) {
    const Summary session=summary(h,shown);
    snprintf(line,sizeof(line),"Avg RPM, %lu launch%s",(unsigned long)session.count,session.count==1?"":"es");
    g.setTextColor(c.muted,c.background);g.drawString(line,cx,32,1);
    snprintf(line,sizeof(line),"%.0f",session.mean);g.setTextColor(c.number,c.background);g.drawString(line,cx,45,4);
    if(session.low>0)snprintf(line,sizeof(line),"Low %.0f  Best %.0f",session.low,session.best);
    else snprintf(line,sizeof(line),"Best %.0f",session.best);
    g.setTextColor(c.accent,c.background);g.drawString(line,cx,74,1);
    g.drawFastHLine(8,89,g.width()-16,c.muted);
    for(unsigned i=0;i<n;++i) {
      const auto &r=*h.recent(offset+i);const int y=95+int(i)*20;
      const bool same=r.session==session.number;
      g.setTextDatum(top_left);g.setTextColor(c.muted,c.background);
      snprintf(line,sizeof(line),"#%lu",(unsigned long)r.number);g.drawString(line,8,y+5,1);
      if(!same){snprintf(line,sizeof(line),"S%lu",(unsigned long)r.session);g.drawString(line,48,y+5,1);}
      g.setTextDatum(top_right);g.setTextColor(same?c.text:c.muted,c.background);
      snprintf(line,sizeof(line),"%.0f",r.rpm);g.drawString(line,g.width()-8,y,2);
    }
    g.setTextDatum(top_center);g.setTextColor(c.muted,c.background);
    snprintf(line,sizeof(line),"%u-%u of %u",offset+1,offset+n,total);g.drawString(line,cx,203,1);
  } else {
    const bool sessions=mode==View::Sessions;
    const float mean=sessions?h.session(offset)->mean():h.recentMean(offset,std::min(5u,n));
    snprintf(line,sizeof(line),"%.0f",mean);g.setTextColor(c.number,c.background);g.drawString(line,cx,34,4);
    if(sessions)snprintf(line,sizeof(line),"Avg RPM, session %lu",(unsigned long)h.session(offset)->number);
    else snprintf(line,sizeof(line),"Avg RPM, last %u",std::min(5u,n));
    g.setTextColor(c.muted,c.background);g.drawString(line,cx,63,1);
    if(sessions)snprintf(line,sizeof(line),"Best %.0f of %lu",h.session(offset)->best,(unsigned long)h.session(offset)->count);
    else if(offset)snprintf(line,sizeof(line),"#%lu: %.0f",(unsigned long)h.recent(offset)->number,h.recent(offset)->rpm);
    else snprintf(line,sizeof(line),"Latest: %.0f",h.recent()->rpm);
    g.setTextColor(c.text,c.background);g.drawString(line,cx,82,1);
    // Time scale is practice order. Equal horizontal spacing does not claim
    // elapsed days or minutes, and session means are one point per session.
    float values[PULL_WINDOW]={};uint32_t numbers[PULL_WINDOW]={};
    float lo=INFINITY,hi=0;
    for(unsigned i=0;i<n;++i) {
      const unsigned index=offset+n-1-i;
      values[i]=sessions?h.session(index)->mean():h.recent(index)->rpm;
      numbers[i]=sessions?h.session(index)->number:h.recent(index)->number;
      lo=std::min(lo,values[i]);hi=std::max(hi,values[i]);
    }
    const float pad=std::max(200.0f,(hi-lo)*0.15f);
    lo=std::max(0.0f,lo-pad);hi+=pad;
    const int left=35,right=127,top=108,bottom=179;
    auto px=[&](unsigned i){return n<=1?(left+right)/2:left+int(i*(right-left)/(n-1));};
    auto py=[&](float value){return bottom-int((value-lo)/(hi-lo)*(bottom-top));};
    g.setTextDatum(top_right);g.setTextColor(c.muted,c.background);
    snprintf(line,sizeof(line),"%.1fK",hi/1000);g.drawString(line,left-5,top-2,1);
    snprintf(line,sizeof(line),"%.1fK",lo/1000);g.drawString(line,left-5,bottom-6,1);
    g.setTextDatum(top_left);
    g.drawFastVLine(left-2,top,bottom-top+1,c.muted);
    g.drawFastHLine(left-2,bottom,right-left+3,c.muted);
    for(unsigned i=0;i<n;++i) {
      const uint16_t color=sessions?c.accent:c.muted;
      if(sessions && i)g.drawLine(px(i-1),py(values[i-1]),px(i),py(values[i]),color);
      g.fillCircle(px(i),py(values[i]),sessions?2:1,color);
    }
    if(!sessions && n>=5) {
      // Only complete trailing five-pull averages; no padded early windows.
      float previous=0;
      for(unsigned i=4;i<n;++i) {
        float average=0;for(unsigned j=i-4;j<=i;++j)average+=values[j]/5;
        if(i>4)g.drawLine(px(i-1),py(previous),px(i),py(average),c.accent);
        g.fillCircle(px(i),py(average),1,c.accent);previous=average;
      }
    }
    snprintf(line,sizeof(line),"%s%lu",sessions?"S":"#",(unsigned long)numbers[0]);g.drawString(line,left,186,1);
    g.setTextDatum(top_right);snprintf(line,sizeof(line),"%s%lu",sessions?"S":"#",(unsigned long)numbers[n-1]);g.drawString(line,right,186,1);
    g.setTextDatum(top_center);g.setTextColor(c.accent,c.background);
    if((sessions && n>=4) || (!sessions && n>=10)) {
      const unsigned k=sessions?2:5;float first=0,last=0;
      for(unsigned i=0;i<k;++i){first+=values[i]/k;last+=values[n-k+i]/k;}
      // The newest few against the oldest few of those shown.
      snprintf(line,sizeof(line),"%+.0f%% over %u %s",100*(last-first)/first,n,sessions?"sessions":"launches");
    } else {
      g.setTextColor(c.muted,c.background);
      snprintf(line,sizeof(line),sessions?"Needs 4 sessions":"Needs 10 launches");
    }
    g.drawString(line,cx,203,1);
  }
  g.setTextDatum(top_center);g.setTextColor(c.muted,c.background);
  g.drawString("Hold B Back",cx,219,1);
  // A goes on to the next view. B goes back in time, and from the oldest
  // launches comes round to the newest; with one page there is nothing to do.
  const char *next=mode==View::Recent?"A Trend":mode==View::Pulls?"A Sessions":"A Launches";
  snprintf(line,sizeof(line),"%s%s",next,total<=window(mode)?"":offset+n<total?"  B Older":"  B Newest");
  g.drawString(line,cx,231,1);
}
}

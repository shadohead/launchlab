// The recap's RPM curve (0.20.5): every strong turn of a launch, from the
// slow turns before it through its peak to the slow turns that ended it.
#include "sensor_profile.h"
#include <cassert>
#include <cmath>
#include <iostream>
#include <vector>
using D=AnalogTachometer;
static void level(D &d,int value,uint32_t us){for(uint32_t i=0;i<us/20;i++)d.feed(uint16_t(value));}
static void turn(D &d,uint32_t period,int low=250,int high=1250){level(d,high,period/2);level(d,low,period-period/2);}
static D ready(){D d;level(d,250,1200000);assert(d.phase==D::Phase::Ready);return d;}
static void finish(D &d){level(d,250,1600000);}
static uint32_t periodOf(float rpm){return uint32_t(lroundf(60e6f/rpm/20))*20;}
static bool near(float a,float b,float tolerance){return std::fabs(a-b)<=tolerance;}
// The detector as the StickS3 runs it: a launch's result is a single turn.
static D stick(){D d;StickS3SensorProfile::configure(d);level(d,250,1200000);assert(d.phase==D::Phase::Ready);return d;}
// A strong turn whose mark fills most of it, a shape no neighbouring turn has:
// the single-turn peak refuses it, whatever its speed.
static void misshapen(D &d,uint32_t period){const uint32_t high=period*17/20;level(d,1250,high);level(d,250,period-high);}
static void pull(D &d,std::initializer_list<float> rpms){for(float rpm:rpms)turn(d,periodOf(rpm));}
// The graph's peak is the launch's: nothing above it, and the fastest turn
// the result reports is on the graph.
static void agrees(const D &d) {
  const auto &c=d.curve;
  assert(near(c.peak(),d.singlePeakRpm,1));
  for(unsigned i=1;i<c.count;++i)assert(c.ms[i]>c.ms[i-1]);
}
int main() {
  // A pull: the gear starting from rest, rising to 6,000 RPM, then slowing
  // until two slow turns end it. Turn periods are whole samples.
  {
    D d=ready();
    std::vector<float> rpms;
    for(float rpm:{400.f,700.f,900.f})rpms.push_back(rpm);
    for(float rpm=1200;rpm<6000;rpm*=1.3f)rpms.push_back(rpm);
    for(float rpm:{6000.f,6000.f,5600.f,5000.f,3900.f,3500.f})rpms.push_back(rpm);
    for(float rpm:rpms)turn(d,periodOf(rpm));
    // A turn completes at the next mark's rise: this one closes the last slow
    // turn, which ends the launch, and is itself after the end.
    turn(d,periodOf(3200));finish(d);
    assert(d.launches==1 && d.resultValid && d.ended==D::End::Slowdown);
    const auto &c=d.curve;
    // Three slow turns lead into the launch (the 1,000 RPM floor starts it),
    // and every turn is a point, through both slow turns that ended it.
    assert(c.stride==1);
    assert(near(c.rpm[0],400,5));
    assert(near(c.peak(),6000,30));
    for(unsigned i=1;i<c.count;++i)assert(c.ms[i]>c.ms[i-1]);
    assert(near(c.rpm[c.count-1],3500,20) && near(c.rpm[c.count-2],3900,20));
    // Each point is one turn, in order: the turns from the first point on.
    unsigned first=0;
    assert(c.count==rpms.size());
    for(unsigned i=0;i<c.count;++i)assert(near(c.rpm[i],rpms[first+i],rpms[first+i]*.01f));
    // The points end where the turns end, in ms from the first turn's start.
    float ms=0;for(unsigned i=0;i<c.count;++i){ms+=60000.f/rpms[first+i];assert(near(c.ms[i],ms,1.5f));}
  }
  // A long pull folds in pairs: the points stay within POINTS, the fastest
  // turn survives as the peak and the last point is the last turn.
  {
    D d=ready();
    for(unsigned i=0;i<250;++i)turn(d,periodOf(i==137?3300:3000));
    turn(d,periodOf(1800));turn(d,periodOf(1600));turn(d,periodOf(1500));finish(d);
    assert(d.launches==1 && d.ended==D::End::Slowdown);
    const auto &c=d.curve;
    assert(c.stride>1 && c.count<=D::Curve::POINTS && c.count>D::Curve::POINTS/2);
    assert(near(c.peak(),3300,15));
    for(unsigned i=1;i<c.count;++i)assert(c.ms[i]>c.ms[i-1]);
    const float total=250*20.f+60000.f/1800+60000.f/1600;
    assert(near(c.ms[c.count-1],total,3));
    // A folded point keeps its faster turn: the last one holds the slow
    // pair or a fast turn before it, never a speed no turn had.
    for(unsigned i=0;i<c.count;++i)assert(c.rpm[i]<=3315);
  }
  // A new launch starts its own curve; lost samples clear it.
  {
    D d=ready();
    for(float rpm:{3000.f,3500.f,4000.f,4000.f,4000.f,2500.f,2200.f,2000.f})turn(d,periodOf(rpm));finish(d);
    assert(d.launches==1 && near(d.curve.peak(),4000,20));
    for(float rpm:{1800.f,2000.f,2000.f,2000.f,1200.f,1100.f,1000.f})turn(d,periodOf(rpm));finish(d);
    assert(d.launches==2 && near(d.curve.peak(),2000,10) && near(d.curve.rpm[0],1800,10));
    d.dataLoss();assert(d.curve.count==0);
  }
  // Slow handling never forms a curve: no launch, nothing to draw.
  {
    D d=ready();for(unsigned i=0;i<12;++i)turn(d,periodOf(600));finish(d);
    assert(d.launches==0 && d.curve.count==0);
  }
  // Launches 1535 and 1538 (2026-11-02): a 21-26 ms first turn before the
  // launch, 2,289-2,733 RPM, against results of 1,588 and 1,601. It is no
  // part of the launch and the peak never judged it.
  {
    D d=stick();
    pull(d,{2733,1150,1300,1450,1560,1601,1500,1350,1200,1000,900,850});finish(d);
    assert(d.launches==1 && near(d.singlePeakRpm,1601,10));
    agrees(d);
    assert(near(d.curve.rpm[0],1150,10) && d.curve.count==10);
  }
  // Launch 1536: 2,532 RPM 755 ms into a 1,610 RPM pull, with 450 ms more
  // after it. The turn is taken off and the fall carries on.
  {
    D d=stick();
    pull(d,{1200,1350,1500,1600,1610,1550,1450,1350});
    misshapen(d,periodOf(2532));
    pull(d,{1300,1200,1000,900,850});finish(d);
    assert(d.launches==1 && d.ended==D::End::Slowdown && near(d.singlePeakRpm,1610,10));
    agrees(d);
    assert(d.curve.count==12);
  }
  // A notch splits the last turn in two. The peak refuses both; neither is
  // the speed.
  {
    D d=stick();
    pull(d,{1200,1350,1500,1600,1610,1550,1450,1300,1250});
    const uint32_t half=periodOf(2500);turn(d,half);turn(d,half);
    pull(d,{1250,1200});finish(d);
    assert(d.launches==1 && near(d.singlePeakRpm,1610,10) && d.singlePeakRejected);
    agrees(d);
    assert(near(d.curve.rpm[d.curve.count-1],1250,10));
  }
  // Launches 1537 and 1541: the last point the fastest, 5,657 RPM against a
  // 3,939 RPM result, a turn the peak refused on its way out.
  {
    D d=stick();
    pull(d,{2000,2500,3000,3500,3939,3800,3700});
    // The next mark's rise completes the surge; nothing follows it.
    misshapen(d,periodOf(5657));turn(d,periodOf(3500));finish(d);
    assert(d.launches==1 && d.ended==D::End::Gap && near(d.singlePeakRpm,3939,10));
    agrees(d);
    assert(near(d.curve.rpm[d.curve.count-1],3700,10));
  }
  // A refused turn the peak does not contradict is still the pull: a turn
  // stays on the graph unless it is faster than the result.
  {
    D d=stick();
    pull(d,{2000,2500,3000,3500,4000,3900,3700});
    misshapen(d,periodOf(3400));pull(d,{3200,2500,2000,1800});finish(d);
    assert(d.launches==1 && near(d.singlePeakRpm,4000,10));
    agrees(d);
    bool drawn=false;for(unsigned i=0;i<d.curve.count;++i)drawn|=near(d.curve.rpm[i],3400,10);
    assert(drawn);
  }
  // One rising edge moved by a light change makes a turn read short. The
  // result takes that turn's length from its falls (1.0.0), and so does the
  // graph: the turn is drawn, at the result's speed, wherever it falls.
  // Before, the recap drew 7,454 over a 5,595 RPM result.
  for(int moved=0;moved<=7;++moved)for(const int by:{-1500,1500}) {
    if(!moved && by<0)continue;
    D d=stick();
    const auto rise=[&](int k){return 100000+k*10000+(k==moved?by:0);};
    level(d,250,uint32_t(rise(0)));
    for(int k=0;k<9;++k){level(d,1250,uint32_t(100000+k*10000+4700-rise(k)));level(d,250,uint32_t(rise(k+1)-100000-k*10000-4700));}
    turn(d,17000);turn(d,18000);turn(d,20000);finish(d);
    assert(d.launches==1 && near(d.singlePeakRpm,6000,250));
    agrees(d);
    // Each turn once, through the slow two that ended it. An early second or
    // third rise starts the launch a turn or two later: the short turn is then
    // one before the launch, which the peak never judged, and is taken off.
    assert(d.curve.count==(by<0 && (moved==1 || moved==2)?10:11));
  }
  // The 3-turn peak can sit either side of the single-turn one; the result it
  // gives is a window's average, so a faster turn in the window stays drawn.
  {
    D d=stick();
    pull(d,{3000,3600,4200,4800,5600,4800,4200,3600,3000,2400,2000,1800});finish(d);
    assert(d.launches==1 && d.sustainedPeakRpm<d.singlePeakRpm-100);
    agrees(d);
  }
  // A long pull folds, and a refused turn folded into a point goes with it:
  // no point stands above the result, even when the point is the peak's own.
  for(const unsigned refused:{150u,101u}) {
    D d=stick();
    for(unsigned i=0;i<190;++i) {
      if(i==refused)misshapen(d,periodOf(6000));else turn(d,periodOf(i==100?3300:3000));
    }
    turn(d,periodOf(1800));turn(d,periodOf(1600));turn(d,periodOf(1500));finish(d);
    assert(d.launches==1 && d.curve.stride>1 && near(d.singlePeakRpm,3300,15));
    agrees(d);
  }
  // The curve knows which turn the result came from. A mark under the start
  // floor is not drawn, but between two strong ones it can be the peak.
  {
    D d=stick();
    const auto mark=[&](float rpm,int counts){const uint32_t p=periodOf(rpm);level(d,250+counts,p/2);level(d,250,p-p/2);};
    for(int i=0;i<6;++i)mark(3000,100);
    mark(3300,75);
    for(int i=0;i<4;++i)mark(3000,100);
    mark(2700,75);
    for(int i=0;i<4;++i)mark(3000,100);
    mark(1900,100);mark(1700,100);mark(1500,100);finish(d);
    assert(d.launches==1 && near(d.singlePeakRpm,3330,15));  // a weak mark's edges read a little fast
    if(!near(d.curve.peak(),d.singlePeakRpm,1))std::cout<<"a "<<d.singlePeakRpm<<" RPM result is missing from its graph, which peaks at "<<d.curve.peak()<<"\n";
    agrees(d);
    // The slower weak turn after it stays off.
    for(unsigned i=0;i<d.curve.count;++i)assert(d.curve.rpm[i]>2900 || d.curve.rpm[i]<2000);
  }
  // Folded, the peak's point is the one its turn is in, although a refused
  // turn stands above it there and in an earlier point too.
  {
    D d=stick();uint32_t atMs=0,ms=0;
    for(unsigned i=0;i<300;++i) {
      const uint32_t p=periodOf(i==201?3300:i==40 || i==203?6000:3000);
      if(i==40 || i==203)misshapen(d,p);else turn(d,p);
      ms+=p/1000;if(i==201)atMs=ms;
    }
    turn(d,periodOf(1800));turn(d,periodOf(1600));turn(d,periodOf(1500));finish(d);
    assert(d.launches==1 && d.curve.stride==4 && near(d.singlePeakRpm,3300,15));
    agrees(d);
    unsigned at=0;for(unsigned i=1;i<d.curve.count;++i)if(d.curve.rpm[i]>d.curve.rpm[at])at=i;
    // At its own time, not that of the last turn folded in with it.
    if(!near(d.curve.ms[at],atMs,2))std::cout<<"the peak at "<<atMs<<" ms is drawn at "<<d.curve.ms[at]<<" ms\n";
    assert(near(d.curve.ms[at],atMs,2) && at && at+1<d.curve.count);
  }
  // A launch with nothing before its three confirming turns draws each of
  // them once, in order (a launch from the first strong turn drew them
  // twice, the line running back to the start).
  {
    D d=stick();
    const std::vector<float> rpms={3000,3200,3400,3600,3400,3200,2000,1900,1800};
    for(float rpm:rpms)turn(d,periodOf(rpm));finish(d);
    assert(d.launches==1);
    agrees(d);
    assert(d.curve.count==rpms.size()-1);
    for(unsigned i=0;i<d.curve.count;++i)assert(near(d.curve.rpm[i],rpms[i],rpms[i]*.03f));
  }
  std::cout<<"rpm curve tests passed\n";
}

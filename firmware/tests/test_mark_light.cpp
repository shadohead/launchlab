#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <iostream>
#include <random>
#include <vector>
#include "../LaunchLabMini/sensor_profile.h"

// The light a mark is read in, not the mark: the level shifting in the middle
// of a pull, and the dark part of each turn clipping at the ADC's top. Pulls
// are integrated from a speed profile, so the true fastest turn is known.
struct Mark {
  double low=650,contrast=1000,duty=.47,edge=.05,step=.8,noise=5;
  // 0 to 1 over one turn: a quick step to `step`, then a slow climb to the
  // full mark, as the gear's mark reads in the recordings.
  double at(double angle)const {
    const double a=angle-std::floor(angle);
    if(a>=duty+edge)return 0;
    if(a<edge)return step*a/edge;
    const double top=step+(1-step)*std::min(1.0,(a-edge)/(duty-edge));
    return a<duty?top:1-(a-duty)/edge;
  }
};
struct Key {double s,rpm;};
struct Bench {
  AnalogTachometer d;Mark mark;double angle=.6;std::mt19937 random;std::normal_distribution<double> gauss{0,1};
  explicit Bench(unsigned seed=1):random(seed){StickS3SensorProfile::configure(d);}
  void sample(double rpm,double shift) {
    angle+=rpm/60/AnalogTachometer::SAMPLE_HZ;
    const double v=mark.low+shift+mark.contrast*mark.at(angle)+mark.noise*gauss(random);
    d.feed(uint16_t(std::lround(std::min(4095.0,std::max(0.0,v)))));
  }
  void rest(double s,double shift=0){for(long i=0;i<long(s*AnalogTachometer::SAMPLE_HZ);++i)sample(0,shift);}
  // Returns the fastest whole turn, in rpm. shift(s): the level's move.
  template<class Shift> double pull(const std::vector<Key> &keys,Shift shift) {
    std::vector<double> turn;const long n=long(keys.back().s*AnalogTachometer::SAMPLE_HZ);size_t k=0;
    const double from=angle;
    for(long i=0;i<n;++i) {
      const double s=double(i)/AnalogTachometer::SAMPLE_HZ;
      while(k+2<keys.size() && keys[k+1].s<=s)++k;
      const double f=(s-keys[k].s)/(keys[k+1].s-keys[k].s);
      sample(keys[k].rpm+(keys[k+1].rpm-keys[k].rpm)*f,shift(s));turn.push_back(angle-from);
    }
    double best=0;size_t first=0;
    for(size_t i=0;i<turn.size();++i) {
      while(first<i && turn[i]-turn[first+1]>=1)++first;
      if(turn[i]-turn[first]>=1)best=std::max(best,60*(turn[i]-turn[first])*AnalogTachometer::SAMPLE_HZ/(i-first));
    }
    return best;
  }
};
// The string has one length, so a slower pull lasts longer.
static std::vector<Key> profile(double peak) {
  std::vector<Key> keys={{0,300},{.05,peak*.8},{.08,peak},{.11,peak*.98},{.16,peak*.5},{.18,0},{.2,0}};
  for(auto &key:keys)key.s*=5600/peak;
  return keys;
}

int main() {
  // The level falls as a mark arrives: its rising edge crosses late, on the
  // slow climb, and the turn after it reads short. The recorded pull this
  // follows ran at 5,600 rpm and published 7,454.
  double worst=0;unsigned pulls=0;
  for(double shift:{-420.0,-360.0,-300.0,-240.0,-120.0,120.0,240.0,360.0})for(double at=.06;at<.13;at+=.003) {
    Bench b;b.rest(1.2);
    const double truth=b.pull(profile(5600),[&](double s){return shift*std::min(1.0,std::max(0.0,(s-at)/.002));});
    b.rest(1.2,shift);
    assert(b.d.launches==1 && b.d.resultValid);
    worst=std::max(worst,b.d.singlePeakRpm/truth);++pulls;
    assert(b.d.singlePeakRpm>.93*truth);
  }
  std::printf("level shifts mid-pull: %u pulls, highest reading %.3f of the true fastest turn\n",pulls,worst);
  assert(worst<1.06);

  // The 3-turn average reads the same edges: the first rig run of 1.0.0 had
  // 6,021 for a 5,580 rpm pull. An average cannot beat the fastest turn in it,
  // so once an edge is found out it is held to that turn.
  worst=0;pulls=0;
  for(double shift:{-420.0,-360.0,-300.0,-240.0,-120.0,120.0,240.0,360.0})for(double at=.03;at<.13;at+=.003) {
    Bench b;b.d.singleTurnPeak=false;b.d.trackSingleTurnPeak=true;b.rest(1.2);
    const double truth=b.pull(profile(5600),[&](double s){return shift*std::min(1.0,std::max(0.0,(s-at)/.002));});
    b.rest(1.2,shift);
    assert(b.d.launches==1 && b.d.resultValid && b.d.resultRpm==b.d.sustainedPeakRpm);
    worst=std::max(worst,b.d.resultRpm/truth);++pulls;
    assert(b.d.resultRpm>.9*truth);
  }
  std::printf("the same with the 3-turn average: %u pulls, highest reading %.3f\n",pulls,worst);
  assert(worst<1.06);

  // A real one-turn surge moves both edges and both parts of its turn: it
  // still sets the peak, whatever the turns around it (the 1-turn method).
  {
    AnalogTachometer d;StickS3SensorProfile::configure(d);
    auto level=[&](unsigned us,int v){for(unsigned i=0;i<us/20;++i)d.feed(uint16_t(v));};
    auto turns=[&](unsigned us,unsigned n){for(unsigned i=0;i<n;++i){level(us*2/5,1640);level(us-us*2/5,640);}};
    level(1200000,640);turns(10000,10);turns(6000,1);turns(10000,8);level(1600000,640);
    assert(d.launches==1 && std::fabs(d.singlePeakRpm-10000)<20);
  }

  // The three turns that start a launch set the peak of most recorded pulls
  // (35 of 59), so they are held to the same edges. A steady 6,000 rpm pull with one
  // rising edge moved, from rest and after the gear's slow turns, read 6,742
  // to 7,059: its first and second turn were taken as they came.
  {
    float worst=0,least=1e9f;unsigned moved=0;
    for(int slow:{0,3})for(int high:{4200,4700,5500})for(int by:{-1500,-1100,1100,1500})for(int edge=0;edge<=6;++edge) {
      AnalogTachometer d;StickS3SensorProfile::configure(d);
      auto level=[&](int us,int v){for(int i=0;i<us/20;++i)d.feed(uint16_t(v));};
      level(1200000,640);
      for(int i=0;i<slow;++i){level(high*7,1640);level(70000-high*7,640);}
      // Rise k is at 10 ms x k, its fall `high` later; one rise is moved.
      auto rise=[&](int k){return k*10000+(k==edge?by:0);};
      if(rise(0)>0)level(rise(0),640);
      for(int k=0;k<9;++k){level(k*10000+high-rise(k),1640);level(rise(k+1)-k*10000-high,640);}
      level(1600000,640);
      assert(d.launches==1 && d.resultValid);
      if(!(std::fabs(d.singlePeakRpm-6000)<.04f*6000))std::printf("slow turns %d high %d rise %d moved %+d us: %.0f\n",slow,high,edge,by,d.singlePeakRpm);
      worst=std::max(worst,d.singlePeakRpm);least=std::min(least,d.singlePeakRpm);++moved;
    }
    std::printf("one rise moved in a steady 6,000 rpm pull: %u pulls read %.0f to %.0f\n",moved,least,worst);
    assert(worst<1.04f*6000 && least>.96f*6000);
  }
  // A real surge of one turn there keeps its reading: both its parts are
  // short. The three turns must be within 25%, so only a later one can be 6 ms.
  for(int slow:{0,3})for(int share:{42,47,55})for(int us:{6000,8600,9000})for(int at=us<8000?3:0;at<6;++at) {
    AnalogTachometer d;StickS3SensorProfile::configure(d);
    auto level=[&](int length,int v){for(int i=0;i<length/20;++i)d.feed(uint16_t(v));};
    auto turn=[&](int length){const int high=length*share/100/20*20;level(high,1640);level(length-high,640);};
    level(1200000,640);
    for(int i=0;i<slow;++i)turn(70000);
    for(int k=0;k<9;++k)turn(k==at?us:10000);
    level(1600000,640);
    assert(d.launches==1);
    // The smoothed first mark from rest crosses a lower threshold: 0.4 ms.
    if(!(60e6f/d.singlePeakRpm<us+450 && 60e6f/d.singlePeakRpm>us-50))std::printf("surge of %d us as turn %d after %d slow turns, high %d%%: %.0f\n",us,at,slow,share,d.singlePeakRpm);
    assert(60e6f/d.singlePeakRpm<us+450 && 60e6f/d.singlePeakRpm>us-50);
  }

  // The dark part of every turn clips at 4,095, as on a unit whose shaft
  // returns little light. The clipped part has no jitter; the noise band must
  // still come from the part that has, or its noise reads as marks. Leaving a
  // clipped rest costs at most the first turn, while the band is measured.
  std::mt19937 random(7);auto pick=[&](double a,double b){return std::uniform_real_distribution<double>(a,b)(random);};
  unsigned clipped=0,missed=0,wrong=0,extra=0;
  for(unsigned n=0;n<40;++n) {
    Bench b(n+1);b.mark.contrast=pick(500,1300);b.mark.duty=pick(.35,.58);b.mark.step=pick(.8,1);b.mark.edge=pick(.02,.06);
    b.mark.noise=pick(6,12);b.mark.low=4095+pick(20,300)-b.mark.contrast*b.mark.step;b.angle=pick(0,1);
    b.rest(1.3);
    for(unsigned p=0;p<3;++p) {
      const uint32_t before=b.d.launches;
      const double truth=b.pull(profile(pick(2500,9000)),[](double){return 0.0;});
      b.rest(1.3);++clipped;
      if(b.d.launches==before)++missed;
      else {
        extra+=b.d.launches-before-1;
        const double ratio=b.d.singlePeakRpm/truth;if(ratio<.95 || ratio>1.03)++wrong;
      }
    }
  }
  std::printf("dark part clipped: %u pulls, %u missed, %u counted twice, %u misread\n",clipped,missed,extra,wrong);
  assert(!missed && !extra && !wrong);
  // A shaft resting clipped settles to the smallest band, as before.
  Bench rest;rest.mark.low=4200;rest.mark.contrast=0;rest.rest(1.5);assert(rest.d.noiseBand==3 && !rest.d.launches);
  std::cout<<"PASS: light level shifts and clipped marks neither lose, double nor misread a pull\n";
}

// Battles at a busy table (docs/FIRMWARE_BATTLES.md): three to six sticks
// launched on one countdown, on a radio that behaves like one. Each stick has
// its own clock, its own loop with late passes, an advertisement it shares
// with the phone's, a scan that listens half the time, and frames that fade,
// jitter and get lost. Sticks of this firmware play each other and sticks of
// the released 0.21.0-0.22.2 (fixtures/battle_0222, one protocol).
//
// What must hold: a battle has two sides. A stick that shows a rival is that
// rival's rival, with the same two launches, so no result is entered against
// a stick that is playing somebody else.
#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <iostream>
#include <memory>
#include <random>
#include <vector>
#include "battle_air.h"
#include "battle_session.h"
#include "fixtures/battle_0222/battle_session.h"

// How 0.21.0-0.22.2 share the air: battle_radio.h there. battle_air.h is this firmware's.
namespace Air0222 {
constexpr bool ownTurn(uint32_t now){return (now/200)%2==1;}
static constexpr uint16_t DETECT_ITVL=160,DETECT_WINDOW=80,LISTEN_ITVL=640,LISTEN_WINDOW=64;
}
// One stick, whichever firmware it runs.
struct Stick {
  virtual bool ownTurn(uint32_t now)=0;
  virtual bool keepsStrongest()const{return false;}  // of a launch's frames waiting for the loop: since 1.0.0
  virtual bool listening(int scan,double phase)=0;  // at this moment, `phase` ms after its scan began
  uint32_t id=0,boot=0;
  virtual ~Stick()=default;
  virtual void launch(uint32_t now,uint32_t startedAt,uint16_t rpm,uint16_t tag)=0;
  virtual void heard(uint32_t at,const uint8_t *bytes,size_t n,int rssi)=0;
  virtual void tick(uint32_t now)=0;
  virtual bool beacon(uint32_t now)=0;
  virtual int scan(uint32_t now)=0;            // 0 off, 1 half the time, 2 a tenth
  virtual size_t frame(uint32_t now,bool name,uint8_t *out)=0;
  virtual uint32_t rival()=0;                  // 0 for none
  virtual bool tags(uint16_t &mine,uint16_t &theirs)=0;
  virtual unsigned duels()=0;                  // over every rival it holds
  virtual unsigned rivals()=0;
  virtual bool enter(uint32_t now,bool won)=0;  // two presses on the card; false when it is not up
  virtual void change(uint32_t now)=0;           // B on the result card
  virtual int result(uint32_t against)=0;      // 0 none, 1 won, 2 lost, 3 void
};
#define STICK(NAME,NS,AIR) \
struct NAME:Stick { \
  NS::Session session;NS::Book book; \
  explicit NAME(uint32_t ident){id=ident;session.begin(ident);} \
  void launch(uint32_t now,uint32_t startedAt,uint16_t rpm,uint16_t tag)override{session.launch(now,startedAt,rpm,tag,book);} \
  void heard(uint32_t at,const uint8_t *bytes,size_t n,int rssi)override { \
    NS::LaunchFrame f;NS::NameFrame who; \
    if(f.decode(bytes,n))session.heard(at,f,rssi,book);else if(who.decode(bytes,n))session.heard(who,book);else assert(false); \
  } \
  bool ownTurn(uint32_t now)override{return AIR::ownTurn(now);} \
  bool listening(int scan,double phase)override { \
    const double every=(scan==1?AIR::DETECT_ITVL:AIR::LISTEN_ITVL)*.625,window=(scan==1?AIR::DETECT_WINDOW:AIR::LISTEN_WINDOW)*.625; \
    return std::fmod(phase,every)<window; \
  } \
  void tick(uint32_t now)override{session.tick(now);session.take();} \
  bool beacon(uint32_t now)override{return session.beacon(now);} \
  int scan(uint32_t now)override{return int(session.scan(now));} \
  size_t frame(uint32_t now,bool name,uint8_t *out)override { \
    if(name){NS::NameFrame who;who.id=id;snprintf(who.name,sizeof(who.name),"S%u",unsigned(id&0xff));return who.encode(out);} \
    session.frame(now,book).encode(out);return NS::LAUNCH_BYTES; \
  } \
  uint32_t rival()override{return session.rivalId();} \
  bool tags(uint16_t &mine,uint16_t &theirs)override { \
    const auto *r=session.rival(book);if(!r)return false;mine=r->myTag;theirs=r->theirTag;return true; \
  } \
  unsigned duels()override{unsigned n=0;for(unsigned i=0;i<book.count();++i)n+=book.recent(i)->duels;return n;} \
  unsigned rivals()override{return book.count();} \
  bool enter(uint32_t now,bool won)override { \
    if(session.view()!=NS::Session::View::Versus)return false; \
    session.press(now,won?NS::Button::A:NS::Button::B,book);session.press(now+300,NS::Button::A,book);return true; \
  } \
  void change(uint32_t now)override{session.press(now,NS::Button::B,book);} \
  int result(uint32_t against)override{const auto *r=book.find(against);return r?int(r->claim.outcome):0;} \
}
STICK(SessionStick,Battle,Battle::Air);
struct NewStick:SessionStick {using SessionStick::SessionStick;bool keepsStrongest()const override{return true;}};
STICK(OldStick,Battle0222,Air0222);

// The air and the loops, in 5 ms steps.
struct Table {
  static constexpr uint32_t STEP=5;
  struct Side {
    std::unique_ptr<Stick> stick;
    uint32_t loopAt=0,adAt=0,builtAt=0,builds=0,scanPhase=0;
    uint8_t bytes[Battle::MAX_FRAME]={};size_t length=0;
    // battle_radio.h's queue: the newest frame of each kind from each stick.
    struct Waiting {uint8_t bytes[Battle::MAX_FRAME];size_t length;int rssi;uint32_t at;};
    std::vector<Waiting> queue;
  };
  std::mt19937 rng;
  std::vector<Side> sides;
  std::vector<std::vector<double>> level;  // mean dBm, as [tx][rx]
  double loss=0.15;
  uint32_t t=0;
  explicit Table(uint32_t seed):rng(seed){}
  // Made here from the standard's fixed generator: the library's own
  // distributions differ between compilers, and this must run the same everywhere.
  double uniform(double a,double b){return a+(b-a)*(double(uint32_t(rng()))/4294967296.0);}
  double normal(double sigma){double sum=-6;for(unsigned i=0;i<12;++i)sum+=uniform(0,1);return sum*sigma;}
  void add(bool released) {
    const uint32_t id=0x10000000u+uint32_t(sides.size()+1)*0x01010101u;
    Side s;
    if(released)s.stick=std::make_unique<OldStick>(id);else s.stick=std::make_unique<NewStick>(id);
    s.stick->boot=uint32_t(rng());s.scanPhase=uint32_t(uniform(0,1000));
    sides.push_back(std::move(s));
    level.assign(sides.size(),std::vector<double>(sides.size(),-43));
  }
  void link(unsigned a,unsigned b,double dbm){level[a][b]=dbm+uniform(-1.5,1.5);level[b][a]=dbm+uniform(-1.5,1.5);}
  uint32_t clock(const Side &s)const{return t+s.stick->boot;}
  void step() {
    t+=STEP;
    for(Side &s:sides) {
      // A loop pass every 5 to 10 ms, 35 ms when it draws, now and then far later.
      if(int32_t(t-s.loopAt)<0)continue;
      const double r=uniform(0,1);s.loopAt=t+uint32_t(r<.85?uniform(5,10):r<.995?35:uniform(100,320));
      const uint32_t now=clock(s);
      auto waiting=std::move(s.queue);s.queue.clear();
      for(const auto &w:waiting)s.stick->heard(w.at,w.bytes,w.length,w.rssi);
      s.stick->tick(now);
      if(!s.stick->beacon(now)){s.length=0;s.builds=0;continue;}
      if(!s.length || now-s.builtAt>=Battle::Air::REFRESH_MS){s.length=s.stick->frame(now,s.builds%Battle::Air::NAME_EVERY==Battle::Air::NAME_EVERY-1,s.bytes);s.builtAt=now;++s.builds;}
    }
    for(unsigned i=0;i<sides.size();++i) {
      Side &tx=sides[i];
      const uint32_t now=clock(tx);
      // Told every 30 ms and up to 10 more, in the frame's turns.
      if(!tx.length || !tx.stick->beacon(now) || int32_t(t-tx.adAt)<0)continue;
      tx.adAt=t+30+uint32_t(uniform(0,10));
      if(tx.stick->ownTurn(now))continue;
      for(unsigned k=0;k<sides.size();++k) {
        Side &rx=sides[k];
        if(k==i)continue;
        const int scan=rx.stick->scan(clock(rx));
        if(!scan || uniform(0,1)<loss)continue;
        if(!rx.stick->listening(scan,double(t+rx.scanPhase)))continue;
        double rssi=level[i][k]+normal(1.5)-(uniform(0,1)<.15?uniform(5,35):0);
        const uint32_t at=clock(rx);
        Side::Waiting *slot=nullptr;
        for(auto &w:rx.queue)if(w.bytes[1]==tx.bytes[1] && !std::memcmp(w.bytes+2,tx.bytes+2,4))slot=&w;
        if(slot && rx.stick->keepsStrongest())rssi=Battle::standingRssi(slot->bytes,slot->length,slot->rssi,tx.bytes,tx.length,int(std::lround(rssi)));
        if(!slot && rx.queue.size()<8){rx.queue.emplace_back();slot=&rx.queue.back();}
        if(!slot)continue;
        std::memcpy(slot->bytes,tx.bytes,tx.length);slot->length=tx.length;slot->rssi=int(std::lround(rssi));slot->at=at;
      }
    }
  }
  void run(uint32_t ms){for(uint32_t end=t+ms;int32_t(t-end)<0;)step();}
  void launch(unsigned i,uint32_t began,uint16_t rpm) {
    Side &s=sides[i];const uint32_t now=clock(s);
    s.stick->launch(now,now-(t-began),rpm,uint16_t(rng()|1));
  }
  Side *find(uint32_t id){for(Side &s:sides)if(s.stick->id==id)return &s;return nullptr;}
  // A battle with one side: the stick shows a rival that is not showing it.
  bool oneSided(Side &s) {
    if(!s.stick->rival())return false;
    Side *other=find(s.stick->rival());
    uint16_t mine=0,theirs=0,otherMine=0,otherTheirs=0;
    if(!other || other->stick->rival()!=s.stick->id)return true;
    return !s.stick->tags(mine,theirs) || !other->stick->tags(otherMine,otherTheirs) || mine!=otherTheirs || theirs!=otherMine;
  }
};
struct Tally {unsigned rounds=0,sticks=0,paired=0,oneSided=0,oneSidedNew=0,astray=0,strays=0;double matchMs=0;};
// `rounds` launches on a countdown: each stick's pull begins within `spread` ms.
static Tally play(unsigned rounds,unsigned count,uint32_t spread,const std::function<bool(unsigned)> &released,const std::function<void(Table &)> &place,
    const std::function<int(unsigned)> &opponent,uint32_t seed) {
  Tally out;
  for(unsigned round=0;round<rounds;++round) {
    Table table(seed+round);
    for(unsigned i=0;i<count;++i)table.add(released(i));
    place(table);
    std::vector<uint32_t> began(count),accepted(count),matched(count);std::vector<bool> done(count);
    for(unsigned i=0;i<count;++i){began[i]=1000+uint32_t(table.uniform(0,spread));accepted[i]=began[i]+uint32_t(table.uniform(500,1100));}
    while(table.t<13500) {
      table.step();
      for(unsigned i=0;i<count;++i)if(!done[i] && table.t>=accepted[i]) {
        done[i]=true;table.launch(i,began[i],uint16_t(5000+100*i));
      }
      for(unsigned i=0;i<count;++i)if(!matched[i] && table.sides[i].stick->rival())matched[i]=table.t;
    }
    ++out.rounds;out.sticks+=count;
    for(unsigned i=0;i<count;++i) {
      auto &s=table.sides[i];
      out.paired+=s.stick->rival()!=0;out.oneSided+=table.oneSided(s);out.oneSidedNew+=!released(i) && table.oneSided(s);
      if(s.stick->rival())out.matchMs+=matched[i]-began[i];
      if(opponent(i)>=0)out.astray+=s.stick->rival() && s.stick->rival()!=table.sides[unsigned(opponent(i))].stick->id;
      // A battle in the record that is not on screen: one that never was.
      out.strays+=s.stick->duels()!=(s.stick->rival()?1u:0u) || s.stick->rivals()!=(s.stick->rival()?1u:0u);
    }
  }
  return out;
}
static void show(const char *what,const Tally &t) {
  std::printf("  %-44s %4u rounds, %4u sticks: %4u in a battle, %3u one-sided (%u here), %3u with the wrong stick, %3u stray records, %.0f ms after the pull\n",what,t.rounds,t.sticks,t.paired,t.oneSided,t.oneSidedNew,t.astray,t.strays,t.paired?t.matchMs/t.paired:0);
}

// A result entered on a battle gone quiet, where the other stick listens a
// small part of the time: how often it arrives while it is told, and when.
static void quiet(bool enters,bool hears,unsigned rounds,unsigned &lost,uint32_t &worst) {
  lost=0;worst=0;
  for(unsigned seed=1;seed<=rounds;++seed) {
    Table t(9000+seed);t.add(enters);t.add(hears);t.link(0,1,-43);
    t.run(1000);t.launch(0,400,6000);t.launch(1,500,6100);t.run(12000+uint32_t(t.uniform(0,1000)));
    Stick &a=*t.sides[0].stick,&b=*t.sides[1].stick;
    assert(a.rival()==b.id && b.rival()==a.id && !a.beacon(t.clock(t.sides[0])) && b.scan(t.clock(t.sides[1]))==2);
    assert(a.enter(t.clock(t.sides[0]),true));
    const uint32_t entered=t.t;
    while(!b.result(a.id) && t.t-entered<15000)t.step();
    if(!b.result(a.id))++lost;else worst=std::max(worst,t.t-entered);
  }
}
// Two sticks, a battle, and everything that can be entered: whichever firmware
// each runs, both hold the same result after it.
static void exchange(bool releasedA,bool releasedB,uint32_t seed) {
  Table t(seed);t.add(releasedA);t.add(releasedB);t.link(0,1,-43);
  Stick &a=*t.sides[0].stick,&b=*t.sides[1].stick;
  const auto now=[&](unsigned i){return t.clock(t.sides[i]);};
  const auto agree=[&](int mine){return a.result(b.id)==mine && b.result(a.id)==(mine==1?2:mine==2?1:mine);};
  t.run(1000);t.launch(0,400,6000);t.launch(1,500,6100);t.run(7000);
  const auto settle=[&]{t.run(14000);};  // a result is told for 15 s
  assert(a.rival()==b.id && b.rival()==a.id && !t.oneSided(t.sides[0]) && a.duels()==1 && b.duels()==1);
  // Either enters it, the other corrects it.
  assert(a.enter(now(0),true));settle();assert(agree(1));
  b.change(now(1));assert(b.enter(now(1),true));settle();assert(agree(2));
  // Taken back (this firmware's picker offers it): a released stick shows it open again, and either can enter it.
  for(unsigned i:{0u,1u}) {
    Stick &one=i?b:a,&other=i?a:b;
    if(auto *stick=dynamic_cast<NewStick *>(&one)) {
      if(!stick->book.find(other.id)->claim.scored())continue;
      stick->change(now(i));stick->session.press(now(i),Battle::Button::A,stick->book);
      for(unsigned k=0;k<4;++k)stick->session.press(now(i),Battle::Button::B,stick->book);
      stick->session.press(now(i),Battle::Button::A,stick->book);
      settle();assert(agree(0));
      other.change(now(!i));assert(other.enter(now(!i),true));settle();assert(agree(i?1:2));
    }
  }
  // Both enter their own win at once: no result on either, until one gives way.
  t.run(65000);
  const uint32_t began=t.t;t.run(800);t.launch(0,began,6000);t.launch(1,began+100,6100);t.run(7000);
  assert(a.rival()==b.id && b.rival()==a.id && a.duels()==2 && b.duels()==2 && agree(0));
  assert(a.enter(now(0),true) && b.enter(now(1),true));settle();assert(agree(3));
  a.change(now(0));assert(a.enter(now(0),false));settle();assert(agree(2));
}

int main(int argc,char **argv) {
  const unsigned rounds=argc>1?unsigned(std::atoi(argv[1])):60;
  for(bool enters:{true,false})for(bool hears:{true,false}) {
    unsigned lost;uint32_t worst;quiet(enters,hears,rounds*2,lost,worst);
    std::printf("  a result entered on %s, heard by %s: %u of %u never arrived, the slowest after %.1f s\n",enters?"0.22.2":"this firmware",hears?"0.22.2":"this firmware",lost,rounds*2,worst/1000.0);
    // Between two released sticks many are lost: their turns and their listening keep step.
    if(enters && hears)assert(lost*4>rounds*2);else assert(!lost && worst<=9000);
  }
  for(uint32_t seed=1;seed<=12;++seed)for(bool a:{false,true})for(bool b:{false,true})if(!a || !b)exchange(a,b,seed);
  const auto nobody=[](unsigned){return -1;};
  const auto pairs=[](unsigned i){return int(i^1);};
  const auto huddle=[](Table &t){for(unsigned a=0;a<t.sides.size();++a)for(unsigned b=a+1;b<t.sides.size();++b)t.link(a,b,-43);};
  // Stadiums side by side, the neighbours 5 dB weaker: near enough to be heard.
  const auto stadiums=[](Table &t){for(unsigned a=0;a<t.sides.size();++a)for(unsigned b=a+1;b<t.sides.size();++b)t.link(a,b,(a/2==b/2)?-43:-48);};
  struct {const char *what;unsigned count;uint32_t spread;std::function<void(Table &)> place;std::function<int(unsigned)> opponent;} tables[]={
    {"two sticks",2,400,huddle,pairs},{"three at one stadium",3,300,huddle,nobody},{"four at one stadium",4,300,huddle,nobody},
    {"two stadiums side by side",4,300,stadiums,pairs},{"three stadiums side by side",6,500,stadiums,pairs}};
  for(const auto &table:tables) {
    const auto run=[&](const char *mix,std::function<bool(unsigned)> released) {
      const Tally t=play(rounds,table.count,table.spread,released,table.place,table.opponent,7000);
      char name[80];snprintf(name,sizeof(name),"%s, %s",table.what,mix);show(name,t);return t;
    };
    const Tally old=run("0.21.0-0.22.2",[](unsigned){return true;});
    const Tally now=run("this firmware",[](unsigned){return false;});
    const Tally mixed=run("one of each",[](unsigned i){return i%2==1;});
    assert(!now.oneSided && !now.strays && !mixed.strays);
    // Beside released sticks a battle still has both sides wherever this firmware is one of them.
    assert(!mixed.oneSidedNew && mixed.oneSided<=2*old.oneSided);
    // Nobody is left out who has somebody left to play.
    assert(now.paired==now.rounds*(table.count/2*2) && (table.count>2 || (mixed.paired==mixed.sticks && old.paired==old.sticks)));
    // The one across the stadium, not a neighbour.
    assert(now.astray*2<=old.astray && (table.count!=4 || now.astray*20<=now.sticks));
    // Two sticks alone find each other as soon as they did.
    if(table.count==2)assert(now.matchMs/now.paired<=old.matchMs/old.paired+50);
    if(table.count>2)assert(old.oneSided);  // what the released sticks did here: the simulation shows it
  }
  std::cout<<"PASS: two to six sticks on one countdown, with this firmware and beside 0.21.0-0.22.2: every battle on this firmware has both its sides, and either firmware takes the other's results\n";
}

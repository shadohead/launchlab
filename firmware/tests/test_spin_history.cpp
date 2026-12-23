// Analysis's past spins: what a stored recording says, the archive read a
// little at a time, which spins Compare sets against each other, and when it
// calls one longer. The screens are in test_spin_history_ui.cpp, the sketch's
// own part in check_spin_history_pipeline.py.
#include "fakes/nor_flash.h"
#include "spin_history_view.h"
#include "../tools/ui_render/spin_fixture.h"
#include <cassert>
#include <iostream>
#include <memory>
#include <random>
using namespace SpinHistory;
using SpinFixture::packet;
using SpinFixture::Made;
using Kind=Verdict::Kind;
static bool near(float a,float b,float within){return std::fabs(a-b)<=within;}

static void decoding() {
  LevelCrossing level;
  // The whole curve, its times and its launch come back from the packet that
  // 0.21.0 to 0.22.2 write (LLCA), and from the two formats before it.
  Made made;made.scale=1;made.launchRpm=8200;made.end=1;
  const float at=SpinFixture::crossing(made),hold=made.seconds-at;
  for(char version:{'A','9','8'}) {
    auto bytes=packet(made,version);
    Spin s;assert(decode(bytes.data(),bytes.size(),s,level));
    assert(s.launchRpm==8200 && s.durationMs==uint32_t(made.seconds*1000) && s.end==End::Manual);
    assert(near(s.levelAt,at,.3f));
    s.state=State::Ready;assert(s.comparable() && near(s.hold(),hold,.3f));
    // Its curve falls, and passes the level where the figure says.
    const float slice=s.seconds()/POINTS;
    const unsigned i=unsigned(at/slice);assert(near(s.rpm[i],LEVEL_RPM,250));
    assert(s.rpm[2]>s.rpm[POINTS/3] && s.rpm[POINTS/3]>0 && !s.rpm[POINTS-1]);
  }
  // Readings a second off, at half and at double the speed, do not move it.
  Made noisy=made;noisy.jitter=60;noisy.wrong=6;
  auto bytes=packet(noisy);Spin s;assert(decode(bytes.data(),bytes.size(),s,level) && near(s.levelAt,at,.6f));
  // A room's steady hum, heard for minutes once the Bey is lost, is neither on
  // the curve nor in the figure, below the level or right beside it.
  for(float hum:{2450.f,3600.f,4300.f}) {
    Made room=made;room.hum=hum;room.heardFloor=std::max(2200.f,hum);room.seconds=170;bytes=packet(room);
    assert(decode(bytes.data(),bytes.size(),s,level) && near(s.levelAt,at,.4f));
    unsigned heard=0;for(unsigned p=0;p<POINTS;++p)if(s.rpm[p]){++heard;assert(near(s.rpm[p],SpinFixture::speed(room,s.at(p)),.14f*s.rpm[p]));}
    assert(heard>5 && !s.rpm[POINTS-1]);
  }
  // The hum alone, or the Bey followed at half its speed, gives no figure.
  Made humOnly=made;humOnly.hum=5000;humOnly.heardFloor=1e6f;bytes=packet(humOnly);assert(decode(bytes.data(),bytes.size(),s,level) && std::isnan(s.levelAt));
  Made half=made;half.launchRpm=11000;half.half=true;bytes=packet(half);assert(decode(bytes.data(),bytes.size(),s,level) && std::isnan(s.levelAt));
  // What the live filter refused is not on the curve and not in the figure.
  Made refused=made;refused.refuseAll=true;bytes=packet(refused);
  assert(decode(bytes.data(),bytes.size(),s,level) && std::isnan(s.levelAt) && !*std::max_element(s.rpm,s.rpm+POINTS));
  // No microphone at all: the time and the launch are still there.
  Made silent=made;silent.heard=false;bytes=packet(silent);
  assert(decode(bytes.data(),bytes.size(),s,level) && near(s.seconds(),made.seconds,.001f) && std::isnan(s.levelAt));
  s.state=State::Ready;assert(!s.comparable());
  // Heard only above the level, or only below it: no guess at the rest.
  Made early=made;early.heardUntil=at-4;bytes=packet(early);assert(decode(bytes.data(),bytes.size(),s,level) && std::isnan(s.levelAt));
  Made late=made;late.heardFrom=at+4;bytes=packet(late);assert(decode(bytes.data(),bytes.size(),s,level) && std::isnan(s.levelAt));
  // A launch too weak to pass the level.
  Made weak=made;weak.launchRpm=4900;bytes=packet(weak);assert(decode(bytes.data(),bytes.size(),s,level) && std::isnan(s.levelAt));
  // A gap over the level itself is bridged by both sides of it.
  Made gap=made;gap.gapFrom=at-3;gap.gapTo=at+3;bytes=packet(gap);assert(decode(bytes.data(),bytes.size(),s,level) && near(s.levelAt,at,.5f));

  // Five minutes and an interruption never have a time after 5K, wherever they crossed.
  for(unsigned end:{0u,2u}) {
    Made cut=made;cut.end=end;bytes=packet(cut);
    assert(decode(bytes.data(),bytes.size(),s,level) && s.levelAt>0);
    s.state=State::Ready;assert(std::isnan(s.hold()) && !s.comparable());
  }
  // Whole but wrong: refused, and never read past the end.
  auto good=packet(made);
  auto broken=[&](unsigned at,uint32_t value) {
    auto b=good;FlashLayout::put32(b.data()+at,value);
    // On the heap at its exact size, so AddressSanitizer sees one byte more.
    std::unique_ptr<uint8_t[]> exact(new uint8_t[b.size()]);std::copy(b.begin(),b.end(),exact.get());
    return !decode(exact.get(),b.size(),s,level);
  };
  assert(broken(0,0x37434c4c) && broken(0,0) && broken(8,0) && broken(8,0x7fc00000) && broken(12,0) && broken(12,LIMIT_MS+1));
  assert(broken(16,3) && broken(20,Decay::MAX_SAMPLES+1) && broken(20,Decay::MAX_SAMPLES));
  assert(broken(Calibration::RAW_HEADER,0xffffffff));
  for(size_t n=0;n<good.size();n+=7) {
    std::unique_ptr<uint8_t[]> exact(new uint8_t[n+1]);std::copy(good.begin(),good.begin()+n,exact.get());
    decode(exact.get(),n,s,level);
  }
  std::mt19937 random(5);
  for(unsigned i=0;i<4000;++i) {
    auto b=good;for(unsigned k=0;k<4;++k)b[Calibration::RAW_HEADER+random()%(b.size()-Calibration::RAW_HEADER)]=uint8_t(random());
    std::unique_ptr<uint8_t[]> exact(new uint8_t[b.size()]);std::copy(b.begin(),b.end(),exact.get());
    decode(exact.get(),b.size(),s,level);
  }
}

// Counts what each pass reads.
struct SlowFlash:NorFlash {
  unsigned read_=0,largest=0;
  bool read(uint32_t at,void *out,size_t n){read_+=unsigned(n);largest=std::max(largest,unsigned(n));return NorFlash::read(at,out,n);}
};
struct Rig {
  SlowFlash flash;std::unique_ptr<Store> store{new Store};
  std::vector<std::vector<uint8_t>> ram;
  Rig() {
    auto layout=FlashLayout::historyLayout(1);FlashLayout::Superblock::Image image;layout.encode(image);
    flash.write(0,image.data(),image.size());
  }
  void save(const Made &m){auto b=packet(m);assert(Calibration::Archive::append(flash,b.data(),b.size()));}
  void list(){store->refresh(flash,[&](auto &&add){for(auto &b:ram)add(0,b.data(),b.size());});}
  unsigned readAll(unsigned first=0) {
    unsigned passes=0;
    for(;passes<100000;++passes) {
      flash.read_=flash.largest=0;store->step(flash,first);
      assert(flash.read_<=Store::STEP_BYTES && flash.largest<=Store::CHUNK);
      if(!flash.read_ && ![&]{for(unsigned i=0;i<store->count();++i)if(store->waiting(i))return true;return false;}())break;
    }
    return passes;
  }
};
static Made spin(float seconds,float scale=1){Made m;m.seconds=seconds;m.scale=scale;m.launchRpm=8000+seconds;return m;}

static unsigned lasted(const Rig &r,unsigned i){assert(r.store->spin(i).durationMs%1000==0);return r.store->spin(i).durationMs/1000;}

// HIL spins' two tones (scenarios.py), which fall evenly and not as a Bey
// does: the times after 5K that scenario expects are the ones found here.
static void rigTones() {
  static uint16_t slots[MicTrace::ANALYSIS_READINGS],raw[MicTrace::ANALYSIS_READINGS];
  static uint8_t recovery[(MicTrace::ANALYSIS_READINGS+7)/8],pitch[MicTrace::ANALYSIS_READINGS];
  auto level=std::make_unique<LevelCrossing>();
  const struct {float fall;unsigned lasts;float hold;} tones[]={{2.5f,31,17.8f},{3,21,10.1f}};
  for(const auto &tone:tones) {
    MicTrace::Trace trace(slots,MicTrace::ANALYSIS_READINGS,raw,recovery,pitch);trace.begin(SpinFixture::LAUNCH,7500);
    for(unsigned t=5;t<(tone.lasts-1)*10;++t) {
      MicTrace::Step s;s.launch=SpinFixture::LAUNCH;s.index=uint16_t(MicTrace::slot(float(t)*.1f));s.frame=true;s.reason=MicRpm::Reason::Tracking;
      s.rpm=s.rawRpm=(118-tone.fall*float(t)*.1f)*60;trace.add(s);
    }
    const auto bytes=SpinFixture::pack(trace,7500,tone.lasts*1000,1);Spin s;
    s.state=State::Ready;
    assert(decode(bytes.data(),bytes.size(),s,*level) && near(s.hold(),tone.hold,.15f));
  }
}

static void archive() {
  Rig r;
  // Nothing recorded yet, and an archive that cannot be read: not the same.
  r.list();assert(!r.store->count() && r.store->readable() && !r.store->step(r.flash));
  {SlowFlash blank;Store &s=*r.store;s.refresh(blank,[](auto &&){});assert(!s.count() && !s.readable());}
  r.list();assert(r.store->readable());
  // One spin, from flash in small reads.
  r.save(spin(70));r.list();assert(r.store->count()==1 && r.store->waiting(0) && r.store->spin(0).sequence==1);
  const unsigned passes=r.readAll();assert(passes>=2 && r.store->spin(0).state==State::Ready && lasted(r,0)==70);
  // The one just stopped is there before it is saved, with the number it will get.
  r.ram.push_back(packet(spin(80)));r.list();
  assert(r.store->count()==2 && r.store->spin(0).sequence==2 && lasted(r,0)==80 && lasted(r,1)==70);
  // Saved: the same spin, not read again.
  r.save(spin(80));r.ram.clear();r.list();
  assert(r.store->count()==2 && !r.store->waiting(0) && r.store->spin(0).sequence==2 && lasted(r,0)==80);
  // A save whose last check failed is in flash and still waits in RAM to be
  // tried again: one spin, not two to compare with each other.
  r.save(spin(81));r.ram.push_back(packet(spin(81)));r.list();
  assert(r.store->count()==3 && r.store->spin(0).sequence==3 && lasted(r,0)==81 && r.store->spin(1).sequence==2);
  // Nor is it two when the flash refuses the look at it once.
  {Calibration::Archive::Index at;assert(Calibration::Archive::scan(r.flash,at));const auto &e=at.entries[at.count-1];
   r.flash.failReadAt=e.offset+Calibration::Archive::HEADER_BYTES+uint32_t(e.size)-4;r.list();
   if(r.store->count()!=3)std::cerr<<"one refused read: 3 spins, "<<r.store->count()<<" rows\n";
   assert(r.flash.failReadAt==UINT32_MAX && r.store->count()==3 && r.store->spin(0).sequence==3);}
  // Another spin of the same length is its own.
  r.ram.push_back(packet(spin(81,1.1f)));r.list();
  assert(r.store->count()==4 && r.store->spin(0).sequence==4 && r.store->spin(1).sequence==3);
  r.ram.clear();r.list();assert(r.store->count()==3);
  // The archive keeps 33 slots and 32 spins; the list shows the newest 32, newest first.
  for(unsigned i=4;i<=40;++i)r.save(spin(60+i));
  r.list();assert(r.store->count()==KEEP);
  r.readAll();
  for(unsigned i=0;i<KEEP;++i)assert(r.store->spin(i).sequence==40-i && r.store->spin(i).state==State::Ready && lasted(r,i)==100-i);
  // A 41st in RAM takes the oldest one's place, and the others stay read.
  r.ram.push_back(packet(spin(50)));r.list();
  assert(r.store->count()==KEEP && lasted(r,0)==50 && r.store->spin(0).sequence==41 && r.store->spin(KEEP-1).sequence==10);
  for(unsigned i=0;i<KEEP;++i)assert(!r.store->waiting(i));
  r.ram.clear();r.list();assert(r.store->spin(0).sequence==40 && r.store->spin(KEEP-1).sequence==9 && r.store->waiting(KEEP-1));

  // A spoiled record is one unreadable row; the rest are read on.
  Calibration::Archive::Index index;assert(Calibration::Archive::scan(r.flash,index));
  const auto bad=index.entries[index.count-2];
  r.flash.bytes[bad.offset+Calibration::Archive::HEADER_BYTES+400]^=0x10;
  r.store.reset(new Store);r.list();r.readAll();
  for(unsigned i=0;i<KEEP;++i)assert(r.store->spin(i).state==(i==1?State::Unreadable:State::Ready));
  assert(!r.store->spin(1).comparable() && !choose(*r.store,0,1,1).loading && choose(*r.store,0,1,1).right[0]==2);
  // A read the flash refuses once is tried again; one it keeps refusing is the same, until the list is taken again.
  r.store.reset(new Store);r.list();r.flash.failReads=1;r.readAll();
  if(r.store->spin(0).state!=State::Ready)std::cerr<<"one refused read: the newest spin stays unreadable\n";
  assert(r.store->spin(0).state==State::Ready);
  r.store.reset(new Store);r.list();r.flash.failReads=3;assert(!r.store->step(r.flash) && !r.store->step(r.flash) && r.store->step(r.flash) && r.store->spin(0).state==State::Unreadable);
  r.list();assert(r.store->waiting(0));r.readAll();assert(r.store->spin(0).state==State::Ready);
  // The page's own spins come first, wherever it is.
  r.store.reset(new Store);r.list();while(!r.store->step(r.flash,14)){}
  assert(!r.store->waiting(14) && r.store->waiting(0) && r.store->waiting(13));
  while(!r.store->step(r.flash,14)){}assert(!r.store->waiting(15));
  // A save between two reads: the list is taken again and the read starts over.
  r.store.reset(new Store);r.list();r.store->step(r.flash,31);r.save(spin(33));r.list();r.readAll();
  assert(lasted(r,0)==33);for(unsigned i=0;i<KEEP;++i)assert(r.store->spin(i).state==(i==2?State::Unreadable:State::Ready));
}

// A store of spins with the given times after 5K, oldest first; 0 is an interrupted one.
static void holds(Rig &r,std::initializer_list<float> list) {
  for(float hold:list) {
    Made m;m.launchRpm=8000;m.seconds=SpinFixture::crossing(m)+(hold?hold:30);m.end=hold?1:2;
    r.ram.push_back(packet(m));
  }
  r.list();
}
static void comparing() {
  {
    Rig r;r.list();assert(judge(*r.store,choose(*r.store,0,1,1)).kind==Kind::Alone);
    holds(r,{40});const auto v=judge(*r.store,choose(*r.store,0,1,1));assert(v.kind==Kind::Alone);
  }
  {
    // One spin each: a difference one Bey shows from spin to spin is no
    // difference between two, and says how many spins could tell.
    Rig r;holds(r,{100,111});auto v=judge(*r.store,choose(*r.store,0,1,1));
    assert(v.kind==Kind::Close && near(v.percent,11,.5f) && v.needed==4);
    r.ram.clear();holds(r,{100,103});v=judge(*r.store,choose(*r.store,0,1,1));assert(v.kind==Kind::Close && !v.needed);
  }
  {
    Rig r;holds(r,{40,120});auto v=judge(*r.store,choose(*r.store,0,1,1));assert(v.kind==Kind::Left && near(v.percent,200,8));
    r.ram.clear();holds(r,{120,40});v=judge(*r.store,choose(*r.store,0,1,1));assert(v.kind==Kind::Right && near(v.percent,200,8));
  }
  {
    // Interrupted spins are passed over, and never on either side.
    Rig r;holds(r,{41,0,43,0,0,45});
    const auto s=choose(*r.store,0,1,1);assert(s.each==1 && s.left[0]==0 && s.right[0]==3);
    // Unless it is the one chosen: then it shows, without a verdict.
    const auto cut=choose(*r.store,1,1,1);assert(cut.each==1 && cut.left[0]==1 && judge(*r.store,cut).kind==Kind::Unmeasured);
  }
  {
    // Two parts, three spins each: a difference one spin each could not tell.
    Rig r;holds(r,{100,102,98,117,119,121});
    const auto s=choose(*r.store,0,3,1);assert(s.each==3 && s.left[0]==0 && s.left[2]==2 && s.right[0]==3 && s.right[2]==5);
    const auto v=judge(*r.store,s);assert(v.kind==Kind::Left && near(v.percent,19,.6f));
    assert(judge(*r.store,choose(*r.store,0,1,3)).kind==Kind::Close);
    assert(!choose(*r.store,0,4,1).each && !choose(*r.store,0,3,2).each);
  }
  {
    // The same averages from a part that wobbles more than any filmed: not called.
    Rig r;holds(r,{100,130,75,117,150,90});const auto v=judge(*r.store,choose(*r.store,0,3,1));
    assert(v.kind==Kind::Close && near(v.percent,17,3));
  }
  for(unsigned n=1;n<Sides::MOST;++n)assert(smallest(n,.065f)>smallest(n+1,.065f) && spread(n,.1f)>spread(n,0));
  // Student's t: at 1% for 11 degrees of freedom 3.106, at 5% for 19 2.093.
  assert(near(smallest(1,spread(1,0)),3.106f*REPEAT_SPREAD*std::sqrt(2.f),2e-4f));
  assert(near(smallest(5,spread(5,0)),2.093f*REPEAT_SPREAD*std::sqrt(11/19.f)*std::sqrt(.4f),2e-4f));
}

static void browsing() {
  using View=Browser::View;
  Rig r;Browser b;
  assert(!b.open());
  // An empty list: nothing to press.
  b.openList();r.list();b.tapB(*r.store);b.tapA(*r.store);assert(b.view()==View::List && !b.row());b.holdB();assert(!b.open());
  holds(r,{40,41,42,0,43,44,45,46,47});
  // The list turns its page with the row, and comes round.
  b.openList();for(unsigned i=0;i<Browser::ROWS;++i){assert(b.row()==i && b.reading()==0);b.tapB(*r.store);}
  assert(b.row()==Browser::ROWS && b.reading()==Browser::ROWS);
  b.tapB(*r.store);b.tapB(*r.store);assert(b.row()==0);
  // A compares the chosen spin with the one before it; hold B returns to the list, then to Analysis.
  b.tapB(*r.store);b.tapA(*r.store);assert(b.view()==View::Compare && b.sides(*r.store).left[0]==1 && b.sides(*r.store).right[0]==2);
  b.holdB();assert(b.view()==View::List && b.row()==1);b.holdB();assert(!b.open());
  // An interrupted spin has nothing to compare.
  b.openList();for(unsigned i=0;i<5;++i)b.tapB(*r.store);
  assert(r.store->spin(b.row()).end==End::Interrupted);b.tapA(*r.store);assert(b.view()==View::List);b.close();
  // Straight from a finished spin; hold B goes back to it, not to a list never opened.
  b.openCompare();assert(b.sides(*r.store).left[0]==0 && b.sides(*r.store).right[0]==1);
  // B: older spins, each comparable one in turn, then the nearest again.
  for(unsigned expect:{2,3,4,6,7,8,1}){b.tapB(*r.store);assert(b.sides(*r.store).right[0]==expect);}
  // A: more spins each, up to what there is (eight comparable: four each), then one again.
  for(unsigned each:{2,3,4,1}){b.tapA(*r.store);assert(b.each()==each && b.sides(*r.store).each==each);}
  b.tapA(*r.store);b.tapB(*r.store);assert(b.each()==2 && b.sides(*r.store).right[0]==4);
  b.holdB();assert(!b.open());
  // While older spins are being read a choice stays; then it settles.
  Rig f;for(unsigned i=0;i<4;++i)f.save(spin(60+i));f.list();
  b.openCompare();assert(b.sides(*f.store).loading && judge(*f.store,b.sides(*f.store)).kind==Kind::Loading);
  for(unsigned i=0;i<4;++i)b.tapA(*f.store);assert(b.each()==5);
  f.readAll();b.settle(*f.store);assert(b.each()==1 && b.sides(*f.store).each==1);
}

int main(){
  decoding();rigTones();archive();comparing();browsing();
  std::cout<<"PASS: past spins decode, load in small reads, survive bad records, and compare only when chance cannot explain it\n";
}

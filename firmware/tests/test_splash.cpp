// The splash screen (docs/FIRMWARE_SPLASH.md): the picture's format and its USB
// request, the store on the NOR flash model beside the history log, the calibration
// archive and the loaded effects (a power cut at any byte of a save or a
// removal leaves a whole picture or none, and touches nothing else), and how
// long it stays up.
#include "../LaunchLabMini/effect_store.h"
#include "../LaunchLabMini/history_log.h"
#include "../LaunchLabMini/splash_show.h"
#include "../LaunchLabMini/splash_store.h"
#include <cassert>
#include <iostream>
#include <vector>
#include "nor_flash.h"

namespace {
using namespace Splash;
using Pictures=Store<NorFlash>;using Result=Pictures::Result;
constexpr uint32_t BASE=Pictures::BASE;

std::vector<uint8_t> picture(unsigned colors,uint32_t seed) {
  std::vector<uint8_t> b(imageBytes(colors));
  for(size_t i=0;i<b.size();++i){seed=seed*1664525u+1013904223u;b[i]=i<2*colors?uint8_t(seed>>24):uint8_t((seed>>16)%colors);}
  return b;
}
Image image(const std::vector<uint8_t> &b){return Image::of(b.data(),b.size(),unsigned((b.size()-PIXELS)/2));}
std::vector<uint8_t> shown(const Pictures &s) {
  std::vector<uint8_t> out(MAX_IMAGE_BYTES);const auto i=s.read(out.data());
  if(!i)return {};
  assert(i.bytes==out.data() && i.colors==s.colors());out.resize(imageBytes(i.colors));return out;
}
void nothing(){}
// Everything outside the picture's region and the two superblock copies.
std::vector<uint8_t> others(const NorFlash &f) {
  auto b=f.bytes;std::fill(b.begin()+BASE,b.begin()+BASE+REGION_BYTES,0);
  for(uint32_t at:FlashLayout::SUPER_OFFSET)std::fill(b.begin()+at,b.begin()+at+FlashLayout::SECTOR,0);
  return b;
}
FlashLayout::Superblock table(const NorFlash &f) {
  FlashLayout::Superblock best;bool any=false;
  for(uint32_t at:FlashLayout::SUPER_OFFSET){FlashLayout::Superblock s;if(s.decode(f.bytes.data()+at) && (!any || int32_t(s.sequence-best.sequence)>0)){best=s;any=true;}}
  assert(any);return best;
}
// A partition as a player's has it: the log, and the effect store's region.
NorFlash player() {
  NorFlash f;HistoryLog::Store<NorFlash> log;
  assert(log.open(f)!=HistoryLog::Store<NorFlash>::Log::Open::Failed && log.isOpen());
  EffectStore<NorFlash> effects;effects.open(f);
  for(bool failed=false;!effects.prepareStep(failed);)assert(!failed);
  assert(effects.isOpen());return f;
}

void format() {
  static_assert(PIXELS==32400 && HEADER_BYTES+MAX_IMAGE_BYTES==REGION_BYTES && MAX_COLORS==168);
  for(unsigned colors:{1u,2u,168u}) {
    auto b=picture(colors,7);const auto i=image(b);
    assert(i && i.colors==colors && i.color(0)==uint16_t(b[0]|b[1]<<8) && i.row(0)==b.data()+2*colors && i.row(239)+WIDTH==b.data()+b.size());
    assert(!Image::of(b.data(),b.size()-1,colors) && !Image::of(b.data(),b.size(),colors+1) && !Image::of(nullptr,b.size(),colors));
    b.back()=uint8_t(colors);assert(!image(b));  // a pixel past the palette
  }
  std::vector<uint8_t> wide(imageBytes(169));assert(!Image::of(wide.data(),wide.size(),169) && !Image::of(wide.data(),PIXELS,0));
  for(unsigned m=0;m<256;++m)assert(valid(m)==(m<3));
}

void request() {
  const auto b=picture(168,3);std::vector<uint8_t> frame(Request::MAX_BYTES);Request r;
  size_t n=Request::encode(Request::Op::Put,Mode::Custom,b.data(),168,frame.data());
  assert(n==Request::MAX_BYTES && r.decode(frame.data(),n) && r.op==Request::Op::Put && r.mode==Mode::Custom && r.image.colors==168);
  assert(!std::memcmp(r.image.bytes,b.data(),b.size()));
  assert(Request::MAX_CHARS==(Request::MAX_BYTES+2)/3*4);
  // Any one byte changed, and any other length, is refused.
  for(size_t at=0;at<n;at+=at<16 || at>n-8?1:997){auto bad=frame;bad[at]^=1;assert(!r.decode(bad.data(),n));}
  for(size_t k:{size_t(0),size_t(1),size_t(15),n-1})assert(!r.decode(frame.data(),k));
  auto rehash=[&](std::vector<uint8_t> &f,size_t size){Request::put32(f.data()+size-4,Request::hash(f.data(),size-4));};
  {auto bad=frame;bad[Request::HEADER+2*168]=168;rehash(bad,n);assert(!r.decode(bad.data(),n));}      // a pixel past the palette
  {auto bad=frame;bad[5]=uint8_t(Mode::LaunchLab);rehash(bad,n);assert(!r.decode(bad.data(),n));}      // a put is shown
  {auto bad=frame;bad[6]=167;rehash(bad,n);assert(!r.decode(bad.data(),n));}                           // colors and length disagree
  {auto bad=frame;bad[11]=0xff;rehash(bad,n);assert(!r.decode(bad.data(),n));}                         // a length past the frame
  for(uint8_t op:{0,4,255}){auto bad=frame;bad[4]=op;rehash(bad,n);assert(!r.decode(bad.data(),n));}
  for(unsigned mode=0;mode<5;++mode) {
    n=Request::encode(Request::Op::Select,Mode(mode),nullptr,0,frame.data());assert(n==16);
    assert(r.decode(frame.data(),n)==(mode<3));
    if(mode<3)assert(r.op==Request::Op::Select && r.mode==Mode(mode) && !r.image);
    n=Request::encode(Request::Op::Clear,Mode(mode),nullptr,0,frame.data());assert(r.decode(frame.data(),n)==(mode==0));
  }
}

void store() {
  const auto a=picture(168,1),b=picture(12,2);
  // Nothing saved: the flash is only read, and the region is not registered yet.
  NorFlash f=player();const auto before=f.bytes;const auto rest=others(f);
  Pictures s;assert(s.open(f) && s.usable() && !s.stored() && !s.colors() && !s.crc() && shown(s).empty());
  assert(s.clear()==Result::Ok && f.bytes==before);
  const unsigned regions=table(f).count;
  assert(s.save(image(a),nothing)==Result::Ok && s.stored() && s.colors()==168 && shown(s)==a && others(f)==rest);
  {const auto t=table(f);assert(t.count==regions+1);const auto &r=t.regions[t.count-1];assert(r.kind==7 && r.offset==0x0E8000 && r.size==0x8000);}
  // The same again writes nothing; another replaces it; both are found after a restart.
  {const auto bytes=f.bytes;const auto w=f.writes,e=f.erases;assert(s.save(image(a),nothing)==Result::Unchanged && f.bytes==bytes && f.writes==w && f.erases==e);}
  {Pictures again;assert(again.open(f) && again.stored() && again.crc()==s.crc() && shown(again)==a);}
  unsigned steps=0;assert(s.save(image(b),[&]{++steps;})==Result::Ok && steps>=16 && shown(s)==b && s.colors()==12 && others(f)==rest);
  {Pictures again;assert(again.open(f) && shown(again)==b && again.colors()==12 && table(f).count==regions+1);}
  // The log and the effects still open beside it.
  {HistoryLog::Store<NorFlash> log;auto g=f;assert(log.open(g)==HistoryLog::Store<NorFlash>::Log::Open::Ready);EffectStore<NorFlash> e;e.open(g);assert(e.isOpen());}
  // A picture that no longer reads back is not drawn, nor offered as unchanged.
  {auto g=f;g.bytes[BASE+9000]^=1;Pictures bad;assert(bad.open(g) && bad.stored() && shown(bad).empty());
   assert(bad.save(image(b),nothing)==Result::Ok && shown(bad)==b);}
  {auto g=f;Pictures flaky;assert(flaky.open(g));g.failReads=1;assert(shown(flaky).empty() && shown(flaky)==b);}
  // A header of another version, size or color count, or damaged, is no picture.
  for(uint32_t at:{0u,4u,6u,8u,10u,12u,28u}){auto g=f;g.bytes[BASE+at]^=1;Pictures bad;assert(bad.open(g) && !bad.stored());}
  // Removed: gone after a restart too, and a refused erase says so.
  {auto g=f;Pictures r;assert(r.open(g));g.failEraseIn=1;assert(r.clear()==Result::WriteFailed && r.stored() && shown(r)==b);
   assert(r.clear()==Result::Ok && !r.stored());Pictures again;assert(again.open(g) && !again.stored());}
  // Each write and erase of a save failing with the power on: an error, no picture, and the next save works.
  for(unsigned at=1;;++at) {
    auto g=f;Pictures r;assert(r.open(g));g.failWriteIn=at;g.failedWriteBytes=5;
    const auto result=r.save(image(a),nothing);
    if(result==Result::Ok){assert(at>8);break;}
    assert(result==Result::WriteFailed && !r.stored() && shown(r).empty());g.failWriteIn=0;
    Pictures again;assert(again.open(g) && !again.stored());assert(r.save(image(a),nothing)==Result::Ok && shown(r)==a);
  }
  for(unsigned at=1;at<=8;++at){auto g=f;Pictures r;assert(r.open(g));g.failEraseIn=at;assert(r.save(image(a),nothing)==Result::WriteFailed && !r.stored());}
  // No partition, a blank one, another layout, a full table, or another region in the way: refused, nothing written.
  {NorFlash g;Pictures r;assert(!r.open(g) && !r.usable() && r.save(image(a),nothing)==Result::Unavailable && r.clear()==Result::Unavailable && !g.writes && !g.erases);}
  auto edited=[&](auto edit) {
    auto g=player();auto t=table(g);edit(t);++t.sequence;FlashLayout::Superblock::Image bytes;t.encode(bytes);
    for(uint32_t at:FlashLayout::SUPER_OFFSET){g.erase(at,FlashLayout::SECTOR);g.write(at,bytes.data(),bytes.size());}
    const auto was=g.bytes;Pictures r;r.open(g);assert(r.save(image(a),nothing)==Result::Unavailable && !r.stored() && g.bytes==was);
  };
  edited([](FlashLayout::Superblock &t){t.regions[t.count++]={9,0,0x0EC000,0x4000};});
  edited([](FlashLayout::Superblock &t){t.regions[t.count++]={7,0,0x0E8000,0x4000};});
  edited([](FlashLayout::Superblock &t){t.version=2;});
}

// Power lost at every kind of point: a restart finds the new picture, whole,
// or none, never part of one; everything else in the partition is as it was.
void powerCuts() {
  const auto a=picture(168,5),b=picture(40,6);
  const NorFlash fresh=player();NorFlash had=fresh;{Pictures s;assert(s.open(had) && s.save(image(a),nothing)==Result::Ok);}
  for(const NorFlash *from:{&fresh,static_cast<const NorFlash *>(&had)}) {
    const auto rest=others(*from);const long total=long(2*FlashLayout::SECTOR+imageBytes(40)+HEADER_BYTES);unsigned with=0,without=0;
    for(long cut=0;cut<=total;cut+=cut<600 || cut>long(imageBytes(40))-80?1:311) {
      auto f=*from;Pictures s;assert(s.open(f));f.budget=cut;
      const auto r=s.save(image(b),nothing);f.restore();
      assert(others(f)==rest);
      Pictures again;assert(again.open(f));
      const auto now=shown(again);
      // An erase the power went before leaves what was there.
      assert(now.empty() || now==b || (now==a && from==&had && cut==0));
      if(r==Result::Ok)assert(now==b);
      if(now.empty())++without;else ++with;
      assert(again.save(image(b),nothing)!=Result::WriteFailed && shown(again)==b);
      if(r==Result::Ok && cut>long(imageBytes(40))+800)break;
    }
    assert(with && without);
  }
  auto f=had;Pictures s;assert(s.open(f));f.budget=0;assert(s.clear()==Result::WriteFailed);f.restore();
  Pictures again;assert(again.open(f) && shown(again)==a);
}

void show() {
  SplashShow s;assert(!s.shown() && !s.ends(5000,true) && !s.takes(true,true) && !s.takes(false,false));
  // Its time, from the moment it is up, across the clock's wrap too.
  for(uint32_t at:{0u,1000u,UINT32_MAX-700}) {
    s.start(at);assert(s.shown() && !s.ends(at,false) && !s.ends(at+SplashShow::SHOW_MS-1,false));
    assert(s.ends(at+SplashShow::SHOW_MS,false) && !s.shown() && !s.ends(at+SplashShow::SHOW_MS+1,false));
  }
  // Needed for something else: gone at once.
  s.start(100);assert(s.ends(101,true) && !s.shown());
  // A press puts it away and is spent to its release, also where that comes later.
  s.start(100);assert(s.takes(true,true));assert(s.ends(110,false) && !s.shown());
  assert(s.takes(false,true) && s.takes(false,true) && s.takes(false,false));  // the click is on the release's pass
  assert(!s.takes(false,false) && !s.takes(true,true) && !s.takes(false,false));  // the next press is the page's
  // Press and release seen in one pass.
  s.start(500);assert(s.takes(true,false) && s.ends(501,false) && !s.takes(true,true));
  // Held from before it came up: not a press on it.
  s.start(900);assert(!s.takes(false,true) && !s.ends(901,false));
  // Shown again while a press on the last one is still down.
  s.start(1000);assert(s.takes(true,true) && s.ends(1001,false));s.start(1002);assert(s.takes(false,true) && !s.ends(1003,false));
}
}

int main() {
  format();request();store();powerCuts();show();
  std::cout<<"PASS: splash picture format and request, store beside the log and effects, power cuts, removal, and how long it shows\n";
}

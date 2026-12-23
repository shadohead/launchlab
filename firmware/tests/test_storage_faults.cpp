// Faults with the power still on, in the history log: a write the flash
// driver reports as failed, and a read that fails once. A save that says it
// worked must load at the next boot, and an older record must never pass for
// the newest one. (Power cuts are in test_flash_log.)
#include "../LaunchLabMini/history_log.h"
#include "fakes/nor_flash.h"
#include <cassert>
#include <iostream>

namespace {
using LogStore=HistoryLog::Store<NorFlash>;
using Log=FlashLog<NorFlash>;
PracticeHistory pulls(unsigned n) {
  PracticeHistory h;for(unsigned i=0;i<n;++i)assert(h.accept(1+i,true,8000+37.0f*float(i),1000*(1+i)));
  return h;
}
float bestAfterReboot(NorFlash &f) {
  LogStore r;assert(r.open(f)==Log::Open::Ready);
  Appearance::Bests b;uint32_t m=0;return r.loadBests(b,m)?b.rpm[0]:0;
}
}

int main() {
  // Each write of a save fails in turn, having programmed nothing, a part or
  // all of it. The retry says it is saved, and the next boot loads it.
  {
    NorFlash base;LogStore s;assert(s.open(base)==Log::Open::Formatted);
    Appearance::Bests first;first.observe(0,0,true,9000);
    assert(s.saveHistory(pulls(4),0) && s.saveBests(first,0));
    Appearance::Bests better=first;better.observe(0,0,true,9500);
    unsigned cases=0;
    for(unsigned write=1;write<=3;++write)for(size_t programmed:{size_t(0),size_t(1),size_t(5),size_t(9),size_t(4096)}) {
      NorFlash f=base;LogStore t;assert(t.open(f)==Log::Open::Ready);
      f.failWriteIn=write;f.failedWriteBytes=programmed;
      assert(!t.saveBests(better,0));
      assert(t.saveBests(better,0));
      const float back=bestAfterReboot(f);
      if(back!=9500)std::cerr<<"saved after write "<<write<<" failed with "<<programmed<<" bytes in, but the next boot loads "<<back<<"\n";
      assert(back==9500);++cases;
    }
    std::cout<<"  "<<cases<<" failed writes in a save: the retry that says saved is what boot loads\n";
  }
  // A new sector whose sequence did not go in is not tried again: the next
  // save takes another ready sector at once.
  {
    NorFlash f;LogStore s;assert(s.open(f)==Log::Open::Formatted);
    const auto h=pulls(6);
    for(size_t programmed:{size_t(0),size_t(3),size_t(8)}) {
      f.failWriteIn=1;f.failedWriteBytes=programmed;
      const unsigned ready=s.log().readyCount();
      assert(!s.saveHistory(h,0) && s.log().readyCount()==ready-1);
      const unsigned erases=f.erases;
      assert(s.saveHistory(h,0) && f.erases==erases);
      LogStore r;assert(r.open(f)==Log::Open::Ready);
      PracticeHistory back;uint32_t m=0;assert(r.loadHistory(back,m) && back.size()==6);
      // The sector it passed over may hold that sequence whole (all 8 bytes went
      // in): the reopened log goes on after the retry's sector, not in that one.
      assert(r.saveHistory(pulls(7),0));
      LogStore next;assert(next.open(f)==Log::Open::Ready && next.loadHistory(back,m));
      if(back.size()!=7)std::cerr<<"a sequence write that failed with "<<programmed<<" bytes in: the save after the restart holds 7 pulls, the next boot loads "<<back.size()<<"\n";
      assert(back.size()==7);
      assert(s.open(f)==Log::Open::Ready && s.saveHistory(h,0));
      while(s.log().readyAhead()){}
    }
  }
  // Any one read of the boot scan fails: the log says so instead of opening
  // on the record before the newest, and the next try finds the newest.
  {
    NorFlash f;LogStore s;assert(s.open(f)==Log::Open::Formatted);
    for(unsigned n=1;n<=5;++n)assert(s.saveHistory(pulls(n),0));
    LogStore counted;f.reads=0;assert(counted.open(f)==Log::Open::Ready);
    const unsigned reads=f.reads;unsigned refused=0;
    for(unsigned n=1;n<=reads;++n) {
      LogStore r;f.failReadIn=n;
      const auto opened=r.open(f);
      PracticeHistory back;uint32_t m=0;
      if(opened==Log::Open::Ready) {
        const bool loaded=r.loadHistory(back,m);
        if(!loaded || back.size()!=5)std::cerr<<"read "<<n<<" of "<<reads<<" failed at boot: "<<back.size()<<" pulls loaded of 5\n";
        assert(loaded && back.size()==5);
      }
      else {assert(opened==Log::Open::Failed && !r.isOpen());++refused;}
      f.failReadIn=0;
      assert(r.open(f)==Log::Open::Ready && r.loadHistory(back,m) && back.size()==5);
    }
    assert(refused==reads);
    std::cout<<"  "<<reads<<" reads in the boot scan: none can fail into an older history\n";
  }
  // The record's own load after the scan reads again before giving up.
  {
    NorFlash f;LogStore s;assert(s.open(f)==Log::Open::Formatted && s.saveHistory(pulls(5),3));
    PracticeHistory back;uint32_t m=0;
    f.failReadIn=1;assert(s.loadHistory(back,m) && back.size()==5 && m==3);
  }
  std::cout<<"PASS: a save after a failed flash write is there at the next boot, a sector that refused its sequence is passed over, "
             "and a failed read at boot never loads an older record\n";
}

// What earlier releases find in the effect store after this firmware wrote it
// and the unit was rolled back, using their frozen sources compiled beside it
// in their own namespaces. They know no deleted copy but the newest: an older
// copy of a deleted effect that still has its header is the effect to them.
#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <vector>
// Needs clang: GCC's #pragma once also skips a frozen header that is
// byte-identical to one already included, which would compile the frozen
// release against today's types instead.
#if defined(__GNUC__) && !defined(__clang__)
#error "test_effect_store_compat needs clang (GCC merges byte-identical #pragma once headers)"
#endif
#include "nor_flash.h"
#include "../LaunchLabMini/effect_store.h"
#include "../tools/fx/fx_compiler.h"
namespace Released0210 {
#include "../releases/0.21.0-sticks3-songs-pm/source/effect_store.h"
}
namespace Released0221 {
#include "../releases/0.22.1-sticks3-songs-pm/source/effect_store.h"
}

namespace {
using Store=EffectStore<NorFlash>;
bool never(unsigned){return false;}
std::vector<uint8_t> effect(unsigned revision) {
  std::string text="effect \"Rolled\"\nuid 0x777\nduration 2000\n";
  for(unsigned i=0;i<revision;++i)text+="frame {\n  plot(acx + "+std::to_string(i)+", ay1 + 20, accent, 1 - t/2)\n}\n";
  const auto r=FxCompiler::compile(text);assert(r.ok);return r.bytes;
}
void prepare(Store &s,NorFlash &f) {
  assert(s.open(f)==Store::Open::Unformatted);bool failed=false;while(!s.prepareStep(failed))assert(!failed);
}
// The file an earlier release has in slot 0, empty when it has none.
template<class Old> std::vector<uint8_t> after(NorFlash flash) {
  Old s;s.open(flash);assert(s.isOpen());
  std::vector<uint8_t> out(Store::MAX_PAYLOAD);size_t n=0;
  if(!s.readFile(0,out.data(),out.size(),n))n=0;
  assert(s.installed()==unsigned(n!=0));out.resize(n);return out;
}
template<class Old> void rollback(const char *version) {
  const auto first=effect(1),second=effect(3);unsigned slot=0;
  // The replaced copy could not be erased, or neither erased nor written over
  // until later; then the effect is deleted, or restarted on and deleted.
  for(unsigned stuck=0;stuck<3;++stuck)for(bool restart:{false,true})for(bool deleted:{false,true}) {
    NorFlash f;Store s;prepare(s,f);
    assert(s.put(first.data(),first.size(),nullptr,0,never,slot)==Store::Result::Ok);
    if(stuck)f.failEraseIn=2;
    if(stuck>1)f.failWriteIn=3;
    assert(s.put(second.data(),second.size(),nullptr,0,never,slot)==Store::Result::Ok && !f.failEraseIn);
    f.failWriteIn=0;
    if(restart)assert(s.open(f)==Store::Open::Ready);
    if(deleted)assert(s.remove(0)==Store::Result::Ok);
    const auto held=after<Old>(f);
    if(held!=(deleted?std::vector<uint8_t>():second))std::cerr<<version<<": "<<(deleted?"a deleted effect is back":"another copy of the effect")<<" (stuck "<<stuck<<", restarted "<<restart<<")\n";
    assert(held==(deleted?std::vector<uint8_t>():second));
  }
  // A replacement refused after its header went in: the old effect there too.
  {
    NorFlash f;Store s;prepare(s,f);
    assert(s.put(first.data(),first.size(),nullptr,0,never,slot)==Store::Result::Ok);
    f.unreadAfter=2;f.failEraseIn=2;
    assert(s.put(second.data(),second.size(),nullptr,0,never,slot)==Store::Result::WriteFailed);
    assert(after<Old>(f)==first);
  }
}
}

int main() {
  rollback<Released0210::EffectStore<NorFlash>>("0.21.0");
  rollback<Released0221::EffectStore<NorFlash>>("0.22.1");
  std::cout<<"PASS: rolled back to 0.21.0 or 0.22.1, a unit has the effects this firmware left, and none that it deleted\n";
}

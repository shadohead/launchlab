#pragma once
#include <cstdint>
#include <cstring>

// USB I and NVS share one record. 48x48, one bit per pixel, high bit first.
// A clear request has op 0 and an empty bitmap. Never treat damage as clear.
namespace TournamentLogo {
constexpr unsigned SIDE=48, PIXELS=SIDE*SIDE/8, BYTES=8+PIXELS+4, CHARS=(BYTES+2)/3*4;
constexpr char KEY[]="tourney_logo";
struct Record {
  uint8_t data[BYTES]={};
  bool present()const{return data[4]==1;}
  bool valid()const {
    if(std::memcmp(data,"LLI1",4) || data[4]>1 || data[5] || data[6] || data[7])return false;
    bool ink=false;
    for(unsigned i=8;i<8+PIXELS;++i)if(data[i])ink=true;
    if(ink!=present())return false;
    uint32_t hash=2166136261u;
    for(unsigned i=0;i<BYTES-4;++i)hash=(hash^data[i])*16777619u;
    for(unsigned i=0;i<4;++i)if(data[BYTES-4+i]!=uint8_t(hash>>(8*i)))return false;
    return true;
  }
  template<class Store> bool load(Store &store) {
    if(store.isKey(KEY) && store.getBytesLength(KEY)==BYTES && store.getBytes(KEY,data,BYTES)==BYTES && valid() && present())return true;
    data[4]=0;return false;
  }
  template<class Store> bool save(Store &store)const {
    if(!valid())return false;
    if(!present())return !store.isKey(KEY) || (store.remove(KEY) && !store.isKey(KEY));
    if(store.putBytes(KEY,data,BYTES)!=BYTES)return false;
    Record check;
    return check.load(store) && !std::memcmp(check.data,data,BYTES);
  }
};

// Empty storage keeps the original status-only card. The editor sends the
// optional LaunchLab mark in the same format as any other custom image.
template<class Display> void draw(Display &g,uint16_t color,const uint8_t *bits) {
  const int left=(g.width()-int(SIDE)*2)/2;
  for(unsigned y=0;y<SIDE;++y)for(unsigned x=0;x<SIDE;++x) {
    if(!(bits[(y*SIDE+x)/8]&(128u>>(x%8))))continue;
    g.drawFastHLine(left+2*x,44+2*y,2,color);
    g.drawFastHLine(left+2*x,45+2*y,2,color);
  }
}
}

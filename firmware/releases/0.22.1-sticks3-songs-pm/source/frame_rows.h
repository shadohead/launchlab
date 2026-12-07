#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>

// Push only the rows of a composed frame that changed (0.20.6, battery). A
// whole-frame push holds the SPI bus and busy-waits the UI core for about
// 13 ms, while most redraws change a small part of the screen: the level as
// the unit moves, a counter, a highlight. After composing, each band of rows
// is hashed; nearby changed bands share a push and wide gaps stay off the bus.
// An unchanged frame needs no transfer. A band is one
// row, or two when a row is not a whole number of 32-bit words (the StickS3's
// 135 pixels), so every band starts word-aligned.
//
// The hashes describe the panel only while nothing else writes it: after the
// panel wakes or rotates, invalidate(), and the next push is the whole frame.
// A whole frame also goes out at least every FULL_MS, which bounds how long a
// hash collision (1 in 2^32 per changed band) could leave a band stale.
//
// The hashes live where begin() puts them: PSRAM on the device, because the
// songs hold the internal heap within a few hundred bytes of its floor. Until
// then, or without storage, every frame is pushed whole.
class FrameRows {
public:
  static constexpr unsigned MAX_BANDS=256;
  static constexpr size_t BYTES=2*MAX_BANDS*sizeof(uint32_t);
  static constexpr uint32_t FULL_MS=10000;
  static constexpr unsigned MAX_RUNS=4;
  // storage: BYTES, 4-byte aligned, or nullptr.
  void begin(uint32_t *storage){hashes_=storage;valid_=false;}
  bool ready()const{return hashes_!=nullptr;}
  struct Run {int first,count;};
  // push returns false if a pull began before this window could be sent.
  template<class Push> bool present(const void *pixels,int width,int height,uint32_t now,Push push) {
    if(!pixels || width<=0 || height<=0)return false;
    const size_t rowBytes=size_t(width)*2,bandRows=rowBytes%4?2:1,bandBytes=rowBytes*bandRows;
    const size_t totalBytes=rowBytes*size_t(height),bands=(size_t(height)+bandRows-1)/bandRows;
    const bool track=hashes_ && bands<=MAX_BANDS;
    const bool whole=!track || !valid_ || width!=width_ || height!=height_ || uint32_t(now-wholeAt_)>=FULL_MS;
    const auto *bytes=static_cast<const uint8_t *>(pixels);
    Run runs[MAX_RUNS+1];unsigned n=0;
    if(track)for(size_t band=0;band<bands;++band) {
      const size_t start=band*bandBytes,end=start+bandBytes<totalBytes?start+bandBytes:totalBytes;
      const uint32_t h=hash(bytes+start,end-start);
      hashes_[MAX_BANDS+band]=h;
      if(whole || h==hashes_[band])continue;
      const int first=int(band*bandRows),last=first+int(bandRows)<height?first+int(bandRows):height;
      if(n && first-runs[n-1].first-runs[n-1].count<4)runs[n-1].count=last-runs[n-1].first;
      else runs[n++]={first,last-first};
      if(n>MAX_RUNS) {
        // Keep the largest gaps when another window would exceed the cap.
        unsigned merge=0;
        auto gap=[&](unsigned i){return runs[i+1].first-runs[i].first-runs[i].count;};
        for(unsigned i=1;i+1<n;++i)if(gap(i)<gap(merge))merge=i;
        runs[merge].count=runs[merge+1].first+runs[merge+1].count-runs[merge].first;
        for(unsigned i=merge+1;i+1<n;++i)runs[i]=runs[i+1];
        --n;
      }
    }
    if(whole){runs[0]={0,height};n=1;}
    for(unsigned i=0;i<n;++i) {
      if(!push(runs[i].first,runs[i].count)){
        if(i)invalidate();  // a partially presented frame no longer matches the old hashes
        return false;
      }
      rows_+=uint32_t(runs[i].count);
    }
    if(n && track)std::memcpy(hashes_,hashes_+MAX_BANDS,bands*sizeof(*hashes_));
    ++frames_;
    if(whole){valid_=track;width_=width;height_=height;wholeAt_=now;++wholeFrames_;}
    if(!n)++unchanged_;
    return true;
  }
  void invalidate(){valid_=false;}
  // Since boot: composed frames, those pushed whole, those with nothing to
  // push, and the rows pushed.
  uint32_t frames()const{return frames_;}
  uint32_t wholeFrames()const{return wholeFrames_;}
  uint32_t unchanged()const{return unchanged_;}
  uint32_t rows()const{return rows_;}
private:
  // FNV-1a over 32-bit words, then a trailing half-word if any.
  static uint32_t hash(const uint8_t *p,size_t n) {
    uint32_t h=2166136261u;
    for(size_t i=0;i+4<=n;i+=4){uint32_t w;std::memcpy(&w,p+i,4);h^=w;h*=16777619u;}
    if(n%4){h^=uint32_t(p[n-2])|uint32_t(p[n-1])<<8;h*=16777619u;}
    return h;
  }
  uint32_t *hashes_=nullptr;
  uint32_t wholeAt_=0,frames_=0,wholeFrames_=0,unchanged_=0,rows_=0;
  int width_=0,height_=0;
  bool valid_=false;
};

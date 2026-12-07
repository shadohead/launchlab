// Changed-row pushes: commit only the pixels the panel received.
#include "../LaunchLabMini/frame_rows.h"
#include <cassert>
#include <cstdint>
#include <iostream>
#include <utility>
#include <vector>

int main() {
  int w=135,h=240;std::vector<uint16_t> frame(136*600,0x1234);
  FrameRows rows;uint32_t storage[FrameRows::BYTES/sizeof(uint32_t)];
  using Runs=std::vector<std::pair<int,int>>;
  Runs sent;int allow=10;
  auto present=[&](uint32_t now){
    sent.clear();
    return rows.present(frame.data(),w,h,now,[&](int first,int count){
      if(int(sent.size())==allow)return false;
      sent.emplace_back(first,count);return true;
    });
  };
  assert(!rows.ready() && present(0) && present(1) && sent==Runs({{0,h}}));
  rows=FrameRows{};rows.begin(storage);assert(rows.ready());
  assert(present(0) && sent==Runs({{0,h}}));
  assert(present(10) && sent.empty());
  frame[101*w+7]=1;assert(present(20) && sent==Runs({{100,2}}));
  frame[10*w]=1;frame[200*w+134]=2;
  assert(present(40) && sent==Runs({{10,2},{200,2}}));
  assert(rows.frames()==4 && rows.wholeFrames()==1 && rows.unchanged()==1 && rows.rows()==246);
  frame[h*w-1]=3;assert(present(50) && sent==Runs({{238,2}}));
  frame[5*w]=9;frame[5*w]=0x1234;assert(present(60) && sent.empty());
  rows.invalidate();assert(present(70) && sent==Runs({{0,h}}));
  assert(present(70+FrameRows::FULL_MS-1) && sent.empty());
  assert(present(70+FrameRows::FULL_MS) && sent==Runs({{0,h}}));
  // Rotation, even widths and a short final band.
  h=239;assert(present(10100) && sent==Runs({{0,h}}));
  frame[238*w+134]=4;assert(present(10101) && sent==Runs({{238,1}}));
  w=136;assert(present(10102) && sent==Runs({{0,h}}));
  frame[3*w]=1;assert(present(10103) && sent==Runs({{3,1}}));
  // Nearby bands share a window. At the cap the smallest gap is bridged.
  for(int y:{2,5,20,50,100,220})frame[y*w]++;
  assert(present(10104) && sent==Runs({{2,19},{50,1},{100,1},{220,1}}));
  for(int y:{10,200})frame[y*w]++;
  const auto before=rows.rows();
  allow=0;assert(!present(10105) && sent.empty() && rows.rows()==before);
  allow=1;assert(!present(10106) && sent==Runs({{10,1}}) && rows.rows()==before+1);
  // The next frame can undo the first run before it retries.
  frame[10*w]--;assert(present(10107) && sent==Runs({{0,h}}));
  assert(present(10108) && sent.empty());
  // Too many bands to track: always whole, never cached.
  h=600;assert(present(10109) && present(10110) && sent==Runs({{0,h}}));
  std::cout<<"PASS: bounded row windows, deferred transfers, rotation and periodic full refresh\n";
}

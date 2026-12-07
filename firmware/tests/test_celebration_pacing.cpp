// Celebration frame pacing: 20 fps from each frame's start, but while a song
// streams FRAME_MS of idle after each frame, as through 0.22.0 (the songs HIL
// scenario's worst song measured the music task 0.8 points over its budget
// with start pacing, 2026-12-07).
#include "../LaunchLabMini/celebration_pacing.h"
#include <cassert>
#include <cstdint>
#include <iostream>

// Frames a loop polling every 5 ms draws in one second, each draw taking drawMs.
static unsigned framesPerSecond(uint32_t drawMs,bool song) {
  // The first frame is due at once.
  uint32_t now=0,start=uint32_t(0)-CelebrationPacing::FRAME_MS,end=start;unsigned frames=0;
  while(now<1000) {
    if(CelebrationPacing::due(now,start,end,song)){start=now;now+=drawMs;end=now;++frames;}
    else now+=5;
  }
  return frames;
}

int main() {
  using CelebrationPacing::due;
  // Without a song: due 50 ms after the last frame started, however long it took.
  assert(!due(1049,1000,1046,false) && due(1050,1000,1046,false));
  // With a song: due 50 ms after the last frame ended.
  assert(!due(1050,1000,1046,true) && !due(1095,1000,1046,true) && due(1096,1000,1046,true));
  // Wraps with millis().
  assert(due(20,UINT32_MAX-40,UINT32_MAX-30,false) && due(20,UINT32_MAX-40,UINT32_MAX-29,true));
  // Boundless 0.17 draws in about 46 ms: 20 fps alone, about 10 with a song (0.22.0's rate).
  assert(framesPerSecond(46,false)==20);
  const unsigned song=framesPerSecond(46,true);
  assert(song>=10 && song<=11);
  // A light effect is not slowed below 0.22.0's rate either: 10 ms draws, 60 ms apart.
  assert(framesPerSecond(10,true)>=16 && framesPerSecond(10,false)==20);
  std::cout<<"celebration pacing ok\n";
}

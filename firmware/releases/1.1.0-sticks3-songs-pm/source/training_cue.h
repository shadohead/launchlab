#pragma once
#include <cstddef>
#include <cstdint>

// Training's two sounds, so a player need not look at the screen after a
// launch: a hit rises, a miss falls. A fifth of a second each, started only in
// the detector's rearm second after the pull, when no launch can start
// (LaunchLabMini.ino, trainingSound). The launch is marked 0.15 to 0.5 s into
// it, so the sound is normally over before the next pull can be measured; one
// that runs past it is under the start mark guard every sound is
// (updateStartFloor), and a pull stops it. Two plain notes, in the range a
// small speaker carries. Pure, so the host tests check exactly these samples.
namespace TrainingCue {
static constexpr unsigned RATE=16000,NOTES=2;
struct Note {uint16_t hz,ms;};
inline constexpr Note HIT[NOTES]={{988,70},{1480,130}},MISS[NOTES]={{740,70},{494,130}};
constexpr unsigned milliseconds(bool hit){return hit?HIT[0].ms+HIT[1].ms:MISS[0].ms+MISS[1].ms;}
constexpr size_t samples(bool hit){return size_t(milliseconds(hit))*RATE/1000;}
// A sine by its parabola, no libm: 3,200 samples render in one loop pass.
// Each note swells for 4 ms and dies away to nothing, so neither clicks.
inline void render(bool hit,int16_t *out) {
  static constexpr float PEAK=0.6f*32767;
  for(const Note &note:hit?HIT:MISS) {
    const unsigned count=unsigned(note.ms)*RATE/1000,attack=4*RATE/1000;
    const float turn=float(note.hz)/float(RATE);
    float phase=0;  // -1 to 1 is one turn
    for(unsigned i=0;i<count;++i) {
      const float left=1-float(i)/float(count),swell=i<attack?float(i)/float(attack):1;
      *out++=int16_t(PEAK*swell*left*left*4*phase*(1-(phase<0?-phase:phase)));
      phase+=2*turn;if(phase>1)phase-=2;
    }
  }
}
}

#pragma once
#include <cstdint>

// When a moving celebration effect is due its next frame.
//
// Paced from each frame's start, a frame drawn in under FRAME_MS reaches
// 20 fps. While a song streams it is paced from the end of the last frame
// instead, FRAME_MS of idle after each draw, as through 0.22.0: the music
// task on core 0 shares PSRAM and the flash cache with the UI core, and the
// heaviest effect drawn twice as often costs it about 0.8 points of core 0
// (the songs HIL scenario's worst song, measured 2026-12-07 on rig 70:04:
// 21.5% against 20.7% with end pacing; the render budget is 20% plus a point
// of noise). A song's celebration therefore draws at most as often as it
// did when that budget was set.
namespace CelebrationPacing {
static constexpr uint32_t FRAME_MS=50;
inline bool due(uint32_t now,uint32_t lastFrameStart,uint32_t lastFrameEnd,bool songStreaming) {
  return uint32_t(now-(songStreaming?lastFrameEnd:lastFrameStart))>=FRAME_MS;
}
}

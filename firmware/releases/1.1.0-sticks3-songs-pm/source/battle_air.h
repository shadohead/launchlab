#pragma once
#include <cstdint>

// Battles (docs/FIRMWARE_BATTLES.md): when a stick tells and when it listens.
// Host-testable: test_battle_table plays these against each other and against
// the released 0.21.0-0.22.2.
//
// Telling takes turns with the stick's own advertisement, and a quiet stick
// listens a small part of the time. Each repeats, on two clocks that know
// nothing of each other, so the two periods must not match: with both 400 ms,
// as in 0.21.0-0.22.2, a listening moment that fell in the other stick's own
// turn did so every time, and four in ten results entered on a quiet battle
// never arrived before the next one. Each period here also moves past the
// 400 ms of a stick that still runs those.
namespace Battle {
namespace Air {
// A frame is told every 30 ms (0.625 ms units); it is rebuilt (its age moves)
// every 100 ms, and every fourth time the name goes out in its place.
static constexpr uint16_t BEACON_ITVL=48;
static constexpr uint32_t REFRESH_MS=100;
static constexpr unsigned NAME_EVERY=4;
// While no phone is connected: the frame's turn, then the stick's own.
static constexpr uint32_t FRAME_TURN_MS=200,OWN_TURN_MS=150,TURNS_MS=FRAME_TURN_MS+OWN_TURN_MS;
// From the clock, so it needs no state.
constexpr bool ownTurn(uint32_t now){return now%TURNS_MS>=FRAME_TURN_MS;}
// Listening, in the same units. For a launch made together: 50 ms in every
// 100. For a result, while a battle is open: 40 ms in every 500, which hears
// a stick telling one in half a second as a rule and in about four at worst.
static constexpr uint16_t DETECT_ITVL=160,DETECT_WINDOW=80,LISTEN_ITVL=800,LISTEN_WINDOW=64;
}
}

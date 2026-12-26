#pragma once
#include <Preferences.h>
#include <cstdint>
#include "battle_beacon.h"

// Battles (docs/FIRMWARE_BATTLES.md), one byte: whether a launch looks for
// another LaunchLab launched with it (bit 0), and whether this player's match
// is first to 7 (bit 1). 1.1.0 lets a match be any length: one that is not 7
// has a byte of its own, which counts while bit 1 is clear. So 1.0.1 and
// before, which read only the first byte, find first to 7 or first to 4 after
// a rollback, and a 7 chosen there is a 7 here.
// Auto battles is on for a unit with no saved choice: battles ride on
// Bluetooth, which is itself off until chosen, and they use the radio only
// around a launch. Off, a launch tells and hears nothing.
class BattlesSetting {
public:
  static constexpr const char *KEY="battles",*MATCH_KEY="match_to";
  static constexpr bool DEFAULT_ON=true;
  static constexpr uint8_t ON=1,LONG_MATCH=2;
  static constexpr uint8_t value(bool on,uint8_t matchTo){return uint8_t((on?ON:0)|(matchTo==Battle::MATCH_LONG?LONG_MATCH:0));}
  // False (and the defaults) for a stored value this firmware did not write, which is kept.
  static bool load(Preferences &prefs,bool &on,uint8_t &matchTo) {
    on=DEFAULT_ON;matchTo=Battle::MATCH_SHORT;
    if(!prefs.isKey(KEY))return true;
    const uint8_t stored=prefs.getUChar(KEY,0xff);
    if(stored>(ON|LONG_MATCH))return false;
    on=stored&ON;
    if(stored&LONG_MATCH){matchTo=Battle::MATCH_LONG;return true;}
    const uint8_t exact=prefs.isKey(MATCH_KEY)?prefs.getUChar(MATCH_KEY,0):0;
    if(Battle::validMatch(exact) && exact!=Battle::MATCH_LONG)matchTo=exact;
    return true;
  }
  // The length first: until the first byte follows, bit 1 still says 7, or is
  // clear already, so power lost between the two leaves the old choice or the new.
  static bool save(Preferences &prefs,bool on,uint8_t matchTo) {
    if(!Battle::validMatch(matchTo))matchTo=Battle::MATCH_SHORT;
    if(matchTo!=Battle::MATCH_LONG && (prefs.isKey(MATCH_KEY)?prefs.getUChar(MATCH_KEY,0):Battle::MATCH_SHORT)!=matchTo &&
       prefs.putUChar(MATCH_KEY,matchTo)!=1)return false;
    if(prefs.putUChar(KEY,value(on,matchTo))!=1)return false;
    bool readOn;uint8_t readTo;
    return load(prefs,readOn,readTo) && readOn==on && readTo==matchTo;
  }
};

#pragma once
// Stand-in for ble_link.h and the sketch's BleCommands, for harnesses that
// extract production functions calling them. A test sets `linkUp` for a phone.
#include <cstddef>
#include <cstdint>
#include "ble_advertising.h"

namespace BleLink {
using Handler=int32_t(*)(uint8_t op,const uint8_t *args,size_t length,uint8_t *out,size_t capacity);
inline Handler handler=nullptr;
inline bool linkUp=false;
inline bool unhurried=false;
inline bool connected(){return linkUp;}
// What a phone asked and was answered: the link takes a command only while the
// loop keeps it on (check_ble_link has the real one).
inline unsigned asked=0,answered=0;
inline bool tick(uint32_t,bool enabled,bool) {
  if(!enabled)linkUp=false;
  if(linkUp && asked){--asked;++answered;}
  return false;
}
inline bool comparison(uint32_t &,bool &){return false;}
inline bool replyFlushed(uint32_t){return true;}
inline void answerComparison(bool){}
inline void setPromptBusy(bool){}
inline void setPairingPage(bool){}
inline void setLaunchesHidden(bool){}
inline bool failed(){return false;}
inline int bondCount(){return 0;}
inline bool takeBondsChanged(){return false;}
inline void forget(){}
inline void *bondPrefs=nullptr;
inline const char *fullName(){return "LaunchLab-TEST";}
inline char chosenName[17]="";
template<class Prefs>inline bool saveBonds(Prefs &){return true;}
template<class Prefs>inline bool saveName(Prefs &){return true;}
template<class Prefs>inline void loadName(Prefs &){}
inline void publishLaunch(uint32_t,uint32_t,float){}
inline void status(){}
template<class Canvas>inline void drawIcon(Canvas &,uint16_t,uint16_t,uint16_t,uint16_t){}
}
// The Battle Pass profile's packets are the real ones (no stack in them).
#include "ble_battle_pass.h"
namespace BattlePassFeed {inline void tick(uint32_t){}inline void launched(){}
// What the loop says of A on the Beyblade X page.
inline bool toldPage=false,toldHeld=false;inline void tickButton(bool onPage,bool held){toldPage=onPage;toldHeld=held;}}
namespace BleCommands {
inline int32_t run(uint8_t,const uint8_t *,size_t,uint8_t *,size_t){return -4;}
inline bool answerPairing(bool){return false;}
template<class State>inline void gatePairing(const State &){}
template<class State>inline void tickLiveOrientation(uint32_t,const State &){}
}

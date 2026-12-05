#pragma once
#include <Preferences.h>
#include <cstdint>
#include "training.h"

// Training's record (training.h, Progress): the power base and each drill's
// best stars and finished sets, one blob of Progress::IMAGE_BYTES. Missing
// means nothing played yet; with a blob this firmware cannot read (a later
// version's, or damaged) play starts from nothing in RAM, and the first
// finished set writes over it.
class TrainingSetting {
public:
  static constexpr const char *KEY="training";
  static bool load(Preferences &prefs,Training::Progress &progress) {
    progress=Training::Progress{};
    if(!prefs.isKey(KEY))return true;
    uint8_t image[Training::Progress::IMAGE_BYTES];
    if(prefs.getBytesLength(KEY)!=sizeof(image) || prefs.getBytes(KEY,image,sizeof(image))!=sizeof(image))return false;
    return Training::Progress::decode(image,sizeof(image),progress);
  }
  static bool save(Preferences &prefs,const Training::Progress &progress) {
    uint8_t image[Training::Progress::IMAGE_BYTES];progress.encode(image);
    if(prefs.putBytes(KEY,image,sizeof(image))!=sizeof(image))return false;
    Training::Progress readback;
    return load(prefs,readback) && readback==progress;
  }
};

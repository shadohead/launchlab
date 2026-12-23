#pragma once
#include <Preferences.h>
#include <cstdint>
#include <cstring>
#include "nvs_record.h"
#include "training_setup.h"

// Training's two records, one NVS blob each. Missing means as a new unit has
// it. With a blob this firmware cannot read (a later version's, or damaged)
// Training runs on that default in RAM, and the next change writes over it.
// One that is there and gives nothing (NvsRecord::Unread) may be whole: it is
// read again before a save writes over it, and what was played since joins it
// (rejoin). So is one that was not there, once: a lookup NVS failed says the
// same. `waits`: the saves and backups left that ask for it, 0 once it answered.
template<class Record> struct TrainingBlob {
  static constexpr uint8_t WAITS=3;
  static bool load(Preferences &prefs,const char *key,Record &record,uint8_t *waits=nullptr) {
    record=Record{};uint8_t image[Record::IMAGE_BYTES];
    const auto got=NvsRecord::read(prefs,key,image,sizeof(image));
    if(waits)*waits=got==NvsRecord::Read::Unread || got==NvsRecord::Read::Absent?WAITS:0;
    return got==NvsRecord::Read::Absent || (got==NvsRecord::Read::Ok && Record::decode(image,sizeof(image),record));
  }
  // False while the record is there and gives nothing.
  static bool ask(Preferences &prefs,const char *key,Record &record,uint8_t &waits) {
    if(!waits)return true;
    Record kept;uint8_t image[Record::IMAGE_BYTES];
    const auto got=NvsRecord::read(prefs,key,image,sizeof(image));
    if(got==NvsRecord::Read::Unread)return false;
    if(got==NvsRecord::Read::Ok && Record::decode(image,sizeof(image),kept))record.join(kept);
    waits=0;return true;
  }
  // False while `record` must not be saved yet. At the last wait what gives nothing counts as damaged.
  static bool rejoin(Preferences &prefs,const char *key,Record &record,uint8_t &waits){return ask(prefs,key,record,waits) || !--waits;}
  static bool save(Preferences &prefs,const char *key,const Record &record) {
    uint8_t image[Record::IMAGE_BYTES];record.encode(image);
    if(prefs.putBytes(key,image,sizeof(image))!=sizeof(image))return false;
    uint8_t readback[Record::IMAGE_BYTES];
    return prefs.getBytes(key,readback,sizeof(readback))==sizeof(readback) && !std::memcmp(readback,image,sizeof(image));
  }
};
// Progress (training.h): the power base and each drill's best stars and
// finished sets, as 0.22 wrote it. In the USB backup.
class TrainingSetting {
public:
  static constexpr const char *KEY="training";
  static bool load(Preferences &prefs,Training::Progress &progress,uint8_t *waits=nullptr){return TrainingBlob<Training::Progress>::load(prefs,KEY,progress,waits);}
  static bool ask(Preferences &prefs,Training::Progress &progress,uint8_t &waits){return TrainingBlob<Training::Progress>::ask(prefs,KEY,progress,waits);}
  static bool rejoin(Preferences &prefs,Training::Progress &progress,uint8_t &waits){return TrainingBlob<Training::Progress>::rejoin(prefs,KEY,progress,waits);}
  static bool save(Preferences &prefs,const Training::Progress &progress){return TrainingBlob<Training::Progress>::save(prefs,KEY,progress);}
};
// Setup (training_setup.h, 1.0.0): the drill opened last and the targets the
// player chose. Older firmware leaves it alone.
class TrainingSetupSetting {
public:
  static constexpr const char *KEY="training_set";
  static bool load(Preferences &prefs,Training::Setup &setup,uint8_t *waits=nullptr){return TrainingBlob<Training::Setup>::load(prefs,KEY,setup,waits);}
  static bool rejoin(Preferences &prefs,Training::Setup &setup,uint8_t &waits){return TrainingBlob<Training::Setup>::rejoin(prefs,KEY,setup,waits);}
  static bool save(Preferences &prefs,const Training::Setup &setup){return TrainingBlob<Training::Setup>::save(prefs,KEY,setup);}
};

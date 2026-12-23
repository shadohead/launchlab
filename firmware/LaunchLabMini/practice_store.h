#pragma once
#include <Preferences.h>
#include "nvs_record.h"
#include "practice_history.h"

// Alternating, versioned snapshots. Never erase the namespace on a read error.
// save() is called only after the ADC owner acknowledges a guarded checkpoint.
class PracticeStore {
public:
  bool begin(PracticeHistory &history,const char *name="ll-practice") {
    space_=name;open_=false;savedGeneration_=history.generation();unread_=3;found_=foreign_=false;load(history);return ready();
  }
  // Reads the slots that did not read yet: both at begin(), later the ones
  // still unread(). True when one holds a history newer than the store went
  // by until now: that one is in `history`. A namespace that did not open is
  // opened first: until then both slots count as unread.
  bool load(PracticeHistory &history) {
    if(!open_ && !(open_=NvsRecord::open(prefs_,space_)))return false;
    bool newer=false;
    auto candidate=std::unique_ptr<PracticeHistory>(new(std::nothrow) PracticeHistory);
    for(unsigned slot=0;candidate && slot<2;++slot) {
      if(!(unread_>>slot&1))continue;
      const auto got=NvsRecord::read(prefs_,slot?"history1":"history0",image_.data(),image_.size());
      if(got==NvsRecord::Read::Unread)continue;
      unread_&=~(1u<<slot);
      if(got==NvsRecord::Read::Absent)continue;
      if(got!=NvsRecord::Read::Ok || !candidate->decodeFresh(image_.data(),image_.size())){foreign_=true;continue;}
      if(found_ && int32_t(candidate->generation()-savedGeneration_)<=0)continue;
      history=*candidate;slot_=slot;savedGeneration_=history.generation();found_=newer=true;
    }
    return newer;
  }
  // A history older than the one NVS holds would lose to it at the next boot
  // (a failed restore left the device behind the record it wrote): refused,
  // so the caller sees a failed save rather than a silently lost one.
  bool save(const PracticeHistory &history) {
    if(!ready())return false;
    if(history.generation()==savedGeneration_)return true;
    if(int32_t(history.generation()-savedGeneration_)<0)return false;
    const unsigned next=slot_^1u;const char *key=next?"history1":"history0";
    history.encode(image_);
    const uint32_t expected=PracticeHistory::checksum(image_.data(),image_.size());
    if(prefs_.putBytes(key,image_.data(),image_.size())!=image_.size())return false;
    unverified_=true;
    // Read back and decode before treating the new generation as saved.
    auto readback=std::unique_ptr<PracticeHistory>(new(std::nothrow) PracticeHistory);
    if(!readback)return false;
    if(prefs_.getBytes(key,image_.data(),image_.size())!=image_.size() ||
       PracticeHistory::checksum(image_.data(),image_.size())!=expected ||
       !readback->decode(image_.data(),image_.size()) || readback->generation()!=history.generation())return false;
    slot_=next;savedGeneration_=history.generation();unread_&=~(1u<<next);found_=true;unverified_=false;return true;
  }
  // A write NVS took did not read back: the slot it went to may hold a
  // history newer than savedGeneration(), which the next boot would load.
  // The next save goes to the same slot and settles it.
  bool unverified()const{return unverified_;}
  // A StickS3 was found with an orphaned 1904 B ESP-IDF RF calibration blob
  // ("cal_data") in this namespace: its own namespace entry was gone and NVS
  // had reused the index. Nothing reads it, and its 62 entries are most of the
  // margin a history save needs in the 20 KB NVS. Only that key is removed.
  static constexpr const char *ORPHAN_KEY="cal_data";
  bool hasOrphan(){return ready() && prefs_.isKey(ORPHAN_KEY);}
  bool removeOrphan(){return ready() && prefs_.remove(ORPHAN_KEY) && !prefs_.isKey(ORPHAN_KEY);}
  // Not over a record that is there and that this firmware could not load.
  bool ready()const{return open_ && (found_ || !(unread_ || foreign_));}
  // Whether a record was read, and the generation NVS holds now: the
  // value the history log records as mirrored (history_log.h).
  bool found()const{return found_;}
  // A record was read, but a slot beside it gave none: that one may be the newer.
  bool partial()const{return found_ && (unread_ || foreign_);}
  // A slot holds a record and gave nothing: load() asks it again.
  bool unread()const{return unread_;}
  // Whether NVS surely holds no history (load() found none); else both slots
  // count as unread.
  bool erased(){if(NvsRecord::erased(space_))return true;unread_=3;return false;}
  uint32_t savedGeneration()const{return savedGeneration_;}
  // NVS holds `generation` in a slot that did not read, by the history
  // log's record: that is what the next record says is mirrored and what a
  // save must pass. With an older one read beside it, that slot holds nothing
  // newer either (a later save would have gone over the older one), so it is
  // settled and the next save goes over the slot that did read.
  void holds(uint32_t generation) {
    if(generation==savedGeneration_)return;
    savedGeneration_=generation;
    if(found_){slot_^=1u;unread_=0;}
  }
  bool pending(const PracticeHistory &history)const{return history.generation()!=savedGeneration_;}
  uint32_t pendingCount(const PracticeHistory &history)const{return history.generation()-savedGeneration_;}
private:
  Preferences prefs_;const char *space_="";
  PracticeHistory::Image image_{};
  uint32_t savedGeneration_=0;
  unsigned slot_=0,unread_=0;  // a bit per slot
  bool open_=false,found_=false,foreign_=false,unverified_=false;
};

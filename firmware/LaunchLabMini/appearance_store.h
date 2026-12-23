#pragma once
#include <Preferences.h>
#include "appearance.h"
#include "nvs_record.h"

// Small alternating snapshots, verified by readback. All writes are made by
// the sketch inside its existing ADC-owned idle/shutdown checkpoints.
// An unreadable record (keys present, neither slot valid) is kept and the
// store refuses to save, so a newer firmware's record survives a visit here.
// With `replaceUnreadable` the caller's defaults stand in for it instead and
// the next change saves over one slot: begin() still returns false, and
// damaged() says so until that save.
template<class Value> class AppearanceStore {
public:
  bool begin(Value &value,const char *space,const char *first,const char *second,bool replaceUnreadable=false){
    space_=space;keys_[0]=first;keys_[1]=second;replace_=replaceUnreadable;open_=false;
    saved_=value.generation();unread_=3;found_=foreign_=false;load(value);return open_ && !damaged();
  }
  // As PracticeStore::load: the slots that did not read yet, true when one holds a newer record.
  bool load(Value &value){
    if(!open_ && !(open_=NvsRecord::open(prefs_,space_)))return false;
    bool newer=false;typename Value::Image image{};
    for(unsigned i=0;i<2;++i){
      if(!(unread_>>i&1))continue;
      const auto got=NvsRecord::read(prefs_,keys_[i],image.data(),image.size());
      if(got==NvsRecord::Read::Unread)continue;
      unread_&=~(1u<<i);
      if(got==NvsRecord::Read::Absent)continue;
      Value candidate;
      if(got!=NvsRecord::Read::Ok || !candidate.decode(image.data(),image.size())){foreign_=true;continue;}
      if(found_ && int32_t(candidate.generation()-saved_)<=0)continue;
      value=candidate;slot_=i;saved_=value.generation();found_=newer=true;
    }
    return newer;
  }
  // A record older than the saved one would lose to it at the next boot: refused.
  bool save(const Value &value){
    if(!ready())return false;if(!pending(value))return true;
    if(int32_t(value.generation()-saved_)<0)return false;
    const unsigned next=slot_^1u;
    if(!write(next,value))return false;
    slot_=next;saved_=value.generation();return true;
  }
  // A record that firmware without loaded effects cannot read (it names a
  // loaded slot) goes with the view that firmware can read, one generation
  // below it, in the other slot: the view first, then the record over the
  // slot that held the newest. Older firmware loads the view, and its own
  // next save lands on the record's slot, so a change made there wins when
  // the unit is upgraded again. A power cut after the view leaves the view
  // as the newest record: the change without its loaded effects.
  bool saveWithOlderView(const Value &value,const Value &older){
    if(!ready())return false;if(!pending(value))return true;
    if(older.generation()!=value.generation()-1 || int32_t(value.generation()-saved_)<0)return false;
    const unsigned view=slot_^1u,record=view^1u;
    if(!write(view,older))return false;
    slot_=view;saved_=older.generation();
    if(!write(record,value))return false;
    slot_=record;saved_=value.generation();return true;
  }
  // save() for a record that may name a loaded effect (Value has
  // needsOlderView() and olderView()): such a record goes with the view
  // older firmware reads, through saveWithOlderView(); the extra revision
  // keeps that view newer than the record it replaces.
  bool saveViewed(Value &value){
    if(!value.needsOlderView())return save(value);
    if(!pending(value))return true;
    ++value.revision;return saveWithOlderView(value,value.olderView());
  }
  bool ready()const{return open_ && (replace_ || !damaged());}
  // Whether both slots hold a record, so the next save replaces one in place.
  bool bothSlots(){return ready() && prefs_.isKey(keys_[0]) && prefs_.isKey(keys_[1]);}
  bool damaged()const{return open_ && !found_ && (unread_ || foreign_);}
  // Whether either key exists: false on a device that never saved this record.
  bool present()const{return open_ && (found_ || unread_ || foreign_);}
  // As PracticeStore's.
  bool found()const{return found_;}
  bool partial()const{return found_ && (unread_ || foreign_);}
  bool unread()const{return unread_;}
  bool erased(){if(NvsRecord::erased(space_))return true;unread_=3;return false;}
  void holds(uint32_t generation){if(generation!=saved_){saved_=generation;if(found_){slot_^=1u;unread_=0;}}}
  bool pending(const Value &v)const{return v.generation()!=saved_;}
  // The generation the store holds now (saved or loaded).
  uint32_t savedGeneration()const{return saved_;}
  // A write NVS took did not read back: that slot may hold a record newer
  // than savedGeneration(), which the next boot would load. The next save
  // goes to the same slot and settles it.
  bool unverified()const{return unverified_!=0;}
private:
  bool write(unsigned slot,const Value &value){
    typename Value::Image image{},readback{};value.encode(image);
    if(prefs_.putBytes(keys_[slot],image.data(),image.size())!=image.size())return false;
    unverified_|=1u<<slot;
    if(prefs_.getBytes(keys_[slot],readback.data(),readback.size())!=readback.size() || image!=readback)return false;
    Value decoded;if(!decoded.decode(readback.data(),readback.size()))return false;
    unverified_&=~(1u<<slot);unread_&=~(1u<<slot);found_=true;return true;
  }
  Preferences prefs_;const char *space_="",*keys_[2]={};uint32_t saved_=0;
  unsigned slot_=0,unverified_=0,unread_=0;  // the last two a bit per slot
  bool open_=false,replace_=false,found_=false,foreign_=false;
};

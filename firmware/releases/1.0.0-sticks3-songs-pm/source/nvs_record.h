#pragma once
#include <Preferences.h>
#include <nvs.h>

// Reading a record of a known size from NVS. Preferences answers 0 for every
// NVS error, the same as for a key that is not there, so one read that fails
// is asked again before the record counts as absent or unread.
namespace NvsRecord {
// Other: the key holds a record of another length, another firmware's.
// Unread: the key is there and gave nothing.
enum class Read:uint8_t {Ok,Absent,Other,Unread};
constexpr unsigned TRIES=3;
// Opens a namespace for reading and writing: one refusal is asked again too.
inline bool open(Preferences &prefs,const char *space) {
  for(unsigned k=0;k<TRIES;++k)if(prefs.begin(space,false))return true;
  return false;
}
inline Read read(Preferences &prefs,const char *key,void *out,size_t size) {
  bool there=false;
  for(unsigned k=0;k<TRIES;++k) {
    const size_t n=prefs.getBytesLength(key);
    if(n && n!=size)return Read::Other;
    if(n && prefs.getBytes(key,out,size)==size)return Read::Ok;
    there=there || n || prefs.isKey(key);
  }
  return there?Read::Unread:Read::Absent;
}
// Whether NVS holds the key, for a caller that acts on a no.
template<class Prefs> bool holds(Prefs &prefs,const char *key) {
  for(unsigned k=0;k<TRIES;++k)if(prefs.isKey(key))return true;
  return false;
}
// Whether a namespace was erased, before the last copy of its record goes too:
// a lookup cannot tell. The SDK says ESP_ERR_NVS_NOT_FOUND also for a page
// that did not read (nvs::Storage::findItem); counting the entries reports it.
inline bool erased(const char *space) {
  for(unsigned k=0;k<TRIES;++k) {
    nvs_handle_t h;size_t used=1;
    if(nvs_open(space,NVS_READONLY,&h))continue;
    const bool counted=!nvs_get_used_entry_count(h,&used);
    nvs_close(h);if(counted)return !used;
  }
  return false;
}
}

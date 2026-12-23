#pragma once
#include <cstddef>
#include <string>
#include "Preferences.h"

// The few ESP-IDF NVS calls made beside Preferences, over its data. 0 is ESP_OK.
using esp_err_t=int;
using nvs_handle_t=const std::string *;
enum nvs_open_mode_t {NVS_READONLY,NVS_READWRITE};
inline esp_err_t nvs_open(const char *space,nvs_open_mode_t,nvs_handle_t *out) {
  const auto found=Preferences::spaces.find(space);
  if(found==Preferences::spaces.end())return 0x1102;
  *out=&*found;return 0;
}
inline void nvs_close(nvs_handle_t){}
// Counts a namespace's keys (the SDK: their entries), and says when a page did
// not read, which a lookup does not (Preferences::lostPrefix).
inline esp_err_t nvs_get_used_entry_count(nvs_handle_t space,size_t *used) {
  *used=0;
  if(Preferences::lostLookups)return -1;
  if(Preferences::failCounts){--Preferences::failCounts;return -1;}
  for(const auto &record:Preferences::data)*used+=record.first.compare(0,space->size(),*space)==0;
  return 0;
}

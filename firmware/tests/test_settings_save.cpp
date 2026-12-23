#include "settings_save.h"
#include <cassert>
#include <cstdio>

int main() {
  SettingsSave save;
  // Upstream fills all 16 low bits. Analysis must survive an unrelated save
  // and must never clear Bluetooth, bonds, name or Battle Pass sync state.
  constexpr uint32_t existing = 0xffff;
  static_assert(SettingsSave::Bluetooth == 4096 && SettingsSave::PassConfirmed == 32768);
  static_assert((SettingsSave::AnalysisResult & existing) == 0);
  save.mark(existing | SettingsSave::AnalysisResult);
  assert(save.pending() == (existing | SettingsSave::AnalysisResult));
  save.attempted(1000);
  save.wrote(existing);
  assert(save.pending() == SettingsSave::AnalysisResult && save.failed());
  assert(!save.due(5999) && save.due(6000));
  save.mark(SettingsSave::Bluetooth | SettingsSave::PassConfirmed);
  save.wrote(SettingsSave::AnalysisResult);
  assert(save.pending() == (SettingsSave::Bluetooth | SettingsSave::PassConfirmed));
  save.wrote(SettingsSave::Bluetooth | SettingsSave::PassConfirmed);
  assert(!save.pending() && !save.failed());
  assert(SettingsSave::item(14) == SettingsSave::Bluetooth);
  // A write that never succeeds: an hour of it must not stop sampling every
  // five seconds, nor keep the sensor awake. A new choice is tried at the
  // usual pace, and success puts everything back.
  SettingsSave stuck;
  stuck.mark(SettingsSave::AnalysisResult);
  unsigned tries = 0;
  for (uint32_t now = 0; now < 3600000; now += 100)
    if (stuck.due(now)) {
      ++tries;
      stuck.attempted(now);
      stuck.wrote(0);
      assert(stuck.failed() && stuck.pending() && stuck.blocksIdle() == (tries < 3));
    }
  std::printf("  a save that keeps failing: %u tries in an hour\n", tries);
  assert(tries >= 12 && tries < 25);
  assert(stuck.retryMs() == SettingsSave::LONGEST_RETRY_MS);
  stuck.mark(SettingsSave::AnalysisResult);
  assert(stuck.retryMs() == SettingsSave::LONGEST_RETRY_MS && !stuck.blocksIdle());
  stuck.mark(SettingsSave::Brightness);
  assert(stuck.blocksIdle() && stuck.retryMs() == SettingsSave::FAILED_RETRY_MS);
  stuck.wrote(SettingsSave::Brightness);
  assert(stuck.failed() && stuck.retryMs() == SettingsSave::FAILED_RETRY_MS);
  stuck.wrote(SettingsSave::AnalysisResult);
  assert(!stuck.pending() && !stuck.blocksIdle() && stuck.retryMs() == SettingsSave::RETRY_MS);
  std::puts("PASS: Analysis and upstream save flags remain independent through retries, and a save that keeps failing backs off");
}

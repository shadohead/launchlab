#!/usr/bin/env python3
"""Run the sketch's K command and early object allocations with fault injection."""
from pathlib import Path
import subprocess
import tempfile

from history_log_glue import function

tests = Path(__file__).resolve().parent
sketch = tests.parent / 'LaunchLabMini'
source = (sketch / 'LaunchLabMini.ino').read_text()
boot = source[source.index('static constexpr auto bootMemory='):source.index('static PracticeStore practiceStore;')]
rivals = next(line for line in source.splitlines() if line.startswith('static Battle::Book &rivals='))
mic = next(line for line in source.splitlines() if line.startswith('static MicListener &micListener='))
prefix = r'''
#include "history_log.h"
#include "loaded_effects.h"
#include "device_backup.h"
#include "training_setting.h"
#include "power_status.h"
#include "nor_flash.h"
#include "../../tools/fx/fx_compiler.h"
#include <cassert>
#include <stdexcept>
#include <string>
#include <vector>

constexpr unsigned MALLOC_CAP_SPIRAM=1,MALLOC_CAP_INTERNAL=2,MALLOC_CAP_8BIT=4;
static unsigned refuseCaps=0;
static void *heap_caps_malloc(size_t n,unsigned caps){return (caps&refuseCaps)?nullptr:std::malloc(n);}
static void *heap_caps_aligned_alloc(size_t align,size_t n,unsigned caps){
  if(caps&refuseCaps)return nullptr;
  void *p=nullptr;return posix_memalign(&p,std::max(align,sizeof(void *)),n)?nullptr:p;
}
static void heap_caps_free(void *p){std::free(p);}
[[noreturn]] static void esp_system_abort(const char *why){throw std::runtime_error(why);}
static int imuAcquisition;
static const void *volatile bootObjects[2];
struct MicListener {explicit MicListener(int &imu){assert(&imu==&imuAcquisition);}};

using SpiffsFlash=NorFlash;
static LoadedEffects<SpiffsFlash> *loadedEffects=nullptr;
static PracticeHistory practice;static Appearance::Config appearance;static Appearance::Bests personalBests;
static LaunchMotion::Trace referenceMotion;static Themes::Library themeLibrary;static Milestones::Config milestones;
static EffectSet::Config effectSet;static Training::Progress trainingProgress;
static Preferences prefs;static uint8_t trainingProgressWaits=0;
static bool copiesRead=true;[[maybe_unused]] static bool resolveUnread(){return copiesRead;}  // what it asks for: check_save_paths
static InactivityTimer inactivity;
static uint8_t brightnessPercent=80,minRpmSteps=0;
static RpmEstimator::Mode rpmEstimator=RpmEstimator::DEFAULT_MODE;
static StickS3SensorProfile::Mode sensorProfile=StickS3SensorProfile::DEFAULT_MODE;
static MountOrientation::Mode mountMode=MountOrientation::Mode::Top;
static bool displayFlipped=false,shakeToWake=true,batteryIcon=true;
static const char *VERSION="0.22.0-test";
static struct {
  std::string text;
  void print(const char *s){text+=s;}
  void println(const char *s){text+=s;text+='\n';}
  template<class... T>void printf(const char *f,T... args){char b[512];snprintf(b,sizeof(b),f,args...);text+=b;}
} Serial;
'''
main = r'''
static void refused(const char *why){
  Serial.text.clear();exportBackup();assert(Serial.text==std::string("BACKUP_ERROR ")+why+"\n");
}
int main(int argc,char **argv){
  assert(argc==2);const std::string missing=argv[1];
  NorFlash flash;HistoryLog::Store<NorFlash> history;history.open(flash);
  Battle::Book saved;saved.begin(7,1,2,7100,7000);assert(history.saveRivals(saved));
  refuseCaps=missing=="battle"?MALLOC_CAP_SPIRAM:0;
  RIVALS
  refuseCaps=missing=="mic"?MALLOC_CAP_SPIRAM:0;
  MIC
  // The sketch keeps these for its whole run; an unused reference is optimized away, and LeakSanitizer
  // (Linux CI) then reports the empty MicListener's byte as leaked.
  bootObjects[0]=&rivals;bootObjects[1]=&micListener;
  assert(history.loadRivals(rivals) && rivals.find(7));
  refuseCaps=MALLOC_CAP_SPIRAM|MALLOC_CAP_INTERNAL;
  try{bootMemory(4,32,"required");assert(false);}catch(const std::runtime_error &e){assert(std::string(e.what())=="required");}
  refuseCaps=0;
  refused("effects_unavailable");
  using Loaded=LoadedEffects<NorFlash>;using Store=Loaded::Store;
  static BestEffectUI::Renderer renderer;
  std::vector<uint8_t> scratch(Store::MAX_PAYLOAD);
  Loaded loaded(renderer,scratch.data(),scratch.size(),static_cast<uint8_t *>(nullptr));loadedEffects=&loaded;
  assert(loaded.begin(flash)==Store::Open::Unformatted);
  bool failed=false;while(!loaded.store().prepareStep(failed))assert(!failed);
  DeviceBackup::Contents want;
  want.settings={inactivity.minutes(),brightnessPercent,rpmEstimator,sensorProfile,displayFlipped,mountMode,shakeToWake,batteryIcon,minRpmSteps};
  std::vector<uint8_t> files[3];const uint8_t packed[]={0,17,255};
  for(unsigned i=0;i<3;++i){
    auto fx=FxCompiler::compile("effect \"Kept\"\nuid "+std::to_string(i+1)+"\nduration 2000\nframe {\n  plot(acx, ay1, accent, 1)\n}\n");
    assert(fx.ok);files[i]=fx.bytes;unsigned slot;const size_t n=i==0?0:sizeof(packed);
    assert(loaded.install(files[i].data(),files[i].size(),packed,n,[](unsigned){return false;},slot)==Store::Result::Ok && slot==i);
    if(i!=1)want.loaded[want.loadedCount++]={uint8_t(i),files[i].data(),n?packed:nullptr,uint16_t(files[i].size()),uint16_t(n)};
  }
  auto offset=[&](unsigned i){return FlashLayout::EFFECTS_OFFSET+loaded.store().entry(i).physical*Store::SLOT_BYTES+Store::HEADER;};
  const auto fileAt=offset(2);const uint32_t sourceAt=fileAt+files[2].size();
  for(uint32_t at:{fileAt-Store::HEADER,fileAt}){
    flash.failReadAt=at;assert(loaded.begin(flash)==Store::Open::Failed);refused("effects_unavailable");
    assert(loaded.begin(flash)==Store::Open::Ready);
  }
  flash.failReadAt=fileAt;loaded.refresh();refused("effect_read_failed");
  flash.bytes[offset(1)]^=1;assert(loaded.begin(flash)==Store::Open::Ready && !loaded.info(1).playable);
  for(uint32_t at:{fileAt,sourceAt}){flash.failReadAt=at;refused("effect_read_failed");}
  refuseCaps=MALLOC_CAP_SPIRAM;refused("out_of_memory");refuseCaps=0;
  std::vector<uint8_t> bytes(DeviceBackup::encodedBound(want));
  size_t n=DeviceBackup::encode(want,VERSION,bytes.data(),bytes.size());assert(n);
  std::string body;
  DeviceBackup::base64Lines(bytes.data(),n,96,[&](const char *line){body+="BACKUP_DATA ";body+=line;body+='\n';});
  Serial.text.clear();exportBackup();
  assert(Serial.text.rfind("BACKUP_BEGIN format=7 ",0)==0 && Serial.text.find(" effects=2 ")!=std::string::npos);
  assert(Serial.text.substr(Serial.text.find('\n')+1)==body+"BACKUP_END\n");
  // Not while a copy that may hold more pulls or bests has not read.
  copiesRead=false;refused("history_unread");copiesRead=true;
  // Training's record, there at boot and giving nothing: not left out, but asked for again.
  Training::Progress stars;stars.setBase(9000);stars.finish(3,3);prefs.begin("launchlab-mini",false);
  assert(TrainingSetting::save(prefs,stars));
  Preferences::zeroLengthKeys.insert("launchlab-minitraining");assert(!TrainingSetting::load(prefs,trainingProgress,&trainingProgressWaits) && trainingProgressWaits);
  refused("training_unread");
  Preferences::zeroLengthKeys.clear();Serial.text.clear();exportBackup();
  assert(Serial.text.find(" training=1 ")!=std::string::npos && trainingProgress==stars && !trainingProgressWaits);
  // One that never answers counts as damaged at the third ask, as for a save, and holds up no more backups.
  Preferences::zeroLengthKeys.insert("launchlab-minitraining");assert(!TrainingSetting::load(prefs,trainingProgress,&trainingProgressWaits));
  refused("training_unread");refused("training_unread");Serial.text.clear();exportBackup();
  assert(Serial.text.find(" training=0 ")!=std::string::npos && Serial.text.find("BACKUP_END")!=std::string::npos);
  Preferences::zeroLengthKeys.clear();
}
'''
with tempfile.TemporaryDirectory() as tmp:
    cpp = Path(tmp) / 'export.cpp'
    cpp.write_text(prefix + boot + function(source, 'exportBackup') + main.replace('RIVALS', rivals).replace('MIC\n', mic + '\n'))
    exe = cpp.with_suffix('')
    subprocess.run(['c++', '-std=c++17', '-O1', '-g', '-DVQF_SINGLE_PRECISION', '-fsanitize=address,undefined',
                    '-fno-omit-frame-pointer', '-I' + str(tests / 'fakes'), '-I' + str(sketch),
                    '-I' + str(sketch.parent / 'LaunchLabRpm'), str(cpp), str(sketch / 'src/vqf/vqf.cpp'), '-o', str(exe)], check=True)
    for missing in ('battle', 'mic'):
        subprocess.run([str(exe), missing], check=True)

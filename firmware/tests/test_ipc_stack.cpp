// The SDK's IPC tasks get room for Bluetooth's start (ipc_stack.h). On the rig
// 1 of 13 starts with Bluetooth on overflowed ipc0's 1 KB and restarted the
// stick (1.1.0's first gate, 2026-12-25).
#include <cassert>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#define LAUNCHLAB_IPC_STACK_WRAP 1
#include "ipc_stack.h"

static std::string file(const char *path){std::ifstream in(path);std::stringstream s;s<<in.rdbuf();return s.str();}
static bool has(const std::string &text,const char *what){return text.find(what)!=std::string::npos;}

int main() {
  // What the SDK asks for: 1,024 bytes for "ipc0" and "ipc1". The start takes
  // 764 without an interrupt and more than 1,000 with one.
  assert(LinkWraps::taskStackBytes("ipc0",1024)==2048 && LinkWraps::taskStackBytes("ipc1",1024)==2048);
  // An SDK that gives them more keeps it.
  assert(LinkWraps::taskStackBytes("ipc0",4096)==4096 && LinkWraps::taskStackBytes("ipc0",2048)==2048);
  // Every other task gets exactly what it asked for, the SDK's and the sketch's.
  for(const char *name:{"main","loopTask","optical","launch_imu","music","bleinit","btController","ipc","ipc2","ipc01","IPC0","","i"})
    assert(LinkWraps::taskStackBytes(name,1024)==1024 && LinkWraps::taskStackBytes(name,8192)==8192);
  assert(LinkWraps::taskStackBytes(nullptr,1024)==1024);

  // The builds: every image players or the rig get is linked with the wrap, and compiles its other half.
  // The contributors' build is held to it by scripts/test_local_firmware.py.
  const std::string base=file("firmware/build-m5.sh"),pm=file("firmware/build-m5-pm.sh");
  const char *const define="ipc_stack_define=-DLAUNCHLAB_IPC_STACK_WRAP=1",*const link="ipc_stack_link=-Wl,--wrap=xTaskCreatePinnedToCore";
  if(base.empty()) {
    // The public copy (firmware/SYNC.json) builds with scripts/build-firmware.sh.
    const std::string pub=file("scripts/build-firmware.sh");
    assert(!file("firmware/SYNC.json").empty() && has(pub,define) && has(pub,link));
  } else {
    assert(has(base,define) && has(base,link));
    // build-m5-pm.sh replaces the C++ flags, so it names the define itself.
    assert(has(pm,"-DLAUNCHLAB_IPC_STACK_WRAP=1"));
  }
  assert(has(file("firmware/LaunchLabMini/LaunchLabMini.ino"),"#include \"ipc_stack.h\""));
  std::cout<<"ipc stack: the SDK's IPC tasks get 2 KB and every other task what it asks for, in every build\n";
}

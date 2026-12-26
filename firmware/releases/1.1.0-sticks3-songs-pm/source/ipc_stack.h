#pragma once

// Room on the stacks of the SDK's IPC tasks (ipc0 and ipc1).
// The SDK runs one core's work for the other on them, and gives each 1 KB.
// Starting Bluetooth allocates its interrupts there: that call alone needs
// 760 bytes, and an interrupt that arrives inside it saves its registers on
// the same stack. On the rig (1.1.0's gate, 2026-12-25) that overflowed it,
// "Stack canary watchpoint triggered (ipc0)", in 1 of 13 starts with Bluetooth
// on; the others left 84 bytes. The stick restarted 1.9 s after it had started.
// Every release with Bluetooth has it, and 0.21.0 met the same with a GPIO
// interrupt on ipc1 (docs/FIRMWARE_0_21_0.md).
// The size is compiled into the SDK (CONFIG_ESP_IPC_TASK_STACK_SIZE), so the
// linker wraps the call that creates the tasks (build-m5.sh and
// src/link_wraps/link_wraps.cpp) and these two get 2 KB: 2 KB more internal
// memory in all. A build without the wrap (the Arduino IDE) has the SDK's 1 KB.
#include <cstdint>

namespace IpcStack {
constexpr uint32_t BYTES=2048;
constexpr bool isIpcTask(const char *name) {
  return name && name[0]=='i' && name[1]=='p' && name[2]=='c' && (name[3]=='0' || name[3]=='1') && !name[4];
}
// The stack a task is created with, from the one asked for. Never less.
constexpr uint32_t bytes(const char *name,uint32_t asked){return isIpcTask(name) && asked<BYTES?BYTES:asked;}
}

#if LAUNCHLAB_IPC_STACK_WRAP
#include "link_wraps.h"
// What __wrap_xTaskCreatePinnedToCore asks. The SDK creates the IPC tasks
// before the sketch's own setup: this may use nothing that needs it.
std::uint32_t LinkWraps::taskStackBytes(const char *name,std::uint32_t asked){return IpcStack::bytes(name,asked);}
#endif

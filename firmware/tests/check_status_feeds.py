#!/usr/bin/env python3
"""Periodic USB status advances one group per pass. An explicit p feeds the song between groups."""
import os
import re
import subprocess
import tempfile
from pathlib import Path

FIRMWARE = Path(__file__).resolve().parents[1]
INO = (FIRMWARE / 'LaunchLabMini/LaunchLabMini.ino').read_text()
SPEAKER = (FIRMWARE / 'LaunchLabMini/best_effect_speaker.h').read_text()


def main():
    groups = INO.split('static bool statusGroup(', 1)[1].split('LOOP_HELPER static void status()', 1)[0]
    explicit, periodic = INO.split('LOOP_HELPER static void status() {', 1)[1].split('static void periodicStatus(', 1)
    periodic = periodic.split('\n}', 1)[0]
    assert 'periodicStatus(now,s);' in INO.split('void loop() {', 1)[1]
    # The IMU snapshot kept from group 20 to 24 is in PSRAM, not 480 bytes of
    # static internal RAM in the function (0.22.1 paid back the audit's growth).
    assert 'static StickS3MotionAcquisition::Snapshot' not in groups
    assert 'auto &imu=imuStatus;' in groups
    assert re.search(r'static StickS3MotionAcquisition::Snapshot &imuStatus=\*new\(bootMemory\(', INO)
    # Drive the real scheduler with a slow TX ring and a command during a report.
    harness = r"""
#include <cassert>
#include <cstdint>
#include <vector>
#define LOOP_HELPER
struct Snapshot {} snap;
struct {Snapshot snapshot(){return {};}} acquisition;
struct {unsigned feeds=0;void feedSong(){++feeds;}} soundPlayer;
struct {bool connected=true;int room=8192;operator bool()const{return connected;}int availableForWrite(){return room;}} Serial;
struct Rx {bool busy=false;bool active(){return busy;}} restoreRx,themeRx,milestoneRx,effectRx,splashRx;
unsigned periodicGroup=0,lastStatus=0,clockMs=2000;
uint32_t millis(){return clockMs;}
std::vector<unsigned> printed;
bool statusGroup(unsigned n,const Snapshot &){printed.push_back(n);return n<GROUPS;}
""" + 'static void status() {' + explicit + 'static void periodicStatus(' + periodic + r"""
}
int main(){
  periodicStatus(1999,snap);assert(printed.empty());
  Serial.room=0;periodicStatus(2000,snap);assert(printed.empty());
  Serial.room=8192;
  for(auto *rx:{&restoreRx,&themeRx,&milestoneRx,&effectRx,&splashRx}){
    rx->busy=true;periodicStatus(2001,snap);rx->busy=false;assert(printed.empty());
  }
  periodicStatus(2002,snap);assert(printed==std::vector<unsigned>{1});
  status();assert(!periodicGroup && printed.size()==GROUPS+1 && soundPlayer.feeds==GROUPS-1);
  for(unsigned i=1;i<=GROUPS;++i)assert(printed[i]==i);
  printed.clear();
  for(unsigned i=1;i<=GROUPS;++i){periodicStatus(4000+i,snap);assert(printed.size()==i && printed.back()==i);}
  assert(!periodicGroup);
  periodicStatus(6100,snap);Serial.connected=false;periodicStatus(6200,snap);assert(!periodicGroup);
}
"""
    cases = list(map(int, re.findall(r'case (\d+):', groups)))
    assert cases == list(range(1, len(cases) + 1)) and len(cases) >= 14
    for group in re.split(r'case \d+:', groups)[1:]:
        lines = len(re.findall(r'Serial\.(?:printf|println)\(', group))
        lines += 2 * group.count('heapStatus();') + group.count('nvsStatus();') + 2 * group.count('soundPlayer.status(')
        assert lines <= 4, group
    tags = re.findall(r'Serial.printf\("(\w+)', groups)
    assert tags == ('MOTION_RING STACK STATUS RPM_STATUS SENSOR_PROFILE_STATUS RPM_ESTIMATORS SETTINGS_SAVE_STATUS '
                    'TOURNAMENT_STATUS MILESTONE_STATUS SOUND_SYNC UI_STATUS PERF LEVEL_STATUS HISTORY_STATUS '
                    'HISTORY_PENDING POWER_STATUS USB_POWER POWER_DETAIL POWER_KEY CPU_PM POWER_POLICY PM1_IDLE_STATUS '
                    'SENSOR_IDLE MOTION_ACTIVITY MOUNT_STATUS IMU_RESTORE_STATUS IMU_STARTUP_STATUS MOTION_STATUS '
                    'ORIENTATION_STATUS I2C_RECOVERY IMU_FIFO_STATUS MOTION_CLIP MOTION_GAP').split()
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / 'status'
        subprocess.run([os.environ.get('CXX', 'c++'), '-std=c++17', '-x', 'c++', '-', '-o', str(exe)],
                       input=harness.replace('GROUPS', str(len(cases))), text=True, check=True)
        subprocess.run([exe], check=True)
    tick = SPEAKER.split('  void tick(bool measuring) {', 1)[1]
    assert tick.splitlines()[1].strip() == 'feedSong();'
    print(f'PASS: {len(cases)} ordered status groups; one per periodic pass, song fed throughout p')


if __name__ == '__main__':
    main()

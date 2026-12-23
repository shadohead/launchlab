#pragma once
// Made-up Analysis recordings, packed by the production packer, for the tests
// and screens of the past spins.
#include <random>
#include <vector>
#include "calibration_archive.h"
#include "mic_trace.h"
#include "spin_history.h"

namespace SpinFixture {
struct Made {
  float seconds=70,launchRpm=8200,scale=1;  // scale: seconds per second of the shape's own Bey
  unsigned end=1;                           // 0 five minutes, 1 stopped, 2 interrupted
  float jitter=0;unsigned wrong=0;          // RPM either way; one reading in `wrong` is of another harmonic
  bool heard=true,refuseAll=false,half=false;  // half: followed at half its speed
  float heardFloor=2200;                    // the Bey is lost in the room below this
  float hum=0;                              // then this steady tone is heard instead, to the stop
  float heardFrom=0,heardUntil=1e9f,gapFrom=0,gapTo=0;
};
// Seconds from the launch to the level every comparison starts at, and the
// speed `t` seconds after the launch: the shape a Bey slows by, at its scale.
inline float crossing(const Made &m){return -m.scale*SpinHistory::Shape::clock(m.launchRpm);}
inline float speed(const Made &m,float t){return SpinHistory::Shape::speed((t-crossing(m))/m.scale);}
constexpr uint32_t LAUNCH=7;
inline std::vector<uint8_t> pack(MicTrace::Trace &trace,float launchRpm,unsigned stopMs,unsigned end) {
  trace.freeze(stopMs);
  std::vector<uint8_t> bytes(Calibration::rawCapacity(trace.rawCount()));
  const uint8_t build[32]={};
  bytes.resize(Calibration::packRaw(bytes.data(),LAUNCH,launchRpm,stopMs,end,build,Calibration::Preview{},&trace,ForecastShadow::Log{}));
  return bytes;
}
inline std::vector<uint8_t> packet(const Made &m,char version='A') {
  static uint16_t slots[MicTrace::ANALYSIS_READINGS],raw[MicTrace::ANALYSIS_READINGS];
  static uint8_t recovery[(MicTrace::ANALYSIS_READINGS+7)/8],pitch[MicTrace::ANALYSIS_READINGS];
  MicTrace::Trace trace(slots,MicTrace::ANALYSIS_READINGS,raw,recovery,pitch);
  trace.begin(LAUNCH,m.launchRpm);
  std::mt19937 random(11);
  const unsigned stopMs=unsigned(std::lround(m.seconds*1000));
  for(unsigned i=0;i<MicTrace::ANALYSIS_READINGS && m.heard;++i) {
    const float t=MicTrace::Trace::seconds(i);
    if(t>=m.seconds)break;
    if(t<m.heardFrom || t>m.heardUntil || (t>m.gapFrom && t<m.gapTo))continue;
    float rpm=speed(m,t);
    if(rpm<m.heardFloor){if(!m.hum)continue;rpm=m.hum;}
    if(m.half)rpm/=2;
    if(m.jitter)rpm+=std::uniform_real_distribution<float>(-m.jitter,m.jitter)(random);
    if(m.wrong && random()%m.wrong==0)rpm*=random()%2?2:.5f;
    MicTrace::Step s;s.launch=LAUNCH;s.index=uint16_t(i);s.frame=true;s.reason=MicRpm::Reason::Tracking;
    s.rawRpm=uint16_t(std::lround(rpm));
    if(m.refuseAll)s.rejectedRpm=s.rawRpm;else s.rpm=s.rawRpm;
    if(i%50==49)s.pitchConfidence=180;  // a reading by its change of pitch carries one byte more
    trace.add(s);
  }
  auto bytes=pack(trace,m.launchRpm,stopMs,m.end);
  if(version!='A') {
    bytes[3]=uint8_t(version);
    FlashLayout::put32(bytes.data()+bytes.size()-4,FlashLayout::crc32(bytes.data(),bytes.size()-4));
  }
  return bytes;
}
}

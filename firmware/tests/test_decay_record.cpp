#include "decay_record.h"
#include "fixed_riccati.h"
#include "../../scripts/offline_decay_models.h"
#include <cassert>
#include <iostream>
#include <memory>
static void put(Decay::Record::Image &image,unsigned at,float value){
  std::memcpy(&image[at],&value,4);
  const auto crc=Decay::Record::checksum(image.data(),image.size()-4);
  for(unsigned i=0;i<4;++i)image[image.size()-4+i]=uint8_t(crc>>(i*8));
}
// The speed a curve ends at came with 1.0.0, in a word that was zero before.
static void testEndSpeed(){
  constexpr unsigned END=468;
  auto spin=std::make_unique<Decay::Session>();auto work=std::make_unique<Decay::Workspace>();
  spin->launcherRpm=9000;spin->stopMs=130000;spin->hasStop=true;
  for(unsigned i=0;i<600;++i){
    const float t=.9f+i*.1f;
    spin->samples[spin->count++]={uint32_t(std::lround(t*1000)),1000*SpinLaw::speed(SpinLaw::clock(8.6f)-1.02f*t)};
  }
  Decay::Curve curve,rebuilt;Decay::Results out;unsigned selected;Decay::Record::Image image;
  const auto fit=Decay::fitStoppedModels(*spin,*work,curve);
  assert(fit.fixedRiccati && !fit.endpointEstimate && fit.endRpm==578 && fit.sampleCount==600);
  Decay::Record::encode(fit,fit.best,image);
  assert(Decay::Record::decode(image,out,selected) && out.endRpm==578);
  Decay::makeRiccatiCurve(out,rebuilt);
  for(unsigned i=0;i<Decay::CURVE_POINTS;++i)assert(rebuilt.rpm[i]==curve.rpm[i]);
  for(float bad:{-1.f,NAN,INFINITY,9000.f,fit.tailRpm+1}){
    auto broken=image;put(broken,END,bad);
    assert(!Decay::Record::decode(broken,out,selected));
  }
  // A record of 0.21.0 to 0.22.2 has no such word: its curve still runs on to a
  // standstill, as that firmware drew it.
  put(image,END,0);
  assert(Decay::Record::decode(image,out,selected) && out.endRpm==0);
  Decay::makeRiccatiCurve(out,rebuilt);
  assert(rebuilt.rpm[Decay::CURVE_POINTS-1]==0 && rebuilt.rpm[0]==9000 && rebuilt.end==130);
  Decay::Results old;
  assert(Decay::FixedRiccati::estimate(8000,0,60000,0,old,curve) && old.endRpm==578);
  old.endRpm=0;
  const double q=std::sqrt(4.*SpinLaw::A*SpinLaw::C-double(SpinLaw::B)*SpinLaw::B);
  const float scale=float(2*(std::atan((2.*SpinLaw::C*8+SpinLaw::B)/q)-std::atan(SpinLaw::B/q))/(q*60));
  old.models[old.best].params={scale*SpinLaw::A,scale*SpinLaw::B,scale*SpinLaw::C};
  Decay::Record::encode(old,old.best,image);
  assert(Decay::Record::decode(image,out,selected) && out.endpointEstimate);
  Decay::makeRiccatiCurve(out,rebuilt);
  assert(rebuilt.rpm[0]==8000 && rebuilt.rpm[Decay::CURVE_POINTS-1]==0 && rebuilt.rpm[Decay::CURVE_POINTS-2]<60);
}
int main(){
  testEndSpeed();
  Decay::Results in;in.initialRpm=9000;in.acousticStart=.2f;in.lastTime=40;in.launcherRpm=11000;in.actualStop=100;in.actualStopValid=true;in.manualAnchor=true;in.tailRpm=3000;in.tailSlope=-100;
  for(unsigned i=0;i<4;++i){auto &r=in.models[i];r.model=Decay::Model(i);r.valid=r.converged=true;r.params={.03f,.001f,.001f,.001f,1.5f};r.all={true,10,8,20};r.stopValid=true;r.stopSeconds=110;}
  Decay::Record::Image image;Decay::Record::encode(in,3,image);Decay::Results out;unsigned selected=0;
  assert(Decay::Record::decode(image,out,selected) && selected==3 && out.initialRpm==in.initialRpm && out.models[3].params.n==1.5f);
  assert(out.tailRpm==3000 && out.tailSlope==-100);
  for(unsigned i=0;i<4;++i)assert(out.models[i].all.maxError==20 && out.models[i].valid);
  image[80]^=1;assert(!Decay::Record::decode(image,out,selected));
  Decay::Record::encode(in,4,image);assert(!Decay::Record::decode(image,out,selected));
  in.models[0].params.a=NAN;Decay::Record::encode(in,0,image);assert(!Decay::Record::decode(image,out,selected));
  in={};Decay::Record::encode(in,0,image);assert(Decay::Record::decode(image,out,selected));
  // Reject a CRC-valid but invalid model index before converting it to signed int.
  image[52]=0;image[53]=0;image[54]=0;image[55]=0x80;
  auto crc=Decay::Record::checksum(image.data(),image.size()-4);
  for(unsigned i=0;i<4;++i)image[image.size()-4+i]=uint8_t(crc>>(i*8));
  assert(!Decay::Record::decode(image,out,selected));
  // Immediate manual stop, before the microphone acquires a reading.
  auto spin=std::make_unique<Decay::Session>();auto work=std::make_unique<Decay::Workspace>();
  spin->launcherRpm=9000;spin->stopMs=100;spin->hasStop=true;
  auto brief=Decay::fitAllModels(*spin,*work);assert(brief.models[0].params.a>10);
  Decay::Record::encode(brief,0,image);assert(Decay::Record::decode(image,out,selected));
  brief.models[0].params.a+=1;Decay::Record::encode(brief,0,image);
  assert(!Decay::Record::decode(image,out,selected));
  std::cout<<"PASS: versioned result record round-trip and corruption rejection\n";
}

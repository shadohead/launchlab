#pragma once
#include "launch_motion.h"
#include "training.h"

// A pull's captured motion as Training marks it (training.h): the launcher's
// tilt from level at the end of the pull, and how far it turned from the
// first captured pose (up to half a second before the pull) to that end.
// A pull without a valid fused trace has no motion: its RPM alone.
namespace Training {
inline Launch measure(const LaunchMotion::Trace &trace,float rpm) {
  Launch out;out.rpm=rpm;
  if(!trace.valid() || !trace.fused || !trace.endLevel.valid())return out;
  LaunchMotion::Interpolated end;
  if(!LaunchMotion::interpolate(trace,int(trace.durationMs),end))return out;
  out.motion=true;out.tilt=trace.endLevel.degrees;
  out.turn=LaunchMotion::Quaternion::difference(trace.points[0].rotation(),end.q);
  return out;
}
}

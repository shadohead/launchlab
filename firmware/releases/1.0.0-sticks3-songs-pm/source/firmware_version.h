#pragma once

// Analysis Mode keeps its own version beside the firmware's. It is
// experimental (0.21.0): the finish forecast and Compare were judged on few
// launches, so its screens say so. 1.0-rc.5 was the last with the trained
// model; 2.0 has the one-law forecast and past spins (firmware 1.0.0).
#define LAUNCHLAB_ANALYSIS_VERSION "2.0-beta.1"
#define LAUNCHLAB_ANALYSIS_EXPERIMENTAL 1
// The production runtime: the PM VERSION line of LaunchLabMini.ino, which the
// release tools read (check_analysis_release.py keeps the two equal).
#define LAUNCHLAB_RUNTIME_PM "1.0.0-sticks3-songs-pm"

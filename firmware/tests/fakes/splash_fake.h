#pragma once
// Stand-ins for the sketch's splash screen, for harnesses that extract code
// around it. test_splash and check_splash_pipeline have the real one.
#include "../../LaunchLabMini/splash_image.h"
#include "../../LaunchLabMini/splash_show.h"

static struct {bool has=false;bool stored()const{return has;}}splashStore;
static Splash::Mode splashMode=Splash::Mode::Off;static SplashShow splashShow;static unsigned splashShows=0;
[[maybe_unused]] static Splash::Mode splashChoice(){return splashMode;}
[[maybe_unused]] static void showSplash(){++splashShows;}
template<class Snapshot> void tickSplash(uint32_t now,const Snapshot &){splashShow.ends(now,false);}

#pragma once
#include "palette.h"
#include "splash_image.h"
#include "splash_logo.h"

// The splash screen on the panel. Rows are pushed one at a time, straight to
// the panel: at boot nothing else is ready to draw on.
namespace SplashUI {
using Pixel=lgfx::rgb565_t;
// A row of a mask in `ink` over what the row holds.
inline void mask(uint16_t *row,int width,const SplashLogo::Mask &m,int left,int y,uint16_t ink) {
  if(y<0 || y>=m.height)return;
  const uint8_t *p=m.data+y*((m.width+1)/2);
  for(int x=0;x<m.width;++x) {
    const unsigned a=x&1?p[x/2]&15:p[x/2]>>4;const int at=left+m.x+x;
    if(a && at>=0 && at<width)row[at]=Palette::mix(row[at],ink,int(a),15);
  }
}
// The logo in the theme's colors: the mark over the wordmark, whose LAB takes
// the mark's color, as in brand/.
inline void logo(lgfx::LGFXBase &g,const Palette::Colors &c) {
  constexpr int GAP=20,WORD=119,MARK=92;
  const int width=int(Splash::WIDTH),height=SplashLogo::MARK.height+GAP+SplashLogo::LAUNCH.height,top=(int(Splash::HEIGHT)-height)/2;
  for(int y=0;y<int(Splash::HEIGHT);++y) {
    uint16_t row[Splash::WIDTH];for(auto &p:row)p=c.background;
    const int word=y-top-SplashLogo::MARK.height-GAP;
    mask(row,width,SplashLogo::MARK,(width-MARK)/2,y-top,c.accent);
    mask(row,width,SplashLogo::LAUNCH,(width-WORD)/2,word,c.text);
    mask(row,width,SplashLogo::LAB,(width-WORD)/2,word,c.accent);
    g.pushImage(0,y,width,1,reinterpret_cast<const Pixel *>(row));
  }
}
// The player's picture.
inline void picture(lgfx::LGFXBase &g,const Splash::Image &image) {
  uint16_t palette[Splash::MAX_COLORS];
  for(unsigned i=0;i<image.colors;++i)palette[i]=image.color(i);
  for(unsigned y=0;y<Splash::HEIGHT;++y) {
    uint16_t row[Splash::WIDTH];const uint8_t *from=image.row(y);
    for(unsigned x=0;x<Splash::WIDTH;++x)row[x]=palette[from[x]];
    g.pushImage(0,int(y),int(Splash::WIDTH),1,reinterpret_cast<const Pixel *>(row));
  }
}
}

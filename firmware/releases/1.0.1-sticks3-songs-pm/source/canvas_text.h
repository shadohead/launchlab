#pragma once
#include <cstddef>
#include <cstdint>
#include <M5GFX.h>

// Text drawn straight into the UI canvas (1.0.0, speed). M5GFX draws a glyph
// as one rectangle per run of equal pixels, background runs included, and
// every rectangle goes through a clip test, a virtual call and a row copy: a
// text page of 200 characters is some 10,000 rectangles of one to six pixels,
// most of the time it takes to compose the page. Here the same glyphs are
// written pixel by pixel. The pixels are the library's, background included
// (tests/check_ui_render.py runs ui_render --text, which compares every glyph,
// and its pinned frames compare every page), so nothing that draws text
// changes: begin() puts these
// fonts in the library's font table, which drawString(text,x,y,font) reads.
// Anything but plain text wholly inside the canvas (another canvas or the
// panel, a scaled style, a clip that cuts the glyph) goes to the library.
#if defined(ESP_PLATFORM) && defined(__GNUC__) && !defined(__clang__)
#define CANVAS_TEXT_OPTIMIZE 1
#pragma GCC push_options
#pragma GCC optimize("O2")
#endif
namespace CanvasText {
struct Target {const lgfx::LGFXBase *canvas=nullptr;uint16_t *pixels=nullptr;int width=0,height=0;};
inline Target target;
struct Pen {uint16_t *at=nullptr;int stride=0;uint16_t color[2]={};bool fill=false;};
// Where a w x h glyph at x,y starts, or false when the library must draw it.
inline bool pen(Pen &out,lgfx::LGFXBase *g,int x,int y,int w,int h,const lgfx::TextStyle *style) {
  if(g!=target.canvas || !target.pixels || style->size_x!=1 || style->size_y!=1)return false;
  int32_t cx,cy,cw,ch;g->getClipRect(&cx,&cy,&cw,&ch);
  if(x<cx || y<cy || x+w>cx+cw || y+h>cy+ch || x<0 || y<0 || x+w>target.width || y+h>target.height)return false;
  auto *cc=g->getColorConverter();
  out.at=target.pixels+size_t(y)*target.width+x;out.stride=target.width;
  out.color[0]=uint16_t(cc->convert(style->back_rgb888));out.color[1]=uint16_t(cc->convert(style->fore_rgb888));
  out.fill=style->back_rgb888!=style->fore_rgb888;
  return true;
}
inline void put(uint16_t &pixel,bool ink,const Pen &p){if(ink)pixel=p.color[1];else if(p.fill)pixel=p.color[0];}
// Font 0/1: one byte per column, the low bit on top; blank columns to the right.
struct Small:lgfx::GLCDfont {
  using lgfx::GLCDfont::GLCDfont;
  explicit Small(const lgfx::GLCDfont &f):lgfx::GLCDfont(f){}
  size_t drawChar(lgfx::LGFXBase *g,int32_t x,int32_t y,uint16_t c,const lgfx::TextStyle *style,lgfx::FontMetrics *m,int32_t &filled)const override {
    const uint8_t *info=widthtbl; // first, last, bytes per glyph
    const unsigned columns=info[2];Pen p;
    if(c<info[0] || c>info[1] || (c>=176 && !style->cp437) || height>8 || columns>width || !pen(p,g,x,y,width,height,style))
      return lgfx::GLCDfont::drawChar(g,x,y,c,style,m,filled);
    const uint8_t *glyph=chartbl+(c-info[0])*columns;
    for(unsigned i=0;i<width;++i) {
      const unsigned bits=i<columns?glyph[i]:0;
      uint16_t *at=p.at+i;
      for(unsigned j=0;j<height;++j,at+=p.stride)put(*at,(bits>>j)&1,p);
    }
    return width;
  }
};
// Font 2: rows of bits, the high bit on the left; the last column is blank.
struct Medium:lgfx::BMPfont {
  explicit Medium(const lgfx::BMPfont &f):lgfx::BMPfont(f){}
  size_t drawChar(lgfx::LGFXBase *g,int32_t x,int32_t y,uint16_t c,const lgfx::TextStyle *style,lgfx::FontMetrics *m,int32_t &filled)const override {
    const unsigned index=uint16_t(c-0x20u);Pen p;
    if(index>=0x60u)return lgfx::BMPfont::drawChar(g,x,y,c,style,m,filled);
    const unsigned w=widthtbl[index];
    if(w<2 || !pen(p,g,x,y,w,height,style))return lgfx::BMPfont::drawChar(g,x,y,c,style,m,filled);
    const unsigned bytes=(w+6)>>3;
    const uint8_t *row=reinterpret_cast<const uint8_t *const *>(chartbl)[index];
    for(unsigned j=0;j<height;++j,row+=bytes,p.at+=p.stride) {
      for(unsigned i=0;i+1<w;++i)put(p.at[i],(row[i>>3]<<(i&7))&0x80,p);
      put(p.at[w-1],false,p);
    }
    return w;
  }
};
// Fonts 4 and 6 to 8: runs of up to 128 pixels that wrap from row to row.
struct Large:lgfx::RLEfont {
  explicit Large(const lgfx::RLEfont &f):lgfx::RLEfont(f){}
  size_t drawChar(lgfx::LGFXBase *g,int32_t x,int32_t y,uint16_t c,const lgfx::TextStyle *style,lgfx::FontMetrics *m,int32_t &filled)const override {
    const unsigned index=uint16_t(c-0x20u);Pen p;
    if(index>=0x60u)return lgfx::RLEfont::drawChar(g,x,y,c,style,m,filled);
    const unsigned w=widthtbl[index];
    if(!w || !pen(p,g,x,y,w,height,style))return lgfx::RLEfont::drawChar(g,x,y,c,style,m,filled);
    const uint8_t *runs=reinterpret_cast<const uint8_t *const *>(chartbl)[index];
    for(unsigned row=0,column=0;row<height;) {
      const unsigned run=*runs++;const bool ink=run&0x80;
      for(unsigned left=(run&0x7F)+1;left && row<height;) {
        const unsigned n=left<w-column?left:w-column;
        if(ink || p.fill){const uint16_t color=p.color[ink];for(uint16_t *at=p.at+column,*end=at+n;at<end;)*at++=color;}
        left-=n;column+=n;
        if(column==w){column=0;++row;p.at+=p.stride;}
      }
    }
    return w;
  }
};
// Draw text on `canvas` (16-bit, not rotated) here from now on. Call again
// after its buffer moves. The library still draws every other target.
inline void begin(lgfx::LGFX_Sprite &canvas) {
  static const Small small(fonts::Font0);static const Medium medium(fonts::Font2);
  static const Large font4(fonts::Font4),font6(fonts::Font6);
  target={};
  if(!canvas.getBuffer() || canvas.getColorDepth()!=16 || canvas.getRotation()!=0)return;
  target={&canvas,static_cast<uint16_t *>(canvas.getBuffer()),int(canvas.width()),int(canvas.height())};
  lgfx::fontdata[0]=lgfx::fontdata[1]=&small;lgfx::fontdata[2]=&medium;
  lgfx::fontdata[4]=&font4;lgfx::fontdata[6]=&font6;
}
}
#ifdef CANVAS_TEXT_OPTIMIZE
#pragma GCC pop_options
#endif

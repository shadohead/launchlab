#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>

// The splash screen (1.1.0, docs/FIRMWARE_SPLASH.md): what a LaunchLab shows
// for a moment as it starts. Off for a unit with no saved choice; LaunchLab
// is the logo in the theme's colors; Custom is a picture the player made on
// the web and sent over USB.
//
// A picture is the whole panel, 135 x 240, at one byte a pixel into a palette
// of up to 168 RGB565 colors: as many as fit the free 32 KB of the spiffs
// partition beside its header.
namespace Splash {
enum class Mode:uint8_t {Off,LaunchLab,Custom};
constexpr unsigned MODES=3;
constexpr bool valid(unsigned mode){return mode<MODES;}
constexpr const char *label(Mode m){return m==Mode::LaunchLab?"LaunchLab":m==Mode::Custom?"My picture":"Off";}
constexpr const char *name(Mode m){return m==Mode::LaunchLab?"launchlab":m==Mode::Custom?"custom":"off";}

constexpr unsigned WIDTH=135,HEIGHT=240,PIXELS=WIDTH*HEIGHT;
constexpr unsigned REGION_BYTES=0x8000,HEADER_BYTES=32,MAX_COLORS=(REGION_BYTES-HEADER_BYTES-PIXELS)/2;
static_assert(MAX_COLORS==168,"the site's palette (splash.ts) holds as many");
constexpr size_t imageBytes(unsigned colors){return size_t(colors)*2+PIXELS;}
constexpr size_t MAX_IMAGE_BYTES=imageBytes(MAX_COLORS);

// A picture's bytes: the palette (RGB565, low byte first), then the pixels
// row by row from the top left, each below `colors`.
struct Image {
  const uint8_t *bytes=nullptr;unsigned colors=0;
  explicit operator bool()const{return bytes!=nullptr;}
  uint16_t color(unsigned i)const{return uint16_t(bytes[2*i]|bytes[2*i+1]<<8);}
  const uint8_t *row(unsigned y)const{return bytes+2*colors+y*WIDTH;}
  // Whole and drawable, or empty: every pixel has a color.
  static Image of(const uint8_t *bytes,size_t n,unsigned colors) {
    if(!bytes || !colors || colors>MAX_COLORS || n!=imageBytes(colors))return {};
    for(size_t i=2*size_t(colors);i<n;++i)if(bytes[i]>=colors)return {};
    Image image;image.bytes=bytes;image.colors=colors;return image;
  }
};

// USB `D`: one request, sent as an effect is (fx_transfer.h): after
// SPLASH_READY, base64 lines each acknowledged with SPLASH_CHUNK, then a "."
// line. "LLS\1", op, mode, colors (16), the picture's length (32), the
// picture, and FNV-1a over everything before it. Put stores a picture and
// selects Custom; Select changes what is shown; Clear removes the picture.
struct Request {
  static constexpr uint32_t MAGIC=0x01534c4c;  // "LLS\1"
  static constexpr unsigned HEADER=12,TRAILER=4;
  static constexpr size_t MAX_BYTES=HEADER+MAX_IMAGE_BYTES+TRAILER,MAX_CHARS=(MAX_BYTES+2)/3*4;
  enum class Op:uint8_t {Put=1,Select=2,Clear=3};
  Op op=Op::Clear;Mode mode=Mode::Off;Image image;
  static const char *name(Op op){return op==Op::Put?"put":op==Op::Select?"select":"clear";}
  static uint32_t get32(const uint8_t *p){return uint32_t(p[0])|uint32_t(p[1])<<8|uint32_t(p[2])<<16|uint32_t(p[3])<<24;}
  static void put32(uint8_t *p,uint32_t v){for(unsigned i=0;i<4;++i)p[i]=uint8_t(v>>(8*i));}
  static uint32_t hash(const uint8_t *p,size_t n){uint32_t h=2166136261u;while(n--){h^=*p++;h*=16777619u;}return h;}
  // Encodes into `out`; the web builds the same frame.
  static size_t encode(Op op,Mode mode,const uint8_t *bytes,unsigned colors,uint8_t *out) {
    const size_t n=op==Op::Put?imageBytes(colors):0;
    put32(out,MAGIC);out[4]=uint8_t(op);out[5]=uint8_t(mode);out[6]=uint8_t(colors);out[7]=uint8_t(colors>>8);put32(out+8,uint32_t(n));
    if(n)std::memcpy(out+HEADER,bytes,n);
    put32(out+HEADER+n,hash(out,HEADER+n));
    return HEADER+n+TRAILER;
  }
  // The frame and what it asks for, a picture checked pixel by pixel.
  bool decode(const uint8_t *b,size_t n) {
    if(n<HEADER+TRAILER || get32(b)!=MAGIC || get32(b+n-TRAILER)!=hash(b,n-TRAILER))return false;
    const unsigned colors=unsigned(b[6]|b[7]<<8);const uint32_t length=get32(b+8);
    if(b[4]<1 || b[4]>3 || !valid(b[5]) || uint64_t(HEADER)+length+TRAILER!=n)return false;
    op=Op(b[4]);mode=Mode(b[5]);image={};
    if(op!=Op::Put)return !length && !colors && (op==Op::Select || mode==Mode::Off);
    image=Image::of(b+HEADER,length,colors);
    return mode==Mode::Custom && bool(image);
  }
};
}

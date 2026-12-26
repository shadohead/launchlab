#pragma once
#include "audio_metadata_store.h"
#include "splash_image.h"

// The player's splash picture, in the 32 KB of the spiffs partition between
// Analysis's sound details and the loaded effects (docs/FIRMWARE_FLASH_LAYOUT.md,
// kind 7), registered by the first save.
//
// A 32-byte header, then the picture (splash_image.h). A save erases the
// region, writes the picture, reads it back and writes the header last, so a
// save cut short leaves no picture and never half of one. Each flash
// operation is one sector, which the ADC's DMA ring rides (flash_log.h).
//
// Flash is any type with read, write and erase as in flash_log.h.
namespace Splash {
template<class Flash> class Store {
public:
  static constexpr uint32_t BASE=AudioMetadataStore::BASE+AudioMetadataStore::BYTES,SECTOR=FlashLayout::SECTOR;
  static constexpr uint16_t KIND=7;
  static constexpr uint32_t MAGIC=0x50534c4c;  // "LLSP"
  static_assert(BASE==0x0E8000 && BASE+REGION_BYTES==FlashLayout::EFFECTS_OFFSET,"the free range before the loaded effects");
  enum class Result:uint8_t {Ok,Unchanged,Unavailable,WriteFailed};
  // Finds the picture, if one was saved. False when the flash does not
  // answer or the partition has another layout: nothing can be saved then.
  bool open(Flash &flash) {
    flash_=&flash;have_=false;registered_=false;
    usable_=Calibration::Archive::openRegion(flash,KIND,BASE,REGION_BYTES,false,registered_);
    uint8_t h[HEADER_BYTES];
    if(!usable_ || !registered_)return usable_;
    if(!flash.read(BASE,h,sizeof(h)))return usable_=false;
    have_=decode(h,colors_,crc_);
    return true;
  }
  bool usable()const{return usable_;}
  bool stored()const{return have_;}
  unsigned colors()const{return have_?colors_:0;}
  uint32_t crc()const{return have_?crc_:0;}
  // The stored picture into `out` (MAX_IMAGE_BYTES), or an empty one if there
  // is none or it does not read back as it was saved.
  Image read(uint8_t *out)const {
    if(!have_ || !out)return {};
    const size_t n=imageBytes(colors_);
    if(!flash_->read(BASE+HEADER_BYTES,out,n) || FlashLayout::crc32(out,n)!=crc_)return {};
    return Image::of(out,n,colors_);
  }
  // `between` runs between flash operations.
  template<class Between> Result save(const Image &image,Between between) {
    if(!usable_ || !image)return Result::Unavailable;
    const size_t n=imageBytes(image.colors);const uint32_t crc=FlashLayout::crc32(image.bytes,n);
    if(have_ && crc==crc_ && image.colors==colors_ && Calibration::Archive::matches(*flash_,BASE+HEADER_BYTES,image.bytes,n))return Result::Unchanged;
    if(!registered_ && !Calibration::Archive::openRegion(*flash_,KIND,BASE,REGION_BYTES,true,registered_))return Result::Unavailable;
    have_=false;
    for(uint32_t at=0;at<REGION_BYTES;at+=SECTOR){if(!flash_->erase(BASE+at,SECTOR))return Result::WriteFailed;between();}
    for(size_t done=0;done<n;) {
      // Up to the end of a sector: the header shares the first one.
      const size_t k=std::min<size_t>(SECTOR-(HEADER_BYTES+done)%SECTOR,n-done);
      if(!flash_->write(BASE+HEADER_BYTES+uint32_t(done),image.bytes+done,k))return Result::WriteFailed;
      done+=k;between();
    }
    if(!Calibration::Archive::matches(*flash_,BASE+HEADER_BYTES,image.bytes,n))return Result::WriteFailed;
    uint8_t h[HEADER_BYTES];encode(h,image.colors,crc);
    if(!flash_->write(BASE,h,sizeof(h)) || !Calibration::Archive::matches(*flash_,BASE,h,sizeof(h)))return Result::WriteFailed;
    have_=true;colors_=image.colors;crc_=crc;return Result::Ok;
  }
  Result clear() {
    if(!usable_)return Result::Unavailable;
    // Also a header this boot did not take for one: nothing of the player's stays.
    if(registered_ && !flash_->erase(BASE,SECTOR)) {
      uint8_t h[HEADER_BYTES];unsigned colors;uint32_t crc;
      if(!flash_->read(BASE,h,sizeof(h)) || decode(h,colors,crc))return Result::WriteFailed;
    }
    have_=false;return Result::Ok;
  }
private:
  static void encode(uint8_t *h,unsigned colors,uint32_t crc) {
    std::memset(h,0xff,HEADER_BYTES);
    FlashLayout::put32(h,MAGIC);FlashLayout::put16(h+4,1);FlashLayout::put16(h+6,uint16_t(colors));
    FlashLayout::put16(h+8,WIDTH);FlashLayout::put16(h+10,HEIGHT);FlashLayout::put32(h+12,crc);
    FlashLayout::put32(h+HEADER_BYTES-4,FlashLayout::crc32(h,HEADER_BYTES-4));
  }
  static bool decode(const uint8_t *h,unsigned &colors,uint32_t &crc) {
    if(FlashLayout::get32(h)!=MAGIC || FlashLayout::get32(h+HEADER_BYTES-4)!=FlashLayout::crc32(h,HEADER_BYTES-4))return false;
    colors=FlashLayout::get16(h+6);crc=FlashLayout::get32(h+12);
    return FlashLayout::get16(h+4)==1 && colors && colors<=MAX_COLORS && FlashLayout::get16(h+8)==WIDTH && FlashLayout::get16(h+10)==HEIGHT;
  }
  Flash *flash_=nullptr;bool usable_=false,registered_=false,have_=false;
  unsigned colors_=0;uint32_t crc_=0;
};
}

#pragma once
#include "spin_history.h"

namespace SpinHistory {
// Reads one stored packet's spin: LLC8 and later, which is every release's
// (0.21.0 on), share one coding of the readings (analysis_calibration.h). The
// caller has checked its CRC; the bounds are still checked here, so a packet
// that is whole but wrong is refused and never read past its end.
inline bool decode(const uint8_t *data, size_t n, Spin &spin, LevelCrossing &level) {
  using FlashLayout::get32;
  if (n < Calibration::RAW_MIN || std::memcmp(data, "LLC", 3) || (data[3] != '8' && data[3] != '9' && data[3] != 'A'))
    return false;
  float launch;
  const uint32_t bits = get32(data + 8), duration = get32(data + 12), end = get32(data + 16), count = get32(data + 20);
  std::memcpy(&launch, &bits, 4);
  if (!(launch > 0 && launch <= 65535) || !duration || duration > LIMIT_MS || end > (data[3] == '8' ? 1u : 2u) ||
      count > Decay::MAX_SAMPLES)
    return false;
  spin.launchRpm = launch;
  spin.durationMs = duration;
  spin.end = End(end);
  std::fill(std::begin(spin.rpm), std::end(spin.rpm), 0);
  level.reset();
  uint16_t slice[(Decay::MAX_SAMPLES + POINTS - 1) / POINTS + 1];
  unsigned held = 0, point = 0;
  auto close = [&] {
    if (!held) return;
    std::nth_element(slice, slice + held / 2, slice + held);
    spin.rpm[point] = slice[held / 2];
    held = 0;
  };
  const uint8_t *p = data + Calibration::RAW_HEADER, *const last = data + n - 4;
  uint32_t ms = 0;
  for (unsigned i = 0; i < count; ++i) {
    uint32_t code = 0;
    unsigned shift = 0;
    do {
      if (p >= last || shift > 21) return false;
      code |= uint32_t(*p & 127) << shift;
      shift += 7;
    } while (*p++ & 128);
    if (last - p < 2) return false;
    const uint16_t rpm = FlashLayout::get16(p);
    p += 2;
    if ((code & 8) && p++ >= last) return false;  // a relative pitch reading's confidence
    ms += code >> 4;
    if (!rpm || (i && !(code >> 4)) || ms > LIMIT_MS + 1000) return false;
    if ((code & 1) || ms >= duration) continue;  // what the live filter refused stays out
    const unsigned at = unsigned(uint64_t(ms) * POINTS / duration);
    if (at != point) { close(); point = at; }
    if (held < sizeof(slice) / sizeof(slice[0])) slice[held++] = rpm;
    level.add(ms, rpm);
  }
  close();
  spin.levelAt = level.find(launch);
  // Off the curve: what the live filter let through and no Bey could have done.
  for (unsigned i = 0; i < POINTS; ++i)
    if (spin.rpm[i] && !level.possible(spin.at(i), spin.rpm[i])) spin.rpm[i] = 0;
  return true;
}

// The Spins list, newest first, in one PSRAM allocation that lasts while
// Analysis is open. The archive is read a little each loop pass, on the loop
// task that also writes it, so a read never meets a save; the sketch calls
// step() only while nothing is being measured, recorded or captured
// (LaunchLabMini.ino, tickSpinHistory).
class Store {
public:
  // Flash is read through a buffer on the stack: ESP-IDF reads into PSRAM by
  // taking a buffer of the read's size from the internal heap, which the mic
  // needs while Analysis is open.
  static constexpr unsigned CHUNK = 256, STEP_BYTES = 1024;
  // A read the flash refuses once says nothing about the spin.
  static constexpr unsigned READ_TRIES = 3;

  // Lists the archive and the spins that have not reached it yet. `unsaved`
  // is called with a function taking (stored sequence or 0, packet, bytes),
  // oldest first; the archive gives a new packet the next sequence. Spins
  // already read from flash are kept; those in RAM cost nothing to read again.
  template <class Flash, class Unsaved> void refresh(Flash &flash, Unsaved unsaved) {
    struct Want { uint32_t sequence, offset; size_t size; const uint8_t *packet; };
    Calibration::Archive::Index index;
    const bool readable = Calibration::Archive::scan(flash, index);
    if (readable != readable_) forget();  // an unread archive's numbers were guesses
    readable_ = readable;
    if (!readable) index.count = 0;
    // The newest KEEP, oldest first, in a ring.
    Want ring[KEEP];
    unsigned total = 0;
    uint32_t newest = 0;
    auto want = [&](const Want &w) { ring[total++ % KEEP] = w; newest = w.sequence; };
    for (unsigned i = 0; i < index.count; ++i)
      want({index.entries[i].sequence, index.entries[i].offset, index.entries[i].size, nullptr});
    // A save whose last check failed is in the archive and still held to be
    // tried again (Archive::append finds it there too): the same spin. A
    // packet ends in its own CRC, so its size and last bytes tell.
    auto landed = [&](const uint8_t *packet, size_t size) {
      if (!index.count || size < 4) return false;
      const auto &last = index.entries[index.count - 1];
      if (last.size != size) return false;
      uint8_t tail[4];
      for (unsigned k = 0; k < READ_TRIES; ++k)
        if (flash.read(last.offset + Calibration::Archive::HEADER_BYTES + size - 4, tail, 4))
          return !std::memcmp(tail, packet + size - 4, 4);
      return false;
    };
    unsaved([&](uint32_t sequence, const uint8_t *packet, size_t size) {
      if (!sequence && readable && landed(packet, size)) sequence = index.entries[index.count - 1].sequence;
      if (!sequence || !readable) { want({newest + 1, 0, size, packet}); return; }
      for (unsigned i = 0; i < std::min(total, KEEP); ++i)
        if (ring[i].sequence == sequence) ring[i].packet = packet;
    });
    const unsigned count = std::min(total, KEEP);
    bool used[KEEP] = {};
    uint8_t place[KEEP];
    for (unsigned i = 0; i < count; ++i) {
      place[i] = KEEP;
      const auto &w = ring[(total - 1 - i) % KEEP];
      for (unsigned k = 0; k < KEEP; ++k)
        if (!w.packet && !used[k] && pool_[k].sequence == w.sequence && pool_[k].state == State::Ready) {
          place[i] = uint8_t(k);
          used[k] = true;
          break;
        }
    }
    for (unsigned i = 0, k = 0; i < count; ++i) {
      const auto &w = ring[(total - 1 - i) % KEEP];
      if (place[i] == KEEP) {
        while (used[k]) ++k;
        used[k] = true;
        place[i] = uint8_t(k);
        pool_[k] = Spin{};
        pool_[k].sequence = w.sequence;
        if (w.packet) finish(pool_[k], w.packet, w.size);
      }
      from_[i] = {w.offset, uint32_t(w.size)};
    }
    std::copy(place, place + count, order_);
    count_ = count;
    listed_ = true;
    at_ = 0;
    reading_ = KEEP;
  }
  // Reads on for the first spin still waiting from `first` on, then the rest.
  // True when one is done: the page shows it.
  template <class Flash> bool step(Flash &flash, unsigned first = 0) {
    if (reading_ >= count_ || (at_ == 0 && reading_ != next(first))) {
      reading_ = next(first);
      at_ = crc_ = refused_ = 0;
      if (reading_ >= count_) return false;
    }
    auto &spin = pool_[order_[reading_]];
    const auto &from = from_[reading_];
    if (from.size > sizeof(packet_) || !from.size) return fail(spin);
    for (unsigned n = 0; n < STEP_BYTES && at_ < from.size; n += CHUNK) {
      uint8_t chunk[CHUNK];
      const unsigned bytes = std::min<unsigned>(CHUNK, from.size - at_);
      if (!flash.read(from.offset + Calibration::Archive::HEADER_BYTES + at_, chunk, bytes))
        return ++refused_ >= READ_TRIES && fail(spin);  // else the next pass reads on from here
      std::memcpy(packet_ + at_, chunk, bytes);
      // The last four bytes are the packet's own CRC.
      const unsigned body = std::min<unsigned>(bytes, from.size - 4 > at_ ? from.size - 4 - at_ : 0);
      crc_ = FlashLayout::crc32(chunk, body, crc_);
      at_ += bytes;
    }
    if (at_ < from.size) return false;
    if (crc_ != FlashLayout::get32(packet_ + from.size - 4)) return fail(spin);
    finish(spin, packet_, from.size);
    reading_ = KEEP;
    at_ = 0;
    return true;
  }
  unsigned count() const { return count_; }
  const Spin &spin(unsigned i) const { return pool_[order_[i]]; }
  bool waiting(unsigned i) const { return spin(i).state == State::Waiting; }
  bool listed() const { return listed_; }  // false: not looked at yet, so an empty list says nothing
  bool readable() const { return readable_; }

private:
  struct From { uint32_t offset, size; };
  void forget() { for (auto &s : pool_) s = Spin{}; }
  unsigned next(unsigned first) const {
    for (unsigned i = 0; i < count_; ++i) {
      const unsigned at = (first + i) % count_;
      if (waiting(at)) return at;
    }
    return KEEP;
  }
  bool fail(Spin &spin) {
    spin.state = State::Unreadable;
    reading_ = KEEP;
    at_ = 0;
    return true;
  }
  void finish(Spin &spin, const uint8_t *packet, size_t size) {
    spin.state = decode(packet, size, spin, level_) ? State::Ready : State::Unreadable;
  }
  Spin pool_[KEEP];
  uint8_t order_[KEEP] = {};
  From from_[KEEP] = {};
  unsigned count_ = 0, reading_ = KEEP;
  uint32_t at_ = 0, crc_ = 0, refused_ = 0;
  bool listed_ = false, readable_ = true;
  LevelCrossing level_;
  uint8_t packet_[Calibration::MAX_RAW_BYTES];
};
} // namespace SpinHistory

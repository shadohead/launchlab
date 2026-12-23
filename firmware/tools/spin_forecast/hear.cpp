// What Analysis would have heard of a recorded spin: the unit's own tracker,
// acquisition backfill, reading filter and sound metadata, run over a WAV from
// the moment the Bey left the launcher. mic_listener.h's follow() is the
// original; it needs the Arduino core, so its few lines are repeated here.
//
//   ffmpeg -i in.mov -ac 1 -ar 16000 -c:a pcm_s16le in.wav
//   c++ -std=c++17 -O2 -Ifirmware/LaunchLabMini firmware/tools/spin_forecast/hear.cpp -o hear
//   ./hear in.wav <release_s> <launch_rpm> <seconds> > launch.txt
//
// Output: one "R <arrival_ms> <time_ms> <rpm> <recovered> <confidence> <rejected>"
// line per reading, as scripts/replay_calibration.cpp takes them, then the
// first 30 s of sound metadata as "S <38 hex digits>" lines. A time is the centre
// of the 0.4 s window; an arrival is when its last sample was heard.
#include "mic_trace.h"
#include "analysis_rpm_filter.h"
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <vector>

static std::vector<int16_t> load(const char *path) {
  std::vector<int16_t> samples;
  FILE *file = fopen(path, "rb");
  char head[12];
  if (!file || fread(head, 1, 12, file) != 12 || memcmp(head, "RIFF", 4) || memcmp(head + 8, "WAVE", 4))
    return samples;
  bool format = false;
  char id[4];
  uint32_t size;
  while (fread(id, 1, 4, file) == 4 && fread(&size, 4, 1, file) == 1) {
    if (!memcmp(id, "fmt ", 4)) {
      uint8_t f[16];
      if (size < 16 || fread(f, 1, 16, file) != 16) break;
      uint16_t channels, bits;
      uint32_t rate;
      memcpy(&channels, f + 2, 2); memcpy(&rate, f + 4, 4); memcpy(&bits, f + 14, 2);
      format = channels == 1 && bits == 16 && rate == MicRpm::CAPTURE_HZ;
      fseek(file, long(size - 16 + (size & 1)), SEEK_CUR);
    } else if (!memcmp(id, "data", 4)) {
      if (!format) break;
      samples.resize(size / 2);
      samples.resize(fread(samples.data(), 2, samples.size(), file));
      break;
    } else fseek(file, long(size + (size & 1)), SEEK_CUR);
  }
  fclose(file);
  return samples;
}

int main(int argc, char **argv) {
  if (argc != 5) { fprintf(stderr, "usage: %s in.wav release_s launch_rpm seconds\n", argv[0]); return 2; }
  const auto samples = load(argv[1]);
  if (samples.empty()) { fprintf(stderr, "need mono 16-bit 16 kHz sound: %s\n", argv[1]); return 1; }
  const size_t from = size_t(atof(argv[2]) * MicRpm::CAPTURE_HZ);
  const size_t until = std::min(samples.size(), from + size_t(atof(argv[4]) * MicRpm::CAPTURE_HZ));
  auto space = std::make_unique<MicRpm::Space>();
  auto stream = std::make_unique<MicRpm::Stream>(space.get());
  stream->reset(float(atof(argv[3])), true);
  auto audio = std::make_unique<AudioMetadata::Recorder>();
  audio->reset(1);
  MicTrace::Follower follower(true);
  AnalysisMode::RpmFilter filter;
  struct Candidate { MicTrace::Step step; float hz, seconds; uint8_t cycles; };
  Candidate pending[2];
  unsigned used = 0, now = 0;
  auto publish = [&](const MicTrace::Step &s, float rpm, float seconds) {
    const auto raw = unsigned(std::lround(rpm));
    const float filtered = filter.update(s.pitchConfidence ? 0.f : rpm, seconds);
    const unsigned shown = s.pitchConfidence ? raw : unsigned(std::lround(filtered));
    const auto ms = unsigned(std::lround(MicTrace::Trace::seconds(s.index) * 1000));
    // The sketch stamps a step's sound at the end of its window (ingestMic).
    audio->add(ms + 200, now, s.audio);
    if (raw) printf("R %u %u %u %d %u %d\n", now, ms, raw, s.recovered || s.pitchConfidence, s.pitchConfidence, !shown);
  };
  auto flush = [&](bool confirmed) {
    for (unsigned i = 0; i < used; ++i) {
      auto &p = pending[i];
      p.step.recovered = confirmed;
      publish(p.step, confirmed ? p.hz * 60 / p.cycles : 0, p.seconds);
    }
    used = 0;
  };
  for (size_t at = from; at < until && !follower.done();) {
    MicRpm::Reading r;
    bool ready = false;
    at += stream->feed(samples.data() + at, until - at, r, ready);
    if (!ready) continue;
    now = unsigned((at - from) * 1000 / MicRpm::CAPTURE_HZ);
    auto step = follower.next(1, r, stream->seconds());
    step.audio = AudioMetadata::measure(r);
    const float seconds = stream->seconds();
    const bool candidate = r.reason == MicRpm::Reason::Acquiring && r.candidateCycles && r.candidateHz > 0;
    const float hz = candidate ? r.candidateHz : r.hz;
    const unsigned cycles = candidate ? r.candidateCycles : r.cycles;
    const bool continues = used && (candidate || r.valid) && cycles == pending[used - 1].cycles &&
                           seconds - pending[used - 1].seconds <= .201f && hz > 0 &&
                           std::fabs(std::log2(hz / pending[used - 1].hz)) < .15f;
    if (!continues || (candidate && used == 2)) flush(false);
    if (candidate) pending[used++] = {step, hz, seconds, r.candidateCycles};
    else {
      flush(r.valid);
      step.pitchConfidence = r.pitchConfidence;
      step.recovered = r.pitchConfidence != 0;
      publish(step, r.valid ? r.rpm : r.relativeRpm, seconds);
    }
  }
  for (unsigned i = 0; i < AudioMetadata::DENSE_RECORDS; ++i) {
    printf("S ");
    for (unsigned j = 0; j < AudioMetadata::RECORD_BYTES; ++j) printf("%02x", audio->row(i)[j]);
    printf("\n");
  }
}

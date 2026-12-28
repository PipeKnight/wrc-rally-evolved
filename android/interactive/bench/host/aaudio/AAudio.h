// A sound device that takes everything at once.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>
using aaudio_result_t = int32_t; using aaudio_stream_state_t = int32_t;
enum { AAUDIO_OK = 0, AAUDIO_ERROR_TIMEOUT = -885, AAUDIO_FORMAT_PCM_I16 = 1, AAUDIO_STREAM_STATE_PAUSING = 5, AAUDIO_STREAM_STATE_PAUSED = 6 };
struct AAudioStream { int64_t frames = 0; int size = 4096; };
struct AAudioStreamBuilder {};
inline int AAudio_createStreamBuilder(AAudioStreamBuilder **b) { *b = new AAudioStreamBuilder; return 0; }
inline void AAudioStreamBuilder_setFormat(AAudioStreamBuilder *, int) {}
inline void AAudioStreamBuilder_setChannelCount(AAudioStreamBuilder *, int) {}
inline void AAudioStreamBuilder_setSampleRate(AAudioStreamBuilder *, int) {}
inline int AAudioStreamBuilder_openStream(AAudioStreamBuilder *, AAudioStream **s) { *s = new AAudioStream; return 0; }
inline void AAudioStreamBuilder_delete(AAudioStreamBuilder *b) { delete b; }
inline int AAudioStream_requestStart(AAudioStream *) { return 0; }
inline int AAudioStream_requestPause(AAudioStream *) { return 0; }
inline int AAudioStream_getState(AAudioStream *) { return AAUDIO_STREAM_STATE_PAUSED; }
inline int AAudioStream_waitForStateChange(AAudioStream *, int, int *, int64_t) { return 0; }
inline int AAudioStream_getFramesPerBurst(AAudioStream *) { return 96; }
inline int AAudioStream_getBufferSizeInFrames(AAudioStream *s) { return s->size; }
inline int AAudioStream_setBufferSizeInFrames(AAudioStream *s, int n) { return s->size = n; }
inline int AAudioStream_getBufferCapacityInFrames(AAudioStream *s) { return s->size; }
inline int64_t AAudioStream_getFramesRead(AAudioStream *s) { return s->frames; }
inline int AAudioStream_getXRunCount(AAudioStream *) { return 0; }
// HOST_SOUND=FILE keeps what the game played: 48 kHz, two channels, 16 bit, no header.
inline int AAudioStream_write(AAudioStream *s, const void *pcm, int n, int64_t) {
    static std::FILE *file = std::getenv("HOST_SOUND") ? std::fopen(std::getenv("HOST_SOUND"), "wb") : nullptr;
    if (file) std::fwrite(pcm, 4, size_t(n), file);
    s->frames += n;
    return n;
}
inline int AAudioStream_close(AAudioStream *s) { delete s; return 0; }

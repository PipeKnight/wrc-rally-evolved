// Valid only from render ring startup to join, with no VU worker.
#pragma once

namespace ps2::gs::queue::serial_role {
using Count=unsigned long long;
inline __attribute__((visibility("hidden"))) bool enabled=false;
// Written only by the producer. Count payloads, not late stats queries.
inline __attribute__((visibility("hidden"))) Count transfers=0,words=0,gifs=0;
#ifdef TOCA_ROLE_SHADOW
inline Count roles=0,active=0,boxes=0;
#endif
void begin(bool);
void finish();
}

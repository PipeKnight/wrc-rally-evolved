/* Game-free Android input core. The event thread owns one Pad. Publish one
   snapshot per guest poll through the host's synchronized input queue. */
typedef unsigned char u8;
typedef long long Finger;
typedef struct { Finger id; int held, origin, amount; } Contact;
typedef struct { Contact steer, throttle, brake; } Pad;

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif

/* Coordinates are normalized to 0..10000 after applying display insets.
   A finger owns its initial control even when it moves across a zone. */
static int clamp(int x, int lo, int hi) {
    return x < lo ? lo : x > hi ? hi : x;
}

API void pad_cancel(Pad *p) {
    p->steer.held = p->brake.held = p->throttle.held = 0;
}

static Contact *owner(Pad *p, Finger id) {
    if (p->steer.held && p->steer.id == id) return &p->steer;
    if (p->throttle.held && p->throttle.id == id) return &p->throttle;
    if (p->brake.held && p->brake.id == id) return &p->brake;
    return 0;
}

/* Return 1 if consumed. The caller maps Android pointer IDs, never indices.
   Actions 0, 1, 2 are press, motion and release. Cancel all on pause or resize. */
API int pad_touch(Pad *p, Finger id, int action, int x, int y) {
    Contact *c = owner(p, id);
    if (action == 0) {
        if (c || x < 0 || x > 10000 || y < 3500 || y > 10000) return 0;
        c = x < 5000 ? &p->steer : x < 7500 ? &p->brake : &p->throttle;
        if (c->held) return 0;
        c->held = 1;
        c->origin = x;
        c->id = id;
    } else if (!c || (action != 1 && action != 2)) return 0;
    if (action == 2) {
        c->held = 0;
    } else if (c == &p->steer) {
        int dx = clamp(x, 0, 10000) - c->origin;
        c->amount = clamp(dx * 128 / 1800, -128, 127);
    } else {
        c->amount = (10000 - clamp(y, 4500, 10000)) * 255 / 5500;
    }
    return 1;
}

/* Merge before the existing per-game pressure and face button mapping.
   Steering byte 128 is neutral. Higher pedal pressure wins per axis. */
API void pad_merge(const Pad *p, u8 axes[3]) {
    if (p->steer.held) axes[0] = (u8)(128 + p->steer.amount);
    if (p->throttle.held && p->throttle.amount > axes[1]) axes[1] = (u8)p->throttle.amount;
    if (p->brake.held && p->brake.amount > axes[2]) axes[2] = (u8)p->brake.amount;
}

// There is no window on Linux: the pictures of a trial come from bench::shot.
#pragma once
#include <cstdint>
#include "../jni.h"
#define WINDOW_FORMAT_RGBX_8888 2
struct ANativeWindow {};
struct ANativeWindow_Buffer { int32_t width, height, stride, format; void *bits; };
inline int ANativeWindow_getWidth(ANativeWindow *) { return 0; }
inline int ANativeWindow_getHeight(ANativeWindow *) { return 0; }
inline int ANativeWindow_getFormat(ANativeWindow *) { return 0; }
inline int ANativeWindow_setBuffersGeometry(ANativeWindow *, int, int, int) { return -1; }
inline int ANativeWindow_lock(ANativeWindow *, ANativeWindow_Buffer *, void *) { return -1; }
inline int ANativeWindow_unlockAndPost(ANativeWindow *) { return -1; }
inline ANativeWindow *ANativeWindow_fromSurface(JNIEnv *, jobject) { return nullptr; }
inline void ANativeWindow_release(ANativeWindow *) {}

// The native side of TouchView.java. Include it once, in the Android driver.
#pragma once
#include "host.hpp"
#include <jni.h>

// A game of ../games brings its own buttons (../app/driver.cpp).
#ifndef TOUCH_BUTTONS
#define TOUCH_BUTTONS mobile::bindings(ARCHIVE_NAME)
#endif
namespace mobile {
inline Touch touch{ARCHIVE_NAME, TOUCH_BUTTONS};
}

#define TOUCH(type, name) extern "C" JNIEXPORT type JNICALL Java_org_pipeknight_mobile_TouchView_##name
TOUCH(void, configure)(JNIEnv *env, jclass, jstring text) {
    if (auto chars = env->GetStringUTFChars(text, nullptr)) {
        mobile::touch.configure(chars);
        env->ReleaseStringUTFChars(text, chars);
    }
}
TOUCH(void, area)(JNIEnv *, jclass, jfloat w, jfloat h, jfloat left, jfloat top, jfloat right, jfloat bottom) {
    mobile::touch.screen(w, h, left, top, right, bottom);
}
TOUCH(void, event)(JNIEnv *, jclass, jint action, jint id, jfloat x, jfloat y, jfloat pressure) {
    mobile::touch.event(action, id, x, y, pressure);
}
TOUCH(void, tilt)(JNIEnv *, jclass, jfloat radians) { mobile::touch.tilt(radians); }
// The controls' numbers go to `out`; the result is their labels, one per line.
TOUCH(jstring, widgets)(JNIEnv *env, jclass, jfloatArray out) {
    std::string labels;
    auto rows = mobile::touch.widgets(labels);
    if (rows.size() > size_t(env->GetArrayLength(out))) return env->NewStringUTF("");
    env->SetFloatArrayRegion(out, 0, jsize(rows.size()), rows.data());
    return env->NewStringUTF(labels.c_str());
}
#undef TOUCH

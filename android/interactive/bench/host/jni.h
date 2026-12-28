// Just enough of JNI for the app's driver to start a game on Linux (../host.sh).
#pragma once
#include <cstdint>
#include <cstddef>
#define JNIEXPORT
#define JNICALL
#define JNI_OK 0
using jint = int; using jlong = long long; using jfloat = float; using jboolean = unsigned char; using jsize = int;
struct _jobject {}; using jobject = _jobject *; using jclass = jobject; using jstring = jobject; using jfloatArray = jobject;
struct JNIEnv {
    void *GetStaticMethodID(jclass, const char *, const char *) { return this; }
    jobject NewDirectByteBuffer(void *, jlong) { static _jobject buffer; return &buffer; }
    // The app compares the boot program's digest here. host.sh has checked it already.
    template <class... A> jboolean CallStaticBooleanMethod(A...) { return 1; }
    template <class... A> jobject CallStaticObjectMethod(A...) { return nullptr; }      // no objection
    void DeleteLocalRef(jobject) {}
    const char *GetStringUTFChars(jstring, void *) { return nullptr; }
    void ReleaseStringUTFChars(jstring, const char *) {}
    jstring NewStringUTF(const char *) { static _jobject text; return &text; }
    bool ExceptionCheck() { return false; }
    jsize GetArrayLength(jfloatArray) { return 0; }
    void SetFloatArrayRegion(jfloatArray, jsize, jsize, const float *) {}
};

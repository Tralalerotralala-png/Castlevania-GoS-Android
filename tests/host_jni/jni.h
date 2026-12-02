// Minimal stand-in for the NDK's <jni.h>, used ONLY by tests/jni_bridge_host_test.cpp so the bridge's JNI entry
// points can be exercised on a Linux host. Never used by the Android build (the NDK supplies the real header).
#pragma once
#include <cstdint>
#include <string>
typedef int32_t jint; typedef int32_t jsize; typedef int64_t jlong; typedef float jfloat; typedef uint8_t jboolean;
struct _jobject {}; typedef _jobject* jobject; typedef _jobject* jclass;
struct _jlongArray : _jobject {}; typedef _jlongArray* jlongArray;
struct _jstring : _jobject { std::string text; explicit _jstring(std::string str) : text(str) {} }; typedef _jstring* jstring;
#define JNI_TRUE 1
#define JNI_FALSE 0
#define JNI_ERR (-1)
#define JNI_VERSION_1_6 0x00010006
#define JNIEXPORT __attribute__((visibility("default")))
#define JNICALL
struct JavaVM_ {}; typedef JavaVM_ JavaVM;
// The test provides these two members; the real JNIEnv has many more.
struct JNIEnv_ {
    jlongArray NewLongArray(jint n);
    void SetLongArrayRegion(jlongArray a, jint start, jint len, const jlong* buf);
    jsize GetStringUTFLength(jstring s);
    const char* GetStringUTFChars(jstring s, jboolean* isCopy);
    void ReleaseStringUTFChars(jstring s, const char* chars);
};
typedef JNIEnv_ JNIEnv;

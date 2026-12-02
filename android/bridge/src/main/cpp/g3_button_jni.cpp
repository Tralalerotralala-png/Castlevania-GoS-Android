#include "g3_button_registry.h"
#include <jni.h>
#include <string_view>

#if defined(_WIN32)
#define GOS_EXPORT extern "C" __declspec(dllexport)
#else
#define GOS_EXPORT extern "C" __attribute__((visibility("default")))
#endif

// Separate, opt-in, source-informed G3 input PROBE. This code neither executes
// original game functions nor creates an IL2CPP object. gameReady stays false.
namespace {
 gos::g3::ButtonRegistry registry;
 // Validate the JNI modified-UTF8 byte span and delegate to the same ASCII
 // name contract used by register_button; release even when rejected.
 template <typename Operation>
 jboolean named_lifecycle(JNIEnv* env, jstring name, Operation operation) {
     if (env == nullptr || name == nullptr) return JNI_FALSE;
     const jsize length = env->GetStringUTFLength(name);
     if (length < 1 || length > static_cast<jsize>(gos::g3::kG3MaxNameBytes))
         return JNI_FALSE;
     const char* chars = env->GetStringUTFChars(name, nullptr);
     if (chars == nullptr) return JNI_FALSE;
     const bool ok = operation(std::string_view(chars, static_cast<std::size_t>(length)));
     env->ReleaseStringUTFChars(name, chars);
     return ok ? JNI_TRUE : JNI_FALSE;
 }
}

GOS_EXPORT int gos_unity_bridge_g3_input_contract_version() noexcept { return 1; }
GOS_EXPORT int gos_unity_bridge_g3_named_lifecycle_version() noexcept { return 1; }

GOS_EXPORT JNIEXPORT jint JNICALL
Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3InputVersion(JNIEnv*, jclass) {
    return gos_unity_bridge_g3_input_contract_version();
}
GOS_EXPORT JNIEXPORT jint JNICALL
Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3NamedLifecycleVersion(JNIEnv*, jclass) {
    return gos_unity_bridge_g3_named_lifecycle_version();
}
GOS_EXPORT JNIEXPORT jint JNICALL
Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3RegisterButton(JNIEnv* env, jclass, jstring name) {
    if (env == nullptr || name == nullptr) return -1;
    const jsize size = env->GetStringUTFLength(name);
    if (size < 1 || size > static_cast<jsize>(gos::g3::kG3MaxNameBytes)) return -1;
    const char* utf = env->GetStringUTFChars(name, nullptr);
    if (utf == nullptr) return -1; // leave any pending JNI allocation exception alone
    const int id = registry.register_button(std::string_view(utf, static_cast<std::size_t>(size)));
    env->ReleaseStringUTFChars(name, utf);
    return id;
}
GOS_EXPORT JNIEXPORT jboolean JNICALL
Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3BeginFrame(JNIEnv*, jclass, jint frame, jfloat time_seconds) {
    return registry.begin_frame(frame, time_seconds) ? JNI_TRUE : JNI_FALSE;
}
GOS_EXPORT JNIEXPORT jboolean JNICALL
Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3ButtonDown(JNIEnv*, jclass, jint id) {
    return registry.set_button_down(id) ? JNI_TRUE : JNI_FALSE;
}
GOS_EXPORT JNIEXPORT jboolean JNICALL
Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3ButtonUp(JNIEnv*, jclass, jint id) {
    return registry.set_button_up(id) ? JNI_TRUE : JNI_FALSE;
}
GOS_EXPORT JNIEXPORT jboolean JNICALL
Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3NamedButtonDown(JNIEnv* env, jclass, jstring name) {
    return named_lifecycle(env, name, [](std::string_view key) { return registry.set_named_button_down(key); });
}
GOS_EXPORT JNIEXPORT jboolean JNICALL
Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3NamedButtonUp(JNIEnv* env, jclass, jstring name) {
    return named_lifecycle(env, name, [](std::string_view key) { return registry.set_named_button_up(key); });
}
GOS_EXPORT JNIEXPORT jboolean JNICALL
Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3NamedButtonExit(JNIEnv* env, jclass, jstring name) {
    return named_lifecycle(env, name, [](std::string_view key) { return registry.set_named_button_exit(key); });
}
GOS_EXPORT JNIEXPORT jint JNICALL
Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3CancelButtons(JNIEnv*, jclass) {
    return registry.cancel_all();
}
GOS_EXPORT JNIEXPORT jboolean JNICALL
Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3ResetButtons(JNIEnv*, jclass) {
    return registry.reset() ? JNI_TRUE : JNI_FALSE;
}
GOS_EXPORT JNIEXPORT jlongArray JNICALL
Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3ButtonSnapshot(JNIEnv* env, jclass, jint id) {
    if (env == nullptr) return nullptr;
    const auto s = registry.snapshot(id);
    const jlong values[gos::g3::kG3ButtonSnapshotLength] = {
        s.exists ? 1 : 0,
        s.pressed ? 1 : 0,
        s.button_down ? 1 : 0,
        s.button_up ? 1 : 0,
        s.pressed_frame,
        s.released_frame,
        s.clock_frame,
        s.clock_ready ? 1 : 0,
        s.rejected,
        s.registered_count,
        s.pressed_time_millis,
    };
    jlongArray out = env->NewLongArray(gos::g3::kG3ButtonSnapshotLength);
    if (out != nullptr) env->SetLongArrayRegion(out, 0, gos::g3::kG3ButtonSnapshotLength, values);
    return out;
}

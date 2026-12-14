#include <jni.h>
#include "touch_contract.h"
#include "multitouch_contract.h"
#if defined(_WIN32)
#define GOS_EXPORT extern "C" __declspec(dllexport)
#else
#define GOS_EXPORT extern "C" __attribute__((visibility("default")))
#endif
// Private-independent bridge diagnostics only; no IL2CPP payload or game assets.
namespace { gos::TouchContract touch_state; gos::MultiTouchContract multi_touch_state; }

// JNI entry points are normally called with a live JNIEnv, but keeping the
// guard at the native boundary makes malformed/partially initialised callers
// fail closed instead of dereferencing a null function table.  The bridge has
// no JNI string or input-array parameters; all input bounds are enforced by
// the independent touch contracts before state is changed.
template <typename Fill>
jlongArray make_snapshot(JNIEnv* env, jint length, Fill fill) noexcept {
    if (env == nullptr || length <= 0 ||
        length > gos::kMultiTouchSnapshotLength) return nullptr;
    jlong values[gos::kMultiTouchSnapshotLength]{};
    fill(values);
    jlongArray result = env->NewLongArray(length);
    if (result == nullptr) return nullptr;
    env->SetLongArrayRegion(result, 0, length, values);
    return result;
}

GOS_EXPORT int gos_unity_bridge_abi_version() noexcept { return 1; }
GOS_EXPORT int gos_unity_bridge_game_ready() noexcept { return 0; }
GOS_EXPORT int gos_unity_bridge_touch_contract_version() noexcept { return 1; }
GOS_EXPORT int gos_unity_bridge_multitouch_contract_version() noexcept { return 1; }
GOS_EXPORT jint JNI_OnLoad(JavaVM* vm, void*) {
    if (vm == nullptr) return JNI_ERR;
    return JNI_VERSION_1_6;
}
GOS_EXPORT JNIEXPORT jint JNICALL Java_org_gosrecomp_unitybridge_NativeBridge_nativeAbiVersion(JNIEnv*, jclass) {
    return gos_unity_bridge_abi_version();
}
GOS_EXPORT JNIEXPORT jboolean JNICALL Java_org_gosrecomp_unitybridge_NativeBridge_nativeGameReady(JNIEnv*, jclass) {
    return JNI_FALSE;
}
GOS_EXPORT JNIEXPORT jint JNICALL Java_org_gosrecomp_unitybridge_NativeBridge_nativeTouchContractVersion(JNIEnv*, jclass) {
    return gos_unity_bridge_touch_contract_version();
}
GOS_EXPORT JNIEXPORT jboolean JNICALL Java_org_gosrecomp_unitybridge_NativeBridge_nativeRecordTouch(JNIEnv*, jclass, jint phase, jint pointer, jfloat x, jfloat y) {
    return touch_state.record(phase, pointer, x, y) ? JNI_TRUE : JNI_FALSE;
}
GOS_EXPORT JNIEXPORT jlongArray JNICALL Java_org_gosrecomp_unitybridge_NativeBridge_nativeTouchSnapshot(JNIEnv* env, jclass) {
    const auto s = touch_state.snapshot();
    return make_snapshot(env, 8, [&](jlong* values) {
        values[0] = s.downs;
        values[1] = s.ups;
        values[2] = s.moves;
        values[3] = s.cancels;
        values[4] = s.rejected;
        values[5] = s.active_pointer;
        values[6] = s.last_x_milli;
        values[7] = s.last_y_milli;
    });
}
// Multi-pointer input (multitouch contract v1). Additive: the single-pointer touch contract above is unchanged.
GOS_EXPORT JNIEXPORT jint JNICALL Java_org_gosrecomp_unitybridge_NativeBridge_nativeMultiTouchContractVersion(JNIEnv*, jclass) {
    return gos_unity_bridge_multitouch_contract_version();
}
GOS_EXPORT JNIEXPORT jboolean JNICALL Java_org_gosrecomp_unitybridge_NativeBridge_nativeRecordMultiTouch(JNIEnv*, jclass, jint phase, jint pointer, jfloat x, jfloat y) {
    return multi_touch_state.record(phase, pointer, x, y) ? JNI_TRUE : JNI_FALSE;
}
GOS_EXPORT JNIEXPORT jint JNICALL Java_org_gosrecomp_unitybridge_NativeBridge_nativeCancelAllTouches(JNIEnv*, jclass) {
    return multi_touch_state.cancel_all();
}
GOS_EXPORT JNIEXPORT jlongArray JNICALL Java_org_gosrecomp_unitybridge_NativeBridge_nativeMultiTouchSnapshot(JNIEnv* env, jclass) {
    const auto s = multi_touch_state.snapshot();
    return make_snapshot(env, gos::kMultiTouchSnapshotLength, [&](jlong* values) {
        gos::flatten_multitouch_snapshot(s, values);
    });
}

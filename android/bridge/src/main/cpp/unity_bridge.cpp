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
    const jlong values[8] = {s.downs, s.ups, s.moves, s.cancels, s.rejected, s.active_pointer, s.last_x_milli, s.last_y_milli};
    jlongArray result = env->NewLongArray(8);
    if (result != nullptr) env->SetLongArrayRegion(result, 0, 8, values);
    return result;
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
    jlong values[gos::kMultiTouchSnapshotLength];
    gos::flatten_multitouch_snapshot(s, values);
    jlongArray result = env->NewLongArray(gos::kMultiTouchSnapshotLength);
    if (result != nullptr) env->SetLongArrayRegion(result, 0, gos::kMultiTouchSnapshotLength, values);
    return result;
}

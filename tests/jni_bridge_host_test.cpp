// Host-side test: calls the bridge's real JNI entry points through a fake JNIEnv (stand-in jni.h in tests/host_jni).
#include <jni.h>
#include <cstdio>
#include <cstdlib>
#include <vector>
#define CHECK(e) do { if (!(e)) { std::fprintf(stderr, "CHECK failed: %s at %d\n", #e, __LINE__); std::abort(); } } while (0)

static std::vector<jlong> g_array;
jlongArray JNIEnv_::NewLongArray(jint n) { g_array.assign(static_cast<size_t>(n), -7); return reinterpret_cast<jlongArray>(&g_array); }
void JNIEnv_::SetLongArrayRegion(jlongArray, jint start, jint len, const jlong* buf) {
    for (jint i = 0; i < len; ++i) g_array[static_cast<size_t>(start + i)] = buf[i];
}

extern "C" {
int gos_unity_bridge_multitouch_contract_version();
jint Java_org_gosrecomp_unitybridge_NativeBridge_nativeMultiTouchContractVersion(JNIEnv*, jclass);
jboolean Java_org_gosrecomp_unitybridge_NativeBridge_nativeRecordMultiTouch(JNIEnv*, jclass, jint, jint, jfloat, jfloat);
jint Java_org_gosrecomp_unitybridge_NativeBridge_nativeCancelAllTouches(JNIEnv*, jclass);
jlongArray Java_org_gosrecomp_unitybridge_NativeBridge_nativeMultiTouchSnapshot(JNIEnv*, jclass);
jint Java_org_gosrecomp_unitybridge_NativeBridge_nativeTouchContractVersion(JNIEnv*, jclass);
jboolean Java_org_gosrecomp_unitybridge_NativeBridge_nativeRecordTouch(JNIEnv*, jclass, jint, jint, jfloat, jfloat);
jlongArray Java_org_gosrecomp_unitybridge_NativeBridge_nativeTouchSnapshot(JNIEnv*, jclass);
}

#define N(name) Java_org_gosrecomp_unitybridge_NativeBridge_##name
int main() {
    JNIEnv env; jclass cls = nullptr;
    // Null JNIEnv guards must fail closed without touching bridge state.
    CHECK(N(nativeTouchSnapshot)(nullptr, cls) == nullptr);
    CHECK(N(nativeMultiTouchSnapshot)(nullptr, cls) == nullptr);
    CHECK(gos_unity_bridge_multitouch_contract_version() == 1);
    CHECK(N(nativeMultiTouchContractVersion)(&env, cls) == 1);
    CHECK(N(nativeTouchContractVersion)(&env, cls) == 1);          // v1 contract number must not change

    // Joystick finger (id 0) and button finger (id 3) down at once.
    CHECK(N(nativeRecordMultiTouch)(&env, cls, 0, 0, 120.f, 340.f) == JNI_TRUE);
    CHECK(N(nativeRecordMultiTouch)(&env, cls, 0, 3, 1800.f, 900.f) == JNI_TRUE);
    CHECK(N(nativeRecordMultiTouch)(&env, cls, 2, 0, 130.f, 350.f) == JNI_TRUE);
    CHECK(N(nativeRecordMultiTouch)(&env, cls, 0, 3, 1.f, 1.f) == JNI_FALSE);   // duplicate DOWN
    jlongArray arr = N(nativeMultiTouchSnapshot)(&env, cls);
    CHECK(arr != nullptr && g_array.size() == 72);
    CHECK(g_array[0] == 2 && g_array[1] == 0 && g_array[2] == 1 && g_array[3] == 0 && g_array[4] == 1);
    CHECK(g_array[5] == 2 && g_array[6] == ((1 << 0) | (1 << 3)) && g_array[7] == 10);
    CHECK(g_array[8 + 0] == 130000 && g_array[8 + 3] == 1800000);
    CHECK(g_array[8 + 32 + 0] == 350000 && g_array[8 + 32 + 3] == 900000);
    CHECK(g_array[8 + 1] == 0 && g_array[8 + 32 + 1] == 0);

    // App pause: everything is released as CANCEL, and the count comes back through JNI.
    CHECK(N(nativeCancelAllTouches)(&env, cls) == 2);
    N(nativeMultiTouchSnapshot)(&env, cls);
    CHECK(g_array[3] == 2 && g_array[5] == 0 && g_array[6] == 0 && g_array[8] == 0 && g_array[8 + 3] == 0);
    CHECK(N(nativeCancelAllTouches)(&env, cls) == 0);

    // The single-pointer v1 contract keeps its own, independent state and 8-value layout.
    CHECK(N(nativeRecordTouch)(&env, cls, 0, 7, 10.f, 20.f) == JNI_TRUE);
    CHECK(N(nativeRecordTouch)(&env, cls, 0, 8, 10.f, 20.f) == JNI_FALSE);     // second finger still rejected on v1
    N(nativeTouchSnapshot)(&env, cls);
    CHECK(g_array.size() == 8 && g_array[0] == 1 && g_array[4] == 1 && g_array[5] == 7);
    N(nativeMultiTouchSnapshot)(&env, cls);
    CHECK(g_array[0] == 2);                                                      // v2 state untouched by v1 calls
    std::puts("jni harness: all checks passed");
    return 0;
}

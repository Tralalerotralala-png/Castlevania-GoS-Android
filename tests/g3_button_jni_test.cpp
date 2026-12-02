#include <jni.h>
#include <cstdio>
#include <cstdlib>
#include <limits>
#include <thread>
#include <vector>
#define CHECK(e) do { if (!(e)) { std::fprintf(stderr,"FAIL %s:%d: %s\n",__FILE__,__LINE__,#e); std::abort(); } } while (0)
static std::vector<jlong> g_array;
jlongArray JNIEnv_::NewLongArray(jint n) { g_array.assign(static_cast<size_t>(n), -777); return reinterpret_cast<jlongArray>(&g_array); }
void JNIEnv_::SetLongArrayRegion(jlongArray, jint start, jint n, const jlong* p) {
    for (jint i=0;i<n;++i)g_array[static_cast<size_t>(start+i)]=p[i];
}
jsize JNIEnv_::GetStringUTFLength(jstring s) { return static_cast<jsize>(s->text.size()); }
const char* JNIEnv_::GetStringUTFChars(jstring s, jboolean*) { return s->text.c_str(); }
void JNIEnv_::ReleaseStringUTFChars(jstring, const char*) {}

extern "C" {
int gos_unity_bridge_g3_input_contract_version();
int gos_unity_bridge_g3_named_lifecycle_version();
jint Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3InputVersion(JNIEnv*,jclass);
jint Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3RegisterButton(JNIEnv*,jclass,jstring);
jboolean Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3BeginFrame(JNIEnv*,jclass,jint,jfloat);
jboolean Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3ButtonDown(JNIEnv*,jclass,jint);
jboolean Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3ButtonUp(JNIEnv*,jclass,jint);
jint Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3NamedLifecycleVersion(JNIEnv*,jclass);
jboolean Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3NamedButtonDown(JNIEnv*,jclass,jstring);
jboolean Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3NamedButtonUp(JNIEnv*,jclass,jstring);
jboolean Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3NamedButtonExit(JNIEnv*,jclass,jstring);
jint Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3CancelButtons(JNIEnv*,jclass);
jboolean Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3ResetButtons(JNIEnv*,jclass);
jlongArray Java_org_gosrecomp_unitybridge_NativeBridge_nativeG3ButtonSnapshot(JNIEnv*,jclass,jint);
}
#define N(name) Java_org_gosrecomp_unitybridge_NativeBridge_##name
int main() {
    JNIEnv env; jclass cls = nullptr;
    CHECK(gos_unity_bridge_g3_input_contract_version() == 1);
    CHECK(N(nativeG3InputVersion)(&env,cls)==1);
    _jstring attack("probe:attack");_jstring jump("probe:jump");
    _jstring invalid("\xC3\xA9");_jstring excessive(std::string(65,'x'));
    CHECK(N(nativeG3RegisterButton)(&env,cls,&attack)==0);
    CHECK(N(nativeG3RegisterButton)(&env,cls,&jump)==1);
    CHECK(N(nativeG3RegisterButton)(&env,cls,&attack)==0);
    CHECK(N(nativeG3RegisterButton)(&env,cls,&invalid)==-1);
    CHECK(N(nativeG3RegisterButton)(&env,cls,&excessive)==-1);
    CHECK(N(nativeG3RegisterButton)(&env,cls,nullptr)==-1);
    CHECK(N(nativeG3ButtonDown)(&env,cls,0)==JNI_FALSE); // no clock
    CHECK(N(nativeG3BeginFrame)(&env,cls,100,1.25f)==JNI_TRUE);
    CHECK(N(nativeG3BeginFrame)(&env,cls,100,1.25f)==JNI_FALSE);
    CHECK(N(nativeG3ButtonDown)(&env,cls,0)==JNI_TRUE);
    CHECK(N(nativeG3ButtonDown)(&env,cls,1)==JNI_TRUE);
    CHECK(N(nativeG3ButtonDown)(&env,cls,1)==JNI_FALSE);
    CHECK(N(nativeG3ButtonSnapshot)(&env,cls,0)!=nullptr);
    CHECK(g_array.size()==11 && g_array[0]==1 && g_array[1]==1 && g_array[2]==0);
    CHECK(g_array[4]==100 && g_array[6]==100 && g_array[7]==1 && g_array[9]==2 && g_array[10]==1250);
    CHECK(N(nativeG3BeginFrame)(&env,cls,101,1.30f)==JNI_TRUE);
    N(nativeG3ButtonSnapshot)(&env,cls,0);
    CHECK(g_array[2]==1 && g_array[3]==0);
    CHECK(N(nativeG3ButtonUp)(&env,cls,0)==JNI_TRUE);
    CHECK(N(nativeG3ButtonUp)(&env,cls,0)==JNI_FALSE);
    CHECK(N(nativeG3BeginFrame)(&env,cls,102,1.35f)==JNI_TRUE);
    N(nativeG3ButtonSnapshot)(&env,cls,0);
    CHECK(g_array[1]==0 && g_array[3]==1 && g_array[5]==101);
    CHECK(N(nativeG3CancelButtons)(&env,cls)==1); // attack still down
    N(nativeG3ButtonSnapshot)(&env,cls,1);
    CHECK(g_array[1]==0 && g_array[3]==0);
    bool off_main_succeeded = true;
    std::thread other([&]{off_main_succeeded = N(nativeG3BeginFrame)(&env,cls,103,1.40f);});
    other.join();CHECK(!off_main_succeeded);
    CHECK(N(nativeG3ResetButtons)(&env,cls)==JNI_TRUE);
    N(nativeG3ButtonSnapshot)(&env,cls,0);
    CHECK(g_array[0]==0 && g_array[7]==0 && g_array[9]==0);
    CHECK(N(nativeG3RegisterButton)(&env,cls,&attack)==0);
    // Independently versioned, source-informed MobileInput named-button API.
    CHECK(gos_unity_bridge_g3_named_lifecycle_version() == 1);
    CHECK(N(nativeG3NamedLifecycleVersion)(&env, cls) == 1);
    CHECK(N(nativeG3InputVersion)(&env, cls) == 1); // original G3 contract unchanged
    CHECK(N(nativeG3ResetButtons)(&env,cls) == JNI_TRUE);
    _jstring auto_name("probe:auto");
    _jstring never_name("probe:never");
    _jstring empty_name("");
    CHECK(N(nativeG3NamedButtonDown)(&env,cls,&auto_name) == JNI_FALSE); // clock required
    CHECK(N(nativeG3BeginFrame)(&env,cls,200,2.0f) == JNI_TRUE);
    CHECK(N(nativeG3NamedButtonDown)(&env,cls,&auto_name) == JNI_TRUE);
    CHECK(N(nativeG3RegisterButton)(&env,cls,&auto_name) == 0); // auto registered
    CHECK(N(nativeG3NamedButtonDown)(&env,cls,&auto_name) == JNI_TRUE); // idempotent
    N(nativeG3ButtonSnapshot)(&env,cls,0);
    CHECK(g_array[0] == 1 && g_array[1] == 1 && g_array[4] == 200 && g_array[9] == 1);
    CHECK(N(nativeG3BeginFrame)(&env,cls,201,2.05f) == JNI_TRUE);
    CHECK(N(nativeG3NamedButtonUp)(&env,cls,&auto_name) == JNI_TRUE);
    CHECK(N(nativeG3NamedButtonUp)(&env,cls,&auto_name) == JNI_TRUE); // no-op accepted
    CHECK(N(nativeG3BeginFrame)(&env,cls,202,2.10f) == JNI_TRUE);
    N(nativeG3ButtonSnapshot)(&env,cls,0);
    CHECK(g_array[1] == 0 && g_array[3] == 1 && g_array[5] == 201);
    CHECK(N(nativeG3NamedButtonExit)(&env,cls,&never_name) == JNI_TRUE);
    CHECK(N(nativeG3RegisterButton)(&env,cls,&never_name) == 1);
    CHECK(N(nativeG3NamedButtonDown)(&env,cls,&auto_name) == JNI_TRUE);
    CHECK(N(nativeG3NamedButtonExit)(&env,cls,&auto_name) == JNI_TRUE);
    N(nativeG3ButtonSnapshot)(&env,cls,0);
    CHECK(g_array[1] == 0 && g_array[5] == -5);
    CHECK(N(nativeG3NamedButtonDown)(&env,cls,&empty_name) == JNI_FALSE);
    CHECK(N(nativeG3NamedButtonUp)(&env,cls,&invalid) == JNI_FALSE);
    CHECK(N(nativeG3NamedButtonExit)(&env,cls,&excessive) == JNI_FALSE);
    CHECK(N(nativeG3NamedButtonDown)(&env,cls,nullptr) == JNI_FALSE);
    N(nativeG3ButtonSnapshot)(&env,cls,0);
    CHECK(g_array[9] == 2);
    bool name_offthread = true;
    std::thread named_other([&]{ name_offthread = N(nativeG3NamedButtonDown)(&env,cls,&auto_name); });
    named_other.join();
    CHECK(!name_offthread);
    std::puts("G3 opt-in JNI bridge registry and Unity-clock contract: PASS");
    return 0;
}

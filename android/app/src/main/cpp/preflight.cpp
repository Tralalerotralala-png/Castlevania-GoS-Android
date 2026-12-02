#include "preflight.h"
#include <jni.h>
#include <cstdio>
extern "C" JNIEXPORT jstring JNICALL
Java_org_gosrecomp_diagnostic_MainActivity_nativeStatus(JNIEnv* env, jclass) {
#if defined(__aarch64__)
    const char* abi = "ARM64";
#else
    const char* abi = "NON-ARM64 (unexpected)";
#endif
    const uint8_t empty[1] = {0};
    const auto result = gos::inspect_macho(empty, sizeof(empty));
    const char* check = result == gos::MachOStatus::Truncated ? "parser linked" : "parser self-check failed";
    char message[160];
    std::snprintf(message, sizeof(message), "JNI loaded: %s; %s. Diagnostic only; no game runtime.", abi, check);
    return env->NewStringUTF(message);
}

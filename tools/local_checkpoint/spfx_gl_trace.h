#pragma once
#ifdef __FILE_NAME__
#define GOS_TRACE_FILE __FILE_NAME__
#else
#define GOS_TRACE_FILE "spfx"
#endif
#include <GLES3/gl3.h>
#include <android/log.h>
#include <atomic>
#include <cstdio>
#include <type_traits>

namespace gos_trace {
inline thread_local bool active = false;
inline thread_local int event = 0;
struct Callback {
    bool prior = active;
    int previous = event;
    explicit Callback(int id) {
        active = true;
        event = id;
        for (GLenum e; (e = glGetError()) != GL_NO_ERROR;)
            __android_log_print(ANDROID_LOG_WARN, "GoSGlTrace", "entry event=%d error=%x", id, e);
    }
    ~Callback() { active = prior; event = previous; }
};

struct Check {
    const char* file;
    const char* site;
    int line;
    std::atomic<bool>& seen;
    char args[256]{};
    template<class... A> void describe(A... values) {
        size_t used = 0;
        auto append = [&](auto value) {
            using T = decltype(value);
            if (used + 24 >= sizeof(args)) return;
            if constexpr (std::is_pointer_v<T> || std::is_null_pointer_v<T>)
                used += snprintf(args + used, sizeof(args)-used, " ptr");
            else
                used += snprintf(args + used, sizeof(args)-used, " %.10g", static_cast<double>(value));
        };
        (append(values), ...);
    }
    template<class... A> void finish(A... values) {
        if (!active) return;
        for (GLenum e; (e = glGetError()) != GL_NO_ERROR;)
            if (!seen.exchange(true)) {
                describe(values...);
                __android_log_print(ANDROID_LOG_ERROR, "GoSGlTrace", "%s:%d %s args=%s event=%d error=%x", file,line,site,args,event,e);
            }
    }
};
template<class F> struct OnReturn {
    F finish;
    ~OnReturn() { finish(); }
};
template<class F> OnReturn(F) -> OnReturn<F>;
// Preserve the exact GLES parameter types, including null pointer constants.
template<class R, class... Args>
auto traced(R (*fn)(Args...), const char* file, const char* name, int line, std::atomic<bool>& seen) {
    return [=, &seen](Args... values) -> R {
        Check check{file, name, line, seen};
        OnReturn guard{[&]{ check.finish(values...); }};
        return fn(values...);
    };
}
}
#define GOS_TRACE_GL(fn, ...) gos_trace::traced((fn), GOS_TRACE_FILE, #fn, __LINE__, \
    []() -> std::atomic<bool>& { static std::atomic<bool> seen{false}; return seen; }())(__VA_ARGS__)

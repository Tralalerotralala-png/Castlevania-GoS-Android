#pragma once
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <android/log.h>
#include <algorithm>
#include <atomic>
#include <cstring>
#include <mutex>
#include <string>
#include <unordered_map>

namespace gos_spfx {

class UniformTracker {
public:
    struct ProgramInfo {
        GLint psParam0 = -1;
        GLint psParam1 = -1;
        std::unordered_map<GLint, GLsizei> vec4MaxCount;
    };

    static void onLinkProgram(GLuint program) {
        if (!program) return;
        ProgramInfo info = inspectProgram(program);
        std::lock_guard<std::mutex> lock(mutex());
        programs()[program] = std::move(info);
    }

    static void onDeleteProgram(GLuint program) {
        if (!program) return;
        std::lock_guard<std::mutex> lock(mutex());
        programs().erase(program);
    }

    static void uploadPixelParameters(GLuint program, GLint guestLocation, const GLfloat* values) {
        if (!program || !values) {
            glUniform4fv(guestLocation, 2, values);
            return;
        }
        ProgramInfo info = getOrInspect(program);
        if (info.psParam0 >= 0) glUniform4fv(info.psParam0, 1, values);
        if (info.psParam1 >= 0) glUniform4fv(info.psParam1, 1, values + 4);

        const unsigned layout = (info.psParam0 >= 0) | ((info.psParam1 >= 0) << 1) |
                                ((info.psParam0 == guestLocation) << 2);
        static std::atomic<unsigned> reported{0};
        const unsigned bit = 1u << layout;
        if (!(reported.load(std::memory_order_relaxed) & bit) &&
            !(reported.fetch_or(bit, std::memory_order_relaxed) & bit)) {
            __android_log_print(ANDROID_LOG_INFO, "GoSParameters",
                                "guest=%d first=%d second=%d",
                                guestLocation, info.psParam0, info.psParam1);
        }
    }

    static void uploadUniform4fvChecked(GLuint program, GLint loc, GLsizei count, const GLfloat* values) {
        if (loc < 0 || count <= 0 || !values) return;
        if (count > 1 && program) {
            GLsizei maxCount = lookupVec4Limit(program, loc);
            if (maxCount == 0) return;
            if (maxCount > 0 && count > maxCount) count = maxCount;
        }
        glUniform4fv(loc, count, values);
    }

private:
    static std::mutex& mutex() {
        static std::mutex m;
        return m;
    }

    static std::unordered_map<GLuint, ProgramInfo>& programs() {
        static std::unordered_map<GLuint, ProgramInfo> map;
        static EGLContext ctx = EGL_NO_CONTEXT;
        EGLContext cur = eglGetCurrentContext();
        if (cur != ctx) { map.clear(); ctx = cur; }
        return map;
    }

    static ProgramInfo inspectProgram(GLuint program) {
        ProgramInfo info;
        info.psParam0 = glGetUniformLocation(program, "g_PS_Parameters");
        info.psParam1 = glGetUniformLocation(program, "g_PS_Parameters[1]");

        GLint activeCount = 0;
        glGetProgramiv(program, GL_ACTIVE_UNIFORMS, &activeCount);
        GLint maxNameLen = 0;
        glGetProgramiv(program, GL_ACTIVE_UNIFORM_MAX_LENGTH, &maxNameLen);
        if (activeCount <= 0 || maxNameLen <= 0) return info;

        std::string nameBuf(static_cast<size_t>(maxNameLen) + 1, '\0');
        for (GLint i = 0; i < activeCount; ++i) {
            GLsizei length = 0;
            GLint size = 0;
            GLenum type = 0;
            glGetActiveUniform(program, static_cast<GLuint>(i), maxNameLen,
                               &length, &size, &type, nameBuf.data());
            if (type != GL_FLOAT_VEC4 || size <= 0 || length <= 0) continue;

            std::string baseName(nameBuf.data(), static_cast<size_t>(length));
            if (baseName.size() >= 3 && baseName.compare(baseName.size() - 3, 3, "[0]") == 0)
                baseName.resize(baseName.size() - 3);

            GLint baseLoc = glGetUniformLocation(program, baseName.c_str());
            if (baseLoc >= 0) info.vec4MaxCount[baseLoc] = size;

            if (size > 1) {
                for (GLint elem = 1; elem < size; ++elem) {
                    std::string elemName = baseName + "[" + std::to_string(elem) + "]";
                    GLint elemLoc = glGetUniformLocation(program, elemName.c_str());
                    if (elemLoc >= 0) info.vec4MaxCount[elemLoc] = size - elem;
                }
            }
        }
        return info;
    }

    static ProgramInfo getOrInspect(GLuint program) {
        {
            std::lock_guard<std::mutex> lock(mutex());
            auto it = programs().find(program);
            if (it != programs().end()) return it->second;
        }
        ProgramInfo info = inspectProgram(program);
        std::lock_guard<std::mutex> lock(mutex());
        programs()[program] = info;
        return info;
    }

    static GLsizei lookupVec4Limit(GLuint program, GLint loc) {
        {
            std::lock_guard<std::mutex> lock(mutex());
            auto pit = programs().find(program);
            if (pit != programs().end()) {
                auto uit = pit->second.vec4MaxCount.find(loc);
                return (uit != pit->second.vec4MaxCount.end()) ? uit->second : -1;
            }
        }
        ProgramInfo info = getOrInspect(program);
        auto uit = info.vec4MaxCount.find(loc);
        return (uit != info.vec4MaxCount.end()) ? uit->second : -1;
    }
};

// Backwards-compatible entry point for tests/parameter_pair_probe.cpp.
inline void uploadPixelParameters(GLint guestLocation, const GLfloat* values) {
    GLint program = 0;
    glGetIntegerv(GL_CURRENT_PROGRAM, &program);
    UniformTracker::onDeleteProgram(static_cast<GLuint>(program));
    UniformTracker::uploadPixelParameters(static_cast<GLuint>(program), guestLocation, values);
}

} // namespace gos_spfx

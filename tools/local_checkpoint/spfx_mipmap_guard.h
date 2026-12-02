#pragma once
#include <GLES3/gl3.h>
#include <algorithm>
#include <mutex>
#include <unordered_map>

namespace gos_spfx {

// OpenGL ES 3.0 Section 3.8.13: a 2D texture with only mip level 0 uploaded
// samples SOLID BLACK (0,0,0,1) on Mali-G720 if a mipmap min-filter is active
// while GL_TEXTURE_MAX_LEVEL remains at its default (1000).
// Track max uploaded level per 2D texture and clamp GL_TEXTURE_MAX_LEVEL.
inline std::mutex& mipGuardMutex() {
    static std::mutex m;
    return m;
}

inline std::unordered_map<GLuint, GLint>& mipGuardLevels() {
    static std::unordered_map<GLuint, GLint> levels;
    return levels;
}

inline void noteTex2DLevel(GLenum target, GLint level) {
    if (target != GL_TEXTURE_2D || level < 0) return;
    GLint bound = 0;
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &bound);
    if (bound <= 0) return;
    GLint maxLvl = level;
    {
        std::lock_guard<std::mutex> lk(mipGuardMutex());
        auto& tbl = mipGuardLevels();
        auto it = tbl.find(static_cast<GLuint>(bound));
        if (level == 0 || it == tbl.end()) {
            tbl[static_cast<GLuint>(bound)] = level;
            maxLvl = level;
        } else {
            maxLvl = std::max(it->second, level);
            it->second = maxLvl;
        }
    }
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, maxLvl);
}

inline void forgetTextures(GLsizei n, const GLuint* ids) {
    if (n <= 0 || !ids) return;
    std::lock_guard<std::mutex> lk(mipGuardMutex());
    auto& tbl = mipGuardLevels();
    for (GLsizei i = 0; i < n; ++i) {
        tbl.erase(ids[i]);
    }
}

}  // namespace gos_spfx

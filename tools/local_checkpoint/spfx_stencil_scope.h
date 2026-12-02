#pragma once
#include <GLES3/gl3.h>

namespace gos_spfx {
// A Unity camera can leave different stencil rules on its front and back
// faces, including while the stencil test itself is temporarily disabled.
class StencilScope {
    struct Face {
        GLint func, ref, readMask, writeMask, fail, depthFail, pass;

        void capture(bool back) {
            glGetIntegerv(back ? GL_STENCIL_BACK_FUNC : GL_STENCIL_FUNC, &func);
            glGetIntegerv(back ? GL_STENCIL_BACK_REF : GL_STENCIL_REF, &ref);
            glGetIntegerv(back ? GL_STENCIL_BACK_VALUE_MASK : GL_STENCIL_VALUE_MASK, &readMask);
            glGetIntegerv(back ? GL_STENCIL_BACK_WRITEMASK : GL_STENCIL_WRITEMASK, &writeMask);
            glGetIntegerv(back ? GL_STENCIL_BACK_FAIL : GL_STENCIL_FAIL, &fail);
            glGetIntegerv(back ? GL_STENCIL_BACK_PASS_DEPTH_FAIL : GL_STENCIL_PASS_DEPTH_FAIL, &depthFail);
            glGetIntegerv(back ? GL_STENCIL_BACK_PASS_DEPTH_PASS : GL_STENCIL_PASS_DEPTH_PASS, &pass);
        }

        void restore(GLenum face) const {
            glStencilFuncSeparate(face, func, ref, static_cast<GLuint>(readMask));
            glStencilMaskSeparate(face, static_cast<GLuint>(writeMask));
            glStencilOpSeparate(face, fail, depthFail, pass);
        }
    };
    inline static thread_local StencilScope* active = nullptr;
    StencilScope* previous;
    bool captured = false;
    Face front{}, back{};

public:
    StencilScope() : previous(active) { active = this; }
    StencilScope(const StencilScope&) = delete;
    StencilScope& operator=(const StencilScope&) = delete;

    static void beforeChange() {
        if (active && !active->captured) {
            active->front.capture(false);
            active->back.capture(true);
            active->captured = true;
        }
    }

    ~StencilScope() {
        active = previous;
        if (captured) {
            front.restore(GL_FRONT);
            back.restore(GL_BACK);
        }
    }
};
} // namespace gos_spfx

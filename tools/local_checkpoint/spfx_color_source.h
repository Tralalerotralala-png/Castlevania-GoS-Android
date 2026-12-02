#pragma once
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <algorithm>
#include <cstdint>

// Based on GoSRecomp CopyFramebufferTo. See GoSRecomp-MIT.txt.
namespace gos_spfx {

// iOS 1.4.2 allocates a mutable RGB texture for distortion. Some GLES
// translators leave the previous pixels intact after glCopyTexImage2D.
inline bool copyMutableColor(GLenum target, GLint level, GLenum format, GLint x, GLint y,
                             GLsizei width, GLsizei height, GLint border) {
    if (target != GL_TEXTURE_2D || level != 0 || border != 0 || width <= 0 || height <= 0)
        return false;
    const bool rgb = format == GL_RGB || format == GL_RGB8;
    if (!rgb && format != GL_RGBA && format != GL_RGBA8) return false;
    GLint immutable = 0;
    glGetTexParameteriv(target, GL_TEXTURE_IMMUTABLE_FORMAT, &immutable);
    if (immutable) return false;
    GLint unpack = 0;
    glGetIntegerv(GL_PIXEL_UNPACK_BUFFER_BINDING, &unpack);
    if (unpack) glBindBuffer(GL_PIXEL_UNPACK_BUFFER, 0);
    glTexImage2D(target, level, format, width, height, border,
                 rgb ? GL_RGB : GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
    if (unpack) glBindBuffer(GL_PIXEL_UNPACK_BUFFER, unpack);
    glCopyTexSubImage2D(target, level, 0, 0, x, y, width, height);
    return true;
}

class UnityColorSource {
public:
    UnityColorSource(GLint x, GLint y, GLsizei w, GLsizei h) {
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &draw_);
        glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &read_);
        glGetIntegerv(GL_DRAW_BUFFER0, &attachment_);
        if (attachment_ == GL_NONE) return;
        if (draw_ != read_) glBindFramebuffer(GL_READ_FRAMEBUFFER, draw_);
        glGetIntegerv(GL_READ_BUFFER, &selector_);
        if (selector_ != attachment_) glReadBuffer(attachment_);

        // GLES supplies resolved color for copies from its default read surface.
        if (!draw_) { ready_ = true; return; }

        GLint samples = 0;
        glGetIntegerv(GL_SAMPLE_BUFFERS, &samples);
        GLint compType = GL_UNSIGNED_NORMALIZED;
        GLint encoding = GL_LINEAR;
        glGetFramebufferAttachmentParameteriv(GL_READ_FRAMEBUFFER, attachment_,
                                              GL_FRAMEBUFFER_ATTACHMENT_COMPONENT_TYPE, &compType);
        glGetFramebufferAttachmentParameteriv(GL_READ_FRAMEBUFFER, attachment_,
                                              GL_FRAMEBUFFER_ATTACHMENT_COLOR_ENCODING, &encoding);
        const bool needsRgba8 = (compType != GL_UNSIGNED_NORMALIZED) || (encoding == GL_SRGB);

        if (!samples && !needsRgba8) { ready_ = true; return; }

        GLint type = 0, previousRb = 0, limit = 0;
        glGetFramebufferAttachmentParameteriv(GL_READ_FRAMEBUFFER, attachment_,
                                              GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE, &type);
        glGetIntegerv(GL_RENDERBUFFER_BINDING, &previousRb);
        glGetIntegerv(GL_MAX_RENDERBUFFER_SIZE, &limit);

        GLint width = extent(x, w, limit);
        GLint height = extent(y, h, limit);
        GLint srcFormat = 0;
        if (type == GL_RENDERBUFFER) {
            GLint buffer = 0, sourceWidth = 0, sourceHeight = 0;
            glGetFramebufferAttachmentParameteriv(GL_READ_FRAMEBUFFER, attachment_,
                                                  GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME, &buffer);
            glBindRenderbuffer(GL_RENDERBUFFER, buffer);
            glGetRenderbufferParameteriv(GL_RENDERBUFFER, GL_RENDERBUFFER_WIDTH, &sourceWidth);
            glGetRenderbufferParameteriv(GL_RENDERBUFFER, GL_RENDERBUFFER_HEIGHT, &sourceHeight);
            glGetRenderbufferParameteriv(GL_RENDERBUFFER, GL_RENDERBUFFER_INTERNAL_FORMAT, &srcFormat);
            glBindRenderbuffer(GL_RENDERBUFFER, previousRb);
            width = std::min(width, sourceWidth);
            height = std::min(height, sourceHeight);
        } else if (type == GL_TEXTURE) {
            srcFormat = textureFormat();
        }
        if (width <= 0 || height <= 0) return;

        const GLint x0 = std::max<GLint>(0, x);
        const GLint y0 = std::max<GLint>(0, y);
        const GLboolean scissor = glIsEnabled(GL_SCISSOR_TEST);
        if (scissor) glDisable(GL_SCISSOR_TEST);

        auto& cache = scratchCache();
        const EGLContext curCtx = eglGetCurrentContext();
        if (cache.ctx != curCtx || (cache.resolve.fbo && !glIsFramebuffer(cache.resolve.fbo)) ||
            (cache.rgba8.fbo && !glIsFramebuffer(cache.rgba8.fbo))) {
            cache = ScratchCache{};
            cache.ctx = curCtx;
        }

        GLuint currentReadFbo = static_cast<GLuint>(draw_);

        // Stage 1: MSAA resolve into a matching-format single-sampled RBO (GLES 3.0 Section 4.3.2).
        if (samples) {
            usedScratch_ = true;
            if (!srcFormat || !ensureTarget(cache.resolve, srcFormat, width, height, previousRb)) {
                if (scissor) glEnable(GL_SCISSOR_TEST);
                return;
            }
            glBindFramebuffer(GL_READ_FRAMEBUFFER, currentReadFbo);
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, cache.resolve.fbo);
            glBlitFramebuffer(x0, y0, width, height, x0, y0, width, height,
                              GL_COLOR_BUFFER_BIT, GL_NEAREST);
            currentReadFbo = cache.resolve.fbo;
        }

        // Stage 2: Convert single-sampled HDR float or sRGB into GL_RGBA8 for glCopyTexSubImage2D.
        if (needsRgba8) {
            usedScratch_ = true;
            if (!ensureTarget(cache.rgba8, GL_RGBA8, width, height, previousRb)) {
                if (scissor) glEnable(GL_SCISSOR_TEST);
                return;
            }
            glBindFramebuffer(GL_READ_FRAMEBUFFER, currentReadFbo);
            if (currentReadFbo != static_cast<GLuint>(draw_)) {
                glReadBuffer(GL_COLOR_ATTACHMENT0);
            }
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, cache.rgba8.fbo);
            glBlitFramebuffer(x0, y0, width, height, x0, y0, width, height,
                              GL_COLOR_BUFFER_BIT, GL_NEAREST);
            currentReadFbo = cache.rgba8.fbo;
        }

        if (scissor) glEnable(GL_SCISSOR_TEST);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, currentReadFbo);
        if (usedScratch_) {
            glReadBuffer(GL_COLOR_ATTACHMENT0);
        }
        ready_ = true;
    }

    ~UnityColorSource() {
        if (attachment_ == GL_NONE) return;
        if (usedScratch_) {
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, static_cast<GLuint>(draw_));
            glBindFramebuffer(GL_READ_FRAMEBUFFER, static_cast<GLuint>(draw_));
        }
        if (selector_ != attachment_) glReadBuffer(selector_);
        if (read_ != draw_) glBindFramebuffer(GL_READ_FRAMEBUFFER, static_cast<GLuint>(read_));
    }

    explicit operator bool() const { return ready_; }
    UnityColorSource(const UnityColorSource&) = delete;
    UnityColorSource& operator=(const UnityColorSource&) = delete;

private:
    struct ScratchTarget {
        GLuint fbo = 0, rbo = 0;
        GLint format = 0, width = 0, height = 0;
    };
    struct ScratchCache {
        EGLContext ctx = EGL_NO_CONTEXT;
        ScratchTarget resolve{};
        ScratchTarget rgba8{};
    };

    static ScratchCache& scratchCache() {
        static thread_local ScratchCache cache;
        return cache;
    }

    static bool ensureTarget(ScratchTarget& t, GLint format, GLint width, GLint height, GLint previousRb) {
        if (!t.fbo) glGenFramebuffers(1, &t.fbo);
        if (!t.rbo) glGenRenderbuffers(1, &t.rbo);
        const bool needAlloc = (t.format != format) || (width > t.width) || (height > t.height);
        if (needAlloc) {
            const GLint allocW = std::max(width, t.width);
            const GLint allocH = std::max(height, t.height);
            glBindRenderbuffer(GL_RENDERBUFFER, t.rbo);
            glRenderbufferStorage(GL_RENDERBUFFER, format, allocW, allocH);
            glBindRenderbuffer(GL_RENDERBUFFER, previousRb);
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, t.fbo);
            glFramebufferRenderbuffer(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                      GL_RENDERBUFFER, t.rbo);
            if (glCheckFramebufferStatus(GL_DRAW_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) {
                t.format = 0;
                return false;
            }
            t.format = format;
            t.width = allocW;
            t.height = allocH;
        }
        return true;
    }

    static GLint extent(GLint start, GLsizei count, GLint limit) {
        return static_cast<GLint>(std::max<int64_t>(1, std::min<int64_t>(limit, int64_t(start) + count)));
    }

    GLint textureFormat() const {
        auto get = [&](GLenum key) {
            GLint result = 0;
            glGetFramebufferAttachmentParameteriv(GL_READ_FRAMEBUFFER, attachment_, key, &result);
            return result;
        };
        const GLint r = get(GL_FRAMEBUFFER_ATTACHMENT_RED_SIZE);
        const GLint g = get(GL_FRAMEBUFFER_ATTACHMENT_GREEN_SIZE);
        const GLint b = get(GL_FRAMEBUFFER_ATTACHMENT_BLUE_SIZE);
        const GLint a = get(GL_FRAMEBUFFER_ATTACHMENT_ALPHA_SIZE);
        const GLint type = get(GL_FRAMEBUFFER_ATTACHMENT_COMPONENT_TYPE);
        if (get(GL_FRAMEBUFFER_ATTACHMENT_COLOR_ENCODING) == GL_SRGB) return GL_SRGB8_ALPHA8;
        if (type == GL_UNSIGNED_NORMALIZED) {
            if (r == 8 && g == 8 && b == 8 && a == 8) return GL_RGBA8;
            if (r == 8 && g == 8 && b == 8 && !a) return GL_RGB8;
            if (r == 5 && g == 6 && b == 5 && !a) return GL_RGB565;
            if (r == 4 && g == 4 && b == 4 && a == 4) return GL_RGBA4;
            if (r == 5 && g == 5 && b == 5 && a == 1) return GL_RGB5_A1;
            if (r == 10 && g == 10 && b == 10 && a == 2) return GL_RGB10_A2;
            if (r == 8 && !g && !b && !a) return GL_R8;
            if (r == 8 && g == 8 && !b && !a) return GL_RG8;
        }
        if (type == GL_FLOAT) {
            if (r == 16 && g == 16 && b == 16 && a == 16) return GL_RGBA16F;
            if (r == 32 && g == 32 && b == 32 && a == 32) return GL_RGBA32F;
            if (r == 11 && g == 11 && b == 10 && !a) return GL_R11F_G11F_B10F;
            if (r == 16 && !b && !a) return g == 16 ? GL_RG16F : GL_R16F;
            if (r == 32 && !b && !a) return g == 32 ? GL_RG32F : GL_R32F;
        }
        return 0;
    }

    GLint draw_ = 0, read_ = 0, attachment_ = GL_NONE, selector_ = GL_NONE;
    bool usedScratch_ = false;
    bool ready_ = false;
};

} // namespace gos_spfx

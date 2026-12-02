"""Isolate SPFX VAO 0, mask 8-bit GLbooleans, cache GL state, and close SaveGl gaps."""
import re


def _sub_once(source: str, pattern: str, replacement: str, label: str, flags: int = re.M) -> str:
    matches = list(re.finditer(pattern, source, flags))
    if len(matches) != 1:
        raise ValueError(f"Expected 1 anchor for {label}, found {len(matches)}")
    m = matches[0]
    return source[:m.start()] + replacement + source[m.end():]


def bind_gl_isolation(source: str) -> str:
    source = source.replace("\r\n", "\n")
    if "g_spfxVaoCtx" in source:
        raise ValueError("GL isolation binder already applied")

    # 1. Include EGL for context-change detection on g_spfxVao and GL_EXTENSIONS cache.
    source = _sub_once(
        source,
        r"^#include <GLES3/gl3\.h>",
        "#include <EGL/egl.h>\n#include <GLES3/gl3.h>",
        "GLES3 include",
    )

    # 2. Lift g_spfxVao above GL wrappers, shadow activeTex/program/touched-unit bitmask.
    source = _sub_once(
        source,
        r"^[ \t]*GLuint g_spfxVao = 0;[ \t]*\n",
        "",
        "g_spfxVao declaration",
    )
    source = _sub_once(
        source,
        r"^[ \t]*void GlActiveTextureFn\(Ctx& c\)\s*\{\s*glActiveTexture\(static_cast<GLenum>\(c\.x\[0\]\)\);\s*\}",
        """    GLuint g_spfxVao = 0;
    EGLContext g_spfxVaoCtx = EGL_NO_CONTEXT;
    GLint g_maxCombinedTexUnits = 16;
    thread_local GLenum t_guestActiveTex = GL_TEXTURE0;
    thread_local GLuint t_guestProgram = 0;
    thread_local uint64_t t_touchedTexMask = 0;

    inline GLboolean ToGlBool(uint64_t reg) { return (static_cast<uint8_t>(reg) != 0) ? GL_TRUE : GL_FALSE; }

    void GlActiveTextureFn(Ctx& c)
    {
        t_guestActiveTex = static_cast<GLenum>(c.x[0]);
        glActiveTexture(t_guestActiveTex);
    }""",
        "GlActiveTextureFn",
    )

    source = _sub_once(
        source,
        r"void RememberTextureUnit\(GLenum unit, GLenum active\)\s*\{\s*if \(!eventTextureUnits\) return;\s*for \(const auto& saved : \*eventTextureUnits\)\s*if \(saved\.unit == unit\) return;",
        """void RememberTextureUnit(GLenum unit, GLenum active)
    {
        if (!eventTextureUnits || unit < GL_TEXTURE0) return;
        uint32_t idx = static_cast<uint32_t>(unit - GL_TEXTURE0);
        if (idx < 64) {
            if (t_touchedTexMask & (1ull << idx)) return;
            t_touchedTexMask |= (1ull << idx);
        } else {
            for (const auto& saved : *eventTextureUnits)
                if (saved.unit == unit) return;
        }""",
        "RememberTextureUnit",
        flags=re.S,
    )

    source = _sub_once(
        source,
        r"void GlBindSamplerFn\(Ctx& c\)\s*\{.*?glBindSampler\(index, static_cast<GLuint>\(c\.x\[1\]\)\);\s*\}",
        """void GlBindSamplerFn(Ctx& c)
    {
        GLuint index = static_cast<GLuint>(c.x[0]);
        if (eventTextureUnits && index < static_cast<GLuint>(g_maxCombinedTexUnits))
            RememberTextureUnit(GL_TEXTURE0 + index, t_guestActiveTex);
        glBindSampler(index, static_cast<GLuint>(c.x[1]));
    }""",
        "GlBindSamplerFn",
        flags=re.S,
    )

    source = _sub_once(
        source,
        r"void GlBindTextureFn\(Ctx& c\)\s*\{.*?glBindTexture\(static_cast<GLenum>\(c\.x\[0\]\), static_cast<GLuint>\(c\.x\[1\]\)\);\s*\}",
        """void GlBindTextureFn(Ctx& c)
    {
        if (eventTextureUnits)
            RememberTextureUnit(t_guestActiveTex, t_guestActiveTex);
        glBindTexture(static_cast<GLenum>(c.x[0]), static_cast<GLuint>(c.x[1]));
    }""",
        "GlBindTextureFn",
        flags=re.S,
    )

    # 3. Mask 8-bit GLboolean arguments per AAPCS64 (matches upstream PC spfx_gl.cpp).
    source = _sub_once(
        source,
        r"glColorMask\(c\.x\[0\] != 0,\s*c\.x\[1\] != 0,\s*c\.x\[2\] != 0,\s*c\.x\[3\] != 0\);",
        "glColorMask(ToGlBool(c.x[0]), ToGlBool(c.x[1]), ToGlBool(c.x[2]), ToGlBool(c.x[3]));",
        "GlColorMaskFn",
    )
    source = _sub_once(
        source,
        r"void GlDepthMaskFn\(Ctx& c\)\s*\{\s*glDepthMask\(c\.x\[0\] != 0\);\s*\}",
        "void GlDepthMaskFn(Ctx& c) { glDepthMask(ToGlBool(c.x[0])); }",
        "GlDepthMaskFn",
    )
    source = _sub_once(
        source,
        r"glUniformMatrix4fv\(static_cast<GLint>\(c\.x\[0\]\),\s*static_cast<GLsizei>\(c\.x\[1\]\),\s*c\.x\[2\] != 0 \? GL_TRUE : GL_FALSE,\s*static_cast<const GLfloat\*>\(P\(c\.x\[3\]\)\)\);",
        "glUniformMatrix4fv(static_cast<GLint>(c.x[0]), static_cast<GLsizei>(c.x[1]),\n                           ToGlBool(c.x[2]), static_cast<const GLfloat*>(P(c.x[3])));",
        "GlUniformMatrix4fvFn",
        flags=re.S,
    )
    source = _sub_once(
        source,
        r"glVertexAttribPointer\(static_cast<GLuint>\(c\.x\[0\]\),\s*static_cast<GLint>\(c\.x\[1\]\),\s*static_cast<GLenum>\(c\.x\[2\]\),\s*c\.x\[3\] != 0 \? GL_TRUE : GL_FALSE,\s*static_cast<GLsizei>\(c\.x\[4\]\),\s*P\(c\.x\[5\]\)\);",
        "glVertexAttribPointer(static_cast<GLuint>(c.x[0]), static_cast<GLint>(c.x[1]),\n                              static_cast<GLenum>(c.x[2]), ToGlBool(c.x[3]),\n                              static_cast<GLsizei>(c.x[4]), P(c.x[5]));",
        "GlVertexAttribPointerFn",
        flags=re.S,
    )

    # 4. Filter GL_EXTENSIONS against host support, omit GL_OES_mapbuffer, drop destructive invalidate bit.
    source = _sub_once(
        source,
        r'static const char kSafeExts\[\]\s*=\s*"[^"]*GL_OES_mapbuffer[^"]*";\s*c\.x\[0\] = reinterpret_cast<uint64_t>\(kSafeExts\);',
        """static std::string s_filteredExts;
            static EGLContext s_extsCtx = EGL_NO_CONTEXT;
            EGLContext cur = eglGetCurrentContext();
            if (cur != s_extsCtx || s_filteredExts.empty()) {
                s_extsCtx = cur;
                const char* raw = reinterpret_cast<const char*>(glGetString(GL_EXTENSIONS));
                std::string host = raw ? raw : "";
                s_filteredExts = "GL_OES_compressed_ETC2_RGBA8_texture";
                if (host.find("GL_EXT_texture_filter_anisotropic") != std::string::npos)
                    s_filteredExts += " GL_EXT_texture_filter_anisotropic";
                if (host.find("GL_OES_compressed_ETC1_RGB8_texture") != std::string::npos)
                    s_filteredExts += " GL_OES_compressed_ETC1_RGB8_texture";
            }
            c.x[0] = reinterpret_cast<uint64_t>(s_filteredExts.c_str());""",
        "GL_EXTENSIONS filter",
        flags=re.S,
    )
    source = _sub_once(
        source,
        r"void\* mapped = glMapBufferRange\(target,\s*0,\s*sz,\s*GL_MAP_WRITE_BIT \| GL_MAP_INVALIDATE_BUFFER_BIT\);",
        "void* mapped = glMapBufferRange(target, 0, sz, GL_MAP_WRITE_BIT);",
        "GlMapBufferOesFn",
    )

    # 5. Sandbox guest VAO 0 inside g_spfxVao and protect g_spfxVao from deletion.
    source = _sub_once(
        source,
        r"void GlBindVertexArrayOesFn\(Ctx& c\)\s*\{\s*glBindVertexArray\(static_cast<GLuint>\(c\.x\[0\]\)\);\s*\}",
        """void GlBindVertexArrayOesFn(Ctx& c)
    {
        GLuint vao = static_cast<GLuint>(c.x[0]);
        glBindVertexArray(vao ? vao : g_spfxVao);
    }""",
        "GlBindVertexArrayOesFn",
        flags=re.S,
    )
    source = _sub_once(
        source,
        r"void GlDeleteVertexArraysOesFn\(Ctx& c\)\s*\{\s*glDeleteVertexArrays\(static_cast<GLsizei>\(c\.x\[0\]\),\s*static_cast<const GLuint\*>\(P\(c\.x\[1\]\)\)\);\s*\}",
        """void GlDeleteVertexArraysOesFn(Ctx& c)
    {
        GLsizei n = static_cast<GLsizei>(c.x[0]);
        const auto* arrays = static_cast<const GLuint*>(P(c.x[1]));
        if (n <= 0 || !arrays) return;
        for (GLsizei i = 0; i < n; ++i)
            if (arrays[i] != 0 && arrays[i] != g_spfxVao)
                glDeleteVertexArrays(1, &arrays[i]);
    }""",
        "GlDeleteVertexArraysOesFn",
        flags=re.S,
    )

    # 6. Hook UniformTracker at link/delete/use/uniform4fv (requires v5 spfx_parameter_pair.h).
    source = _sub_once(
        source,
        r"void GlDeleteProgramFn\(Ctx& c\)\s*\{\s*glDeleteProgram\(static_cast<GLuint>\(c\.x\[0\]\)\);\s*\}",
        "void GlDeleteProgramFn(Ctx& c) { GLuint p = static_cast<GLuint>(c.x[0]); gos_spfx::UniformTracker::onDeleteProgram(p); glDeleteProgram(p); }",
        "GlDeleteProgramFn",
    )
    source = _sub_once(
        source,
        r"if \(ok\)\s*\{\s*uint64_t n = g_programsLinked\.fetch_add\(1, std::memory_order_relaxed\) \+ 1;",
        "if (ok)\n        {\n            gos_spfx::UniformTracker::onLinkProgram(prog);\n            uint64_t n = g_programsLinked.fetch_add(1, std::memory_order_relaxed) + 1;",
        "GlLinkProgramFn",
        flags=re.S,
    )
    source = _sub_once(
        source,
        r"void GlUseProgramFn\(Ctx& c\)\s*\{\s*glUseProgram\(static_cast<GLuint>\(c\.x\[0\]\)\);\s*\}",
        "void GlUseProgramFn(Ctx& c) { t_guestProgram = static_cast<GLuint>(c.x[0]); glUseProgram(t_guestProgram); }",
        "GlUseProgramFn",
    )
    if "gos_spfx::uploadPixelParameters(" in source:
        source = _sub_once(
            source,
            r"gos_spfx::uploadPixelParameters\(static_cast<GLint>\(c\.x\[0\]\),\s*static_cast<const GLfloat\*>\(P\(c\.x\[2\]\)\)\);",
            "gos_spfx::UniformTracker::uploadPixelParameters(t_guestProgram, static_cast<GLint>(c.x[0]), static_cast<const GLfloat*>(P(c.x[2])));",
            "uploadPixelParameters",
        )
    source = _sub_once(
        source,
        r"glUniform4fv\(static_cast<GLint>\(c\.x\[0\]\),\s*static_cast<GLsizei>\(c\.x\[1\]\),\s*static_cast<const GLfloat\*>\(P\(c\.x\[2\]\)\)\);",
        "gos_spfx::UniformTracker::uploadUniform4fvChecked(t_guestProgram, static_cast<GLint>(c.x[0]), static_cast<GLsizei>(c.x[1]), static_cast<const GLfloat*>(P(c.x[2])));",
        "GlUniform4fvFn",
    )

    # 7. Close SaveGl / RestoreGl state gaps & key g_spfxVao to current EGLContext.
    source = _sub_once(
        source,
        r"GLboolean scissorTest = GL_FALSE;\s*\};",
        """GLboolean scissorTest = GL_FALSE;
        GLboolean dither = GL_TRUE;
        GLboolean polyOffsetFill = GL_FALSE;
        GLboolean sampleAlphaToCov = GL_FALSE;
        GLint unpackAlign = 4;
        GLint packAlign = 4;
        GLint drawFbo = 0;
        GLint readFbo = 0;
    };""",
        "SavedGlState struct",
        flags=re.S,
    )
    source = _sub_once(
        source,
        r"s\.scissorTest = glIsEnabled\(GL_SCISSOR_TEST\);\s*\}",
        """s.scissorTest = glIsEnabled(GL_SCISSOR_TEST);
        s.dither = glIsEnabled(GL_DITHER);
        s.polyOffsetFill = glIsEnabled(GL_POLYGON_OFFSET_FILL);
        s.sampleAlphaToCov = glIsEnabled(GL_SAMPLE_ALPHA_TO_COVERAGE);
        glGetIntegerv(GL_UNPACK_ALIGNMENT, &s.unpackAlign);
        glGetIntegerv(GL_PACK_ALIGNMENT, &s.packAlign);
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &s.drawFbo);
        glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &s.readFbo);
    }""",
        "SaveGl",
        flags=re.S,
    )
    source = _sub_once(
        source,
        r"if \(s\.scissorTest\) glEnable\(GL_SCISSOR_TEST\); else glDisable\(GL_SCISSOR_TEST\);",
        """if (s.scissorTest) glEnable(GL_SCISSOR_TEST); else glDisable(GL_SCISSOR_TEST);
        if (s.dither) glEnable(GL_DITHER); else glDisable(GL_DITHER);
        if (s.polyOffsetFill) glEnable(GL_POLYGON_OFFSET_FILL); else glDisable(GL_POLYGON_OFFSET_FILL);
        if (s.sampleAlphaToCov) glEnable(GL_SAMPLE_ALPHA_TO_COVERAGE); else glDisable(GL_SAMPLE_ALPHA_TO_COVERAGE);
        glPixelStorei(GL_UNPACK_ALIGNMENT, s.unpackAlign);
        glPixelStorei(GL_PACK_ALIGNMENT, s.packAlign);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, static_cast<GLuint>(s.drawFbo));
        glBindFramebuffer(GL_READ_FRAMEBUFFER, static_cast<GLuint>(s.readFbo));""",
        "RestoreGl",
    )
    source = _sub_once(
        source,
        r"if \(g_spfxVao == 0\)\s*glGenVertexArrays\(1, &g_spfxVao\);\s*glBindVertexArray\(g_spfxVao\);",
        """EGLContext curCtx = eglGetCurrentContext();
        if (curCtx != g_spfxVaoCtx || g_spfxVao == 0 || !glIsVertexArray(g_spfxVao)) {
            g_spfxVao = 0;
            glGenVertexArrays(1, &g_spfxVao);
            g_spfxVaoCtx = curCtx;
            g_maxCombinedTexUnits = 0;
            glGetIntegerv(GL_MAX_COMBINED_TEXTURE_IMAGE_UNITS, &g_maxCombinedTexUnits);
            if (g_maxCombinedTexUnits <= 0) g_maxCombinedTexUnits = 16;
        }
        glBindVertexArray(g_spfxVao);
        t_guestActiveTex = static_cast<GLenum>(saved.activeTex);
        t_guestProgram = static_cast<GLuint>(saved.program);
        t_touchedTexMask = 0;""",
        "SpfxNativeRenderEvent VAO bind",
        flags=re.S,
    )
    return source

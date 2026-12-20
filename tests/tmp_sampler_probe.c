/* Offscreen probe for the paired stage files emitted by tmp_sampler_fixture.py.
 * Run in a scratch directory. No Unity process, input hooks or game data. */
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static GLuint shader(const char *path, GLenum type) {
    FILE *file = fopen(path, "rb");
    if (!file) exit(2);
    char source[65536], log[1024];
    size_t n = fread(source, 1, sizeof source - 1, file);
    if (!feof(file) || !n || ferror(file)) exit(2);
    fclose(file);
    source[n] = 0;
    const GLchar *src = source;
    GLuint s = glCreateShader(type);
    glShaderSource(s, 1, &src, NULL);
    glCompileShader(s);
    GLint ok;
    glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
    if (!ok) {
        glGetShaderInfoLog(s, sizeof log, NULL, log);
        puts(log);
        exit(3);
    }
    return s;
}

int main(int argc, char **argv) {
    if (argc != 4) return 2;
    EGLDisplay display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    EGLConfig cfg;
    EGLint count;
    EGLint attrs[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, 0x40,
                      EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_NONE};
    EGLint ctx[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    EGLint size[] = {EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE};
    if (!eglInitialize(display, NULL, NULL) ||
        !eglChooseConfig(display, attrs, &cfg, 1, &count) || !count) return 4;
    EGLSurface surface = eglCreatePbufferSurface(display, cfg, size);
    EGLContext context = eglCreateContext(display, cfg, EGL_NO_CONTEXT, ctx);
    if (!context || !surface || !eglMakeCurrent(display, surface, surface, context)) return 5;
    printf("%s %s\n", glGetString(GL_RENDERER), glGetString(GL_VERSION));
    GLuint program = glCreateProgram();
    glAttachShader(program, shader(argv[1], GL_VERTEX_SHADER));
    glAttachShader(program, shader(argv[2], GL_FRAGMENT_SHADER));
    glLinkProgram(program);
    GLint ok;
    glGetProgramiv(program, GL_LINK_STATUS, &ok);
    if (!ok) {
        char log[1024];
        glGetProgramInfoLog(program, sizeof log, NULL, log);
        puts(log);
        return 6;
    }
    glUseProgram(program);
    const char *names[] = {"_MainTex", "_FaceTex", "_OutlineTex"};
    int mobile = !strcmp(argv[3], "mobile");
    int actual = !strcmp(argv[3], "link");
    for (int i = 0; i < 3; ++i) {
        GLint loc = glGetUniformLocation(program, names[i]), unit = -1;
        printf("%s loc=%d ", names[i], loc);
        if (loc < 0) {
            if (actual || (mobile && i)) continue;
            return 7;
        }
        if (!strcmp(argv[3], "candidate") && loc != i) return 8;
        glUniform1i(loc, i);
        glGetUniformiv(program, loc, &unit);
        printf("unit=%d ", unit);
        if (unit != i) return 9;
        GLuint tex;
        glGenTextures(1, &tex);
        glActiveTexture(GL_TEXTURE0 + i);
        glBindTexture(GL_TEXTURE_2D, tex);
        GLubyte color[] = {0, 0, 0, 255};
        color[i] = 255;
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 1, 1, 0, GL_RGBA, GL_UNSIGNED_BYTE, color);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    }
    GLubyte px[4] = {0};
    if (!actual) {
        glViewport(0, 0, 1, 1);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        glReadPixels(0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, px);
    }
    GLenum err = glGetError();
    eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroyContext(display, context);
    eglDestroySurface(display, surface);
    eglTerminate(display);
    if (actual) {
        puts("");
        return err != GL_NO_ERROR;
    }
    printf("rgb=%d,%d,%d error=%u\n", px[0], px[1], px[2], err);
    return err || px[0] != 255 || px[1] != (mobile ? 0 : 255) || px[2] != px[1];
}

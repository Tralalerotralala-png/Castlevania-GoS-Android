// Standalone EGL diagnostic. The game and its assets are not required.
// Exit 1 means EXT_texture_norm16 was advertised but its R16 upload failed.
// 2/3 mean EGL setup failed. 4 means a required GLES 3 control failed.
#include <EGL/egl.h>
#include <GLES3/gl3.h>

#include <GLES2/gl2ext.h>
#include <stdio.h>
#include <string.h>

static int upload(const char* tag, GLenum fmt, GLenum type) {
  GLuint name = 0;
  unsigned short data[16] = {0};
  glGenTextures(1, &name);
  glBindTexture(GL_TEXTURE_2D, name);
  if (glGetError() != GL_NO_ERROR) {
    glDeleteTextures(1, &name);
    return 2;
  }
  glTexStorage2D(GL_TEXTURE_2D, 1, fmt, 4, 4);
  GLenum store = glGetError();
  glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 4, 4, GL_RED, type, data);
  GLenum sub = glGetError();
  glDeleteTextures(1, &name);
  printf("%s store=%x subimage=%x\n", tag, store, sub);
  return !!(store || sub);
}

int main(void) {
  EGLDisplay d = eglGetDisplay(EGL_DEFAULT_DISPLAY);
  EGLConfig cfg;
  EGLint n = 0;
  EGLint spec[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE,
                   EGL_OPENGL_ES2_BIT, EGL_NONE};
  EGLint size[] = {EGL_WIDTH, 4, EGL_HEIGHT, 4, EGL_NONE};
  EGLint ver[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
  if (!eglInitialize(d, 0, 0) || !eglChooseConfig(d, spec, &cfg, 1, &n) ||
      n != 1)
    return 2;
  EGLSurface s = eglCreatePbufferSurface(d, cfg, size);
  EGLContext c = eglCreateContext(d, cfg, EGL_NO_CONTEXT, ver);
  if (c == EGL_NO_CONTEXT || s == EGL_NO_SURFACE || !eglMakeCurrent(d, s, s, c))
    return 3;
  GLint count = 0;
  glGetIntegerv(GL_NUM_EXTENSIONS, &count);
  int found = 0;
  for (int i = 0; i < count; ++i)
    if (!strcmp((const char*)glGetStringi(GL_EXTENSIONS, i),
                "GL_EXT_texture_norm16"))
      found = 1;
  printf("GLES: %s norm16Advertised=%d\n", glGetString(GL_VERSION), found);
  int control = upload("R8", GL_R8, GL_UNSIGNED_BYTE);
  int failed = found && upload("R16", GL_R16_EXT, GL_UNSIGNED_SHORT);
  if (!found) puts("R16 not advertised");
  int half = upload("R16F", GL_R16F, GL_HALF_FLOAT);
  eglMakeCurrent(d, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
  eglDestroySurface(d, s);
  eglDestroyContext(d, c);
  eglTerminate(d);
  if (control || half || failed == 2) return 4;
  return failed;
}

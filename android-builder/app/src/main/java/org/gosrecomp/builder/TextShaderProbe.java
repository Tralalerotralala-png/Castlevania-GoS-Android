package org.gosrecomp.builder;

import android.opengl.EGLConfig;
import android.opengl.EGLContext;
import android.opengl.EGLDisplay;
import android.opengl.EGLSurface;
import static android.opengl.EGL14.*;
import static android.opengl.GLES30.*;

/** Shared by the Android worker and the temporary Windows ADB probe. */
public final class TextShaderProbe {
    private TextShaderProbe() {}

    public static void main(String[] args) {
        System.out.println(supported() ? "GOS_TEXT_310" : "GOS_TEXT_300");
    }

    // Call on a worker without a current EGL context. No visible surface or game files.
    public static boolean supported() {
        try {
            if (!EGL_NO_CONTEXT.equals(eglGetCurrentContext())) return false;
            EGLDisplay d = eglGetDisplay(EGL_DEFAULT_DISPLAY);
            if (EGL_NO_DISPLAY.equals(d) || !eglInitialize(d, null, 0, null, 0)) return false;
            EGLContext context = EGL_NO_CONTEXT;
            EGLSurface surface = EGL_NO_SURFACE;
            try {
                int[] attrs = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, 0x40, EGL_NONE};
                EGLConfig[] config = new EGLConfig[1];
                int[] count = new int[1];
                if (!eglChooseConfig(d, attrs, 0, config, 0, 1, count, 0) || count[0] == 0) return false;
                context = eglCreateContext(d, config[0], EGL_NO_CONTEXT,
                        new int[]{EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE}, 0);
                if (EGL_NO_CONTEXT.equals(context)) return false;
                surface = eglCreatePbufferSurface(d, config[0],
                        new int[]{EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE}, 0);
                if (EGL_NO_SURFACE.equals(surface) || !eglMakeCurrent(d, surface, surface, context)) return false;
                String version = glGetString(GL_VERSION);
                if (version == null || !version.matches("OpenGL ES 3\\.[12]( .*)?")) return false;
                String shared = "#version 310 es\nprecision highp float;\n" +
                        "layout(location=0) uniform highp sampler2D atlas;\n";
                int program = glCreateProgram();
                if (!attach(program, GL_VERTEX_SHADER, shared +
                        "void main(){gl_Position=textureLod(atlas,vec2(0.5),0.0);}") ||
                    !attach(program, GL_FRAGMENT_SHADER, shared +
                        "layout(location=1) uniform highp sampler2D face;\n" +
                        "layout(location=2) uniform highp sampler2D outline;\n" +
                        "out vec4 color; void main(){vec2 uv=vec2(0.5);color=texture(atlas,uv)" +
                        "+texture(face,uv)+texture(outline,uv);}")) return false;
                glLinkProgram(program);
                int[] status = new int[1];
                glGetProgramiv(program, GL_LINK_STATUS, status, 0);
                if (status[0] == 0) return false;
                glUseProgram(program);
                String[] names = {"atlas", "face", "outline"};
                for (int i = 0; i < names.length; ++i) {
                    int location = glGetUniformLocation(program, names[i]);
                    if (location != i) return false;
                    glUniform1i(location, i);
                    glGetUniformiv(program, location, status, 0);
                    if (status[0] != i) return false;
                }
                return glGetError() == GL_NO_ERROR;
            } finally {
                eglMakeCurrent(d, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
                if (!EGL_NO_SURFACE.equals(surface)) eglDestroySurface(d, surface);
                if (!EGL_NO_CONTEXT.equals(context)) eglDestroyContext(d, context);
                eglTerminate(d);
                eglReleaseThread();
            }
        } catch (RuntimeException | LinkageError unavailable) {
            return false;
        }
    }

    private static boolean attach(int program, int type, String source) {
        int shader = glCreateShader(type);
        glShaderSource(shader, source);
        glCompileShader(shader);
        int[] status = new int[1];
        glGetShaderiv(shader, GL_COMPILE_STATUS, status, 0);
        if (status[0] == 0) return false;
        glAttachShader(program, shader);
        return true;
    }
}

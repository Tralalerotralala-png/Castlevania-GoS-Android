"""Relink the iOS 1.4.2 provider's private native inputs with its SPFX host fix."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import os
import tempfile
from ios142_color_copy import bind_color_copy
from ios142_stencil import bind_stencil
from ios142_gl_isolation import bind_gl_isolation
from ios142_task_atomics import TASK_UNITS, bind_task_atomics
from ios142_all_atomics import bind_all_exclusive_atomics, has_unpatched_exclusives
from spfx_camera_trace import bind_camera_trace


def build_host(root, ndk, lld, output):
    build = root / "build-m2-142"
    source = (root / "ios142/glue/spfx_android_gles3_142.cpp").read_text()
    source = bind_color_copy(source)
    source = bind_stencil(source)
    uniform = "glUniform4fv(static_cast<GLint>(c.x[0]), static_cast<GLsizei>(c.x[1]), static_cast<const GLfloat*>(P(c.x[2])));"
    if source.count(uniform) != 1:
        raise ValueError("Recheck the iOS 1.4.2 vec4 uniform import")
    source = source.replace('#include <GLES3/gl3.h>', '#include <GLES3/gl3.h>\n#include "spfx_parameter_pair.h"')
    # x25 points to the current uniform descriptor in the verified donor.
    source = source.replace(uniform, """
        if (c.x[25] == recomp::g_imageBase + 0x4891930 && c.x[1] == 2) {
            gos_spfx::uploadPixelParameters(static_cast<GLint>(c.x[0]), static_cast<const GLfloat*>(P(c.x[2])));
            return;
        }
        """ + uniform)
    # iOS 1.4.2 SetDrawParameter(int, ref DRAWPARAMETER); projection starts at 0x60.
    source = bind_gl_isolation(source)
    source = bind_camera_trace(source, 0x11BDF30)
    if os.environ.get("GOS_IOS142_GL_TRACE") == "1":
        from ios142_gl_trace import bind_gl_trace
        source = bind_gl_trace(source)
    source = source.replace("#include <GLES3/gl3.h>", "#include <GLES3/gl3.h>\n#include \"spfx_mipmap_guard.h\"", 1)
    source = source.replace("g_texturesUploaded.fetch_add(1, std::memory_order_relaxed);", "gos_spfx::noteTex2DLevel(static_cast<GLenum>(c.x[0]), static_cast<GLint>(c.x[1]));\n    g_texturesUploaded.fetch_add(1, std::memory_order_relaxed);")
    source = source.replace("glCopyTexImage2D(static_cast<GLenum>(c.x[0]),", "gos_spfx::noteTex2DLevel(static_cast<GLenum>(c.x[0]), static_cast<GLint>(c.x[1]));\n    glCopyTexImage2D(static_cast<GLenum>(c.x[0]),")
    source = source.replace("if (gos_spfx::copyMutableColor(", "gos_spfx::noteTex2DLevel(static_cast<GLenum>(c.x[0]), static_cast<GLint>(c.x[1]));\n    if (gos_spfx::copyMutableColor(")
    source = source.replace("glDeleteTextures(static_cast<GLsizei>(c.x[0]), static_cast<const GLuint*>(P(c.x[1])));", "gos_spfx::forgetTextures(static_cast<GLsizei>(c.x[0]), static_cast<const GLuint*>(P(c.x[1])));\n    glDeleteTextures(static_cast<GLsizei>(c.x[0]), static_cast<const GLuint*>(P(c.x[1])));")
    start = source.index("    void HostInfo(Ctx& c)")
    end = source.index("    void MachHostSelf(", start)
    if "info[1] = static_cast<int32_t>(ncpu);" not in source[start:end]:
        raise ValueError("Recheck the iOS 1.4.2 host_info implementation before applying this fix")
    fixed = Path(__file__).with_name("ios142_host_info.inc").read_text()
    rsp = (build / "lld_142.rsp").read_text()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        scratch = Path(temp)
        cpp = scratch / "spfx_android_gles3_142.cpp"
        obj = cpp.with_suffix(".o")
        library = scratch / "libil2cpp.so"
        cpp.write_text(source[:start] + fixed.rstrip() + "\n" + source[end:])
        sysroot = ndk / "sysroot"
        compiler = [
            ndk / "bin/clang++.exe", "--target=aarch64-linux-android21",
            f"--sysroot={sysroot}", "-isystem", sysroot / "usr/include/c++/v1",
            "-std=c++17", "-fPIC", "-fdata-sections", "-ffunction-sections",
            "-DNDEBUG", *(["-DGOSR_SPFX_CAMERA_TRACE=1"] if os.environ.get("GOS_IOS142_CAMERA_TRACE") == "1" else []), "-I", root / "gosrecomp-android/recomp/runtime",
            "-I", Path(__file__).resolve().parent,
        ]
        subprocess.run([*compiler, "-O2", "-c", cpp, "-o", obj], check=True)
        generated = root / "ios142/spfx_recomp/gen"

        def compile_task_unit(unit):
            source_file = scratch / (unit + ".cpp")
            src_txt = (generated / source_file.name).read_text()
            if unit in TASK_UNITS:
                src_txt = bind_task_atomics(unit, src_txt)
            src_txt, _ld, _st = bind_all_exclusive_atomics(src_txt)
            source_file.write_text(src_txt)
            target = source_file.with_suffix(".o")
            # Match the private translated units. Optimizing entire generated units
            # also rewrites thousands of guest functions outside this correction.
            subprocess.run([*compiler, "-O0", "-I", generated, "-c", source_file, "-o", target], check=True)
            return build / "spfx_objs" / target.name, target

        extra_atomic_units = [
            p.stem for p in sorted(generated.glob("recomp_*.cpp"))
            if p.stem not in TASK_UNITS
            and f'"{(build / "spfx_objs" / (p.stem + ".o")).as_posix()}"' in rsp
            and has_unpatched_exclusives(p.read_text(encoding="utf-8", errors="replace"))
        ]
        all_atomic_units = list(TASK_UNITS) + extra_atomic_units
        print(f"[v7-atomics] Recompiling {len(all_atomic_units)} SPFX units (TASK={len(TASK_UNITS)}, extra={len(extra_atomic_units)})...", flush=True)
        with ThreadPoolExecutor(max_workers=6) as pool:
            replacements = list(pool.map(compile_task_unit, all_atomic_units))
        replacements.extend(((build / "glue" / obj.name, obj), (build / library.name, library)))
        for original, replacement in replacements:
            old = f'"{original.as_posix()}"'
            if rsp.count(old) != 1:
                raise ValueError(f"Unexpected link manifest entry for {original.name}")
            rsp = rsp.replace(old, f'"{replacement.as_posix()}"')
        link = scratch / "link.rsp"
        if "EGL" not in rsp:
            if '"-lGLESv3"' in rsp:
                rsp = rsp.replace('"-lGLESv3"', '"-lGLESv3"\n"-lEGL"', 1)
            elif "-lGLESv3" in rsp:
                rsp = rsp.replace("-lGLESv3", "-lGLESv3\n-lEGL", 1)
        link.write_text(rsp)
        subprocess.run([lld, f"@{link}"], check=True)
        result = output / library.name
        library.replace(result)
        return result

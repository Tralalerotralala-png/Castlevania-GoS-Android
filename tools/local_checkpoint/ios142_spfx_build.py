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
import ios142_controller

UNITY_IL2CPP_INC = Path(r"C:\Program Files\Unity\Hub\Editor\2020.3.30f1\Editor\Data\il2cpp\libil2cpp")


def _wrap_controller_unit(src_text: str, rename_pairs: list[tuple[str, str]]) -> str:
    for old, new in rename_pairs:
        sig = f"void {old}(Ctx& c)"
        if src_text.count(sig) != 1:
            raise ValueError(f"Expected exactly 1 definition of {sig}, found {src_text.count(sig)}")
        src_text = src_text.replace(sig, f"void {new}(Ctx& c)", 1)
    return src_text


def build_host(root, ndk, lld, output, *, enable_controller_hooks=True, il2cpp_inc=UNITY_IL2CPP_INC):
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
    if os.environ.get("GOS_IOS142_CAMERA_TRACE") == "1":
        from spfx_camera_trace import bind_camera_trace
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
            "-Wno-parentheses-equality", "-DNDEBUG",
            *(["-DGOSR_SPFX_CAMERA_TRACE=1"] if os.environ.get("GOS_IOS142_CAMERA_TRACE") == "1" else []),
            "-I", root / "gosrecomp-android/recomp/runtime",
            "-I", Path(__file__).resolve().parent,
        ]
        obj_cache = output / ".obj_cache"
        obj_cache.mkdir(parents=True, exist_ok=True)
        import hashlib, shutil

        def cached_compile(src_text: str, extra_flags: list[str], tag: str) -> Path:
            h = hashlib.sha256(src_text.encode("utf-8")).hexdigest()[:16]
            key = f"{tag}-{h}"
            cached_o = obj_cache / f"{key}.o"
            if cached_o.is_file() and cached_o.stat().st_size > 0:
                dst_o = scratch / f"{key}.o"
                shutil.copy2(cached_o, dst_o)
                return dst_o
            tmp_cpp = scratch / f"{key}.cpp"
            tmp_o = scratch / f"{key}.o"
            tmp_cpp.write_text(src_text, encoding="utf-8", newline="\n")
            subprocess.run([*compiler, *extra_flags, "-c", tmp_cpp, "-o", tmp_o], check=True)
            shutil.copy2(tmp_o, cached_o)
            return tmp_o

        subprocess.run([*compiler, "-O2", "-c", cpp, "-o", obj], check=True)
        generated = root / "ios142/spfx_recomp/gen"

        def compile_task_unit(unit):
            src_txt = (generated / f"{unit}.cpp").read_text()
            if unit in TASK_UNITS:
                src_txt = bind_task_atomics(unit, src_txt)
            src_txt, _ld, _st = bind_all_exclusive_atomics(src_txt)
            target = cached_compile(src_txt, ["-O0", "-I", str(generated)], f"spfx_{unit}_O0")
            return build / "spfx_objs" / f"{unit}.o", target

        extra_atomic_units = [
            p.stem for p in sorted(generated.glob("recomp_*.cpp"))
            if p.stem not in TASK_UNITS
            and f'"{(build / "spfx_objs" / (p.stem + ".o")).as_posix()}"' in rsp
            and has_unpatched_exclusives(p.read_text(encoding="utf-8", errors="replace"))
        ]
        all_atomic_units = list(TASK_UNITS) + extra_atomic_units
        print(f"[v7-atomics] Preparing {len(all_atomic_units)} SPFX units (TASK={len(TASK_UNITS)}, extra={len(extra_atomic_units)})...", flush=True)
        extra_objs = []
        if enable_controller_hooks:
            ios142_controller.validate(root / "ios142/dump/script.json")
            recomp_src = root / "ios142/recomp"
            ctrl_cpp = scratch / "controller_hooks_android_ios142.cpp"
            ctrl_obj = scratch / "controller_hooks_android_ios142.o"
            ctrl_cpp.write_text(ios142_controller.HOOK_SOURCE, encoding="utf-8", newline="\n")
            subprocess.run([
                *compiler, "-stdlib=libc++", "-O2",
                "-I", il2cpp_inc,
                "-c", ctrl_cpp, "-o", ctrl_obj,
            ], check=True)
            extra_objs.append(ctrl_obj)
            ctrl_units = [
                ("recomp_014", [("f_226147c", "f_226147c_orig")]),
                ("recomp_015", [("f_2261858", "f_2261858_orig")]),
                ("recomp_102", [("f_22fda58", "f_22fda58_orig")]),
                ("recomp_103", [("f_15f2d54", "f_15f2d54_orig")]),
            ]
            def compile_ctrl_unit(item):
                uname, pairs = item
                patched_src = _wrap_controller_unit((recomp_src / f"{uname}.cpp").read_text(encoding="utf-8"), pairs)
                uobj = cached_compile(patched_src, ["-stdlib=libc++", "-O1", "-DANDROID", "-I", str(recomp_src)], f"ctrl_{uname}_O1")
                return build / "translated-objects" / f"{uname}.o", uobj
            with ThreadPoolExecutor(max_workers=min(12, os.cpu_count() or 6)) as cpool:
                ctrl_repls = list(cpool.map(compile_ctrl_unit, ctrl_units))
        else:
            ctrl_repls = []
        with ThreadPoolExecutor(max_workers=min(12, os.cpu_count() or 6)) as pool:
            replacements = list(pool.map(compile_task_unit, all_atomic_units))
        replacements.extend(ctrl_repls)
        replacements.extend(((build / "glue" / obj.name, obj), (build / library.name, library)))
        for original, replacement in replacements:
            old = f'"{original.as_posix()}"'
            if rsp.count(old) != 1:
                raise ValueError(f"Unexpected link manifest entry for {original.name} ({old})")
            rsp = rsp.replace(old, f'"{replacement.as_posix()}"')
        if extra_objs:
            extra_lines = "\n".join(f'"{o.as_posix()}"' for o in extra_objs)
            anchor = '"C://Program Files//Unity//Hub//Editor//2020.3.30f1//'
            if anchor not in rsp:
                raise ValueError("Missing Unity baselib.a anchor in link manifest")
            rsp = rsp.replace(anchor, extra_lines + "\n" + anchor, 1)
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

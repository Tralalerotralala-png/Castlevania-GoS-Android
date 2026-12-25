"""Translate Unity HLSLcc Metal (MSL) stages to GLSL ES, defaulting to 3.00."""
from __future__ import annotations
import re
from contextvars import ContextVar
import sys
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import msl2hlsl
from gles3_rewrite import (
    GLSL_PREFIX,
    GLSL_VEC,
    HELPER_DEFS,
    HELPER_GROUPS,
    TEXTURE_GLSL,
    _rewrite_exprs as _rewrite_exprs_with_kinds,
    glsl_type,
    rewrite_body_to_glsl as _rewrite_body_to_glsl,
    rewrite_comparisons as _rewrite_comparisons,
    select_helpers as _select_helpers,
    split_type_glsl,
    strip_half_literals as _strip_half_literals,
    tokenize_glsl as _tokenize_glsl,
    unflip_metal_y_in_vertex as _unflip_metal_y_in_vertex,
)

CORE_HELPER_DEFS = """precision highp sampler2D;
precision highp sampler3D;
precision highp samplerCube;
precision highp sampler2DArray;
precision highp sampler2DShadow;
precision highp samplerCubeShadow;
precision highp sampler2DArrayShadow;
#define HLSLCC_ENABLE_UNIFORM_BUFFERS 1
#if HLSLCC_ENABLE_UNIFORM_BUFFERS
#define UNITY_UNIFORM
#else
#define UNITY_UNIFORM uniform
#endif
#define UNITY_SUPPORTS_UNIFORM_LOCATION 1
#if UNITY_SUPPORTS_UNIFORM_LOCATION && __VERSION__ >= 310
#define UNITY_LOCATION(x) layout(location = x)
#define UNITY_BINDING(x) layout(binding = x, std140)
#else
#define UNITY_LOCATION(x)
#define UNITY_BINDING(x) layout(std140)
#endif
#define fma(a, b, c) ((a) * (b) + (c))
#define saturate(x) clamp((x), 0.0, 1.0)"""

_CURRENT_TEX_KINDS = ContextVar("shader_texture_kinds", default={})


def _rewrite_exprs(text: str) -> str:
    return _rewrite_exprs_with_kinds(text, _CURRENT_TEX_KINDS.get())

Unsupported = msl2hlsl.Unsupported


def parse_msl(msl: str) -> msl2hlsl.MslProgram:
    """Parse MSL subprogram while tolerating inline constexpr shadow samplers."""
    had_inline_head = bool(re.search(r"(?m)^constexpr\s+sampler\b", msl))
    cleaned = re.sub(r"constexpr\s+sampler\s+\w+\s*\([^;]*\)\s*;\s*\n?", "", msl, flags=re.S)
    p = msl2hlsl.parse(cleaned)
    # Convert constant array globals to GLSL syntax cleanly
    glsl_globals = []
    for g in p.globals:
        # e.g. "static const float4 ImmCB_0[16] = { ... };"
        m = re.fullmatch(r"static const\s+(\w+)\s+(\w+)\[(\d+)\]\s*=\s*\{(.*)\};", g, re.S)
        if not m:
            raise Unsupported(f"global {g[:60]}")
        gt = split_type_glsl(m.group(1))
        name, cnt, init = m.group(2), m.group(3), _strip_half_literals(m.group(4))
        init = re.sub(r"\b(float|half|int|uint|bool)([234]?)\(",
                      lambda mm: glsl_type({"half": "float"}.get(mm.group(1), mm.group(1)), int(mm.group(2) or 1)) + "(",
                      init)
        glsl_globals.append(f"const {gt} {name}[{cnt}] = {gt}[{cnt}]({init});")
    p.globals = glsl_globals
    p.had_inline_head = had_inline_head
    return p


def _extract_stage_uniforms_and_textures(prog: msl2hlsl.MslProgram):
    cb_names = []
    uniforms = []  # (name, base, n, array)
    textures = []  # (name, kind, treg)
    tex_kinds = {}
    stage_in = None
    sys_in = []
    for t, name, attr in prog.params:
        if t.endswith("&") and t.startswith("constant "):
            st = t[len("constant "): -1].strip()
            cb_names.append(name)
            for mb in prog.structs[st]:
                base, n = msl2hlsl.split_type(mb.type)
                uniforms.append((mb.name, base, n, mb.array))
        elif t.endswith("*"):
            raise Unsupported("buffer pointer parameter (instancing / structured buffer)")
        elif t == "sampler":
            pass
        elif attr and attr.startswith("texture"):
            mm = re.fullmatch(r"(\w+)<\s*(\w+)\s*,.*>", t)
            if not mm:
                raise Unsupported(f"texture param {t}")
            kind = mm.group(1)
            if kind not in TEXTURE_GLSL:
                raise Unsupported(f"texture type {kind}")
            treg = int(re.search(r"texture\s*\((\d+)\)", attr).group(1))
            tex_kinds[name] = kind
            textures.append((name, kind, treg))
        elif attr == "stage_in":
            stage_in = (t, name)
        elif attr in ("position", "instance_id", "base_instance", "front_facing", "vertex_id"):
            sys_in.append((t, name, attr))
        else:
            raise Unsupported(f"parameter {t} {name} [[{attr}]]")
    return cb_names, uniforms, textures, tex_kinds, stage_in, sys_in


def _emit_struct_defs(prog: msl2hlsl.MslProgram):
    out = []
    cb_structs = {t[len("constant "): -1].strip() for t, _, _ in prog.params if t.startswith("constant ")}
    for sname, members in prog.structs.items():
        if sname in cb_structs:
            continue
        out.append(f"struct {sname} {{")
        for mb in members:
            if mb.attr == "render_target_array_index":
                # Keep field on local struct so assignments compile, ignored when packing output
                out.append(f"    int {mb.name};")
                continue
            base, n = msl2hlsl.split_type(mb.type)
            arr = f"[{mb.array}]" if mb.array else ""
            out.append(f"    {glsl_type(base, n)} {mb.name}{arr};")
        out.append("};")
    return out


# Developer-only target contract. Never infer the game context from the build host,
# ABI or Android version. Freeze the choice before the builder starts its workers.
TMP_ES31 = bool(re.fullmatch(
    r"OpenGL ES 3\.[12](?: [^\r\n]+)?",
    os.environ.get("GOS_TMP_VERIFIED_GL_VERSION", ""),
))


def emit_pair_gles3(vs: msl2hlsl.MslProgram, fs: msl2hlsl.MslProgram, tex_unit_map: dict[str, int], shader_name: str = ""):
    """Emit combined '#ifdef VERTEX ... #endif\n#ifdef FRAGMENT ... #endif' GLSL ES source
    plus unified uniform/texture metadata for Unity's GLES3 subprogram blob.
    """
    varyings = msl2hlsl.union_varyings([vs, fs])

    v_cbs, v_unis, v_texs, v_tkinds, v_in, v_sys = _extract_stage_uniforms_and_textures(vs)
    f_cbs, f_unis, f_texs, f_tkinds, f_in, f_sys = _extract_stage_uniforms_and_textures(fs)
    explicit = TMP_ES31 and shader_name in (
        "TextMeshPro/Distance Field", "TextMeshPro Fixed/Distance Field"
    ) and "_MainTex" in tex_unit_map
    version = "#version 310 es" if explicit else "#version 300 es"

    def sampler(name, kind):
        # Location and unit are distinct. Reserve a small handle equal to the
        # existing serialized index, without changing the unit or relying on Unity macros.
        unit = tex_unit_map[name]
        prefix = f"layout(location = {unit})" if explicit else f"UNITY_LOCATION({unit})"
        return f"{prefix} uniform {TEXTURE_GLSL[kind]} {name};"

    # ---- VERTEX STAGE ----
    v_body = _rewrite_body_to_glsl(vs.body, v_cbs, v_tkinds, "_pack_vs")
    v_body = _unflip_metal_y_in_vertex(v_body, shader_name)
    v_lines = ["#ifdef VERTEX", version, "precision highp float;", "precision highp int;", _select_helpers(v_body)]
    for name, base, n, arr in v_unis:
        a = f"[{arr}]" if arr else ""
        v_lines.append(f"uniform {glsl_type(base, n)} {name}{a};")
    for name, kind, _ in v_texs:
        v_lines.append(sampler(name, kind))
    v_lines.extend(vs.globals)
    v_lines.extend(_emit_struct_defs(vs))

    vin_members = vs.structs[v_in[0]] if v_in else []
    for mb in vin_members:
        sem = msl2hlsl.semantic_of_attribute(mb.name)
        base, n = msl2hlsl.split_type(mb.type)
        v_lines.append(f"in {glsl_type(base, n)} in_{sem};")

    for sem, (base, n, interp) in varyings:
        q = "flat " if (interp == "flat" or base in ("int", "uint")) else ""
        v_lines.append(f"{q}out {glsl_type(base, n)} vs_{sem};")

    vout = vs.structs[vs.ret_type]
    pos_mb = next(mb for mb in vout if mb.attr == "position")
    v_by_sem = {mb.attr[5:-1].strip(): mb for mb in vout if mb.attr and mb.attr.startswith("user(")}

    v_lines.append(f"void _pack_vs({vs.ret_type} o) {{")
    v_lines.append(f"    gl_Position = o.{pos_mb.name};")
    for sem, (base, n, interp) in varyings:
        if sem in v_by_sem:
            mb = v_by_sem[sem]
            mb_n = msl2hlsl.split_type(mb.type)[1]
            if mb_n < n:
                v_lines.append(f"    vs_{sem} = {glsl_type(base, n)}(0);")
                v_lines.append(f"    vs_{sem}.{msl2hlsl.swz(mb_n)} = {glsl_type(base, mb_n)}(o.{mb.name});")
            else:
                v_lines.append(f"    vs_{sem} = {glsl_type(base, n)}(o.{mb.name});")
        else:
            v_lines.append(f"    vs_{sem} = {glsl_type(base, n)}(0);")
    v_lines.append("}")

    v_body_pre = []
    if v_in:
        v_body_pre.append(f"    {v_in[0]} _mtl_in;")
        for mb in vin_members:
            sem = msl2hlsl.semantic_of_attribute(mb.name)
            base, n = msl2hlsl.split_type(mb.type)
            v_body_pre.append(f"    _mtl_in.{mb.name} = {glsl_type(base, n)}(in_{sem});")
    for t, name, attr in v_sys:
        if attr == "instance_id":
            v_body_pre.append(f"    uint {name} = uint(gl_InstanceID);")
        elif attr == "vertex_id":
            v_body_pre.append(f"    uint {name} = uint(gl_VertexID);")
        elif attr == "base_instance":
            v_body_pre.append(f"    uint {name} = 0u;")
    v_lines.append("void main() {")
    v_lines.extend(v_body_pre)
    v_lines.append(v_body)
    v_lines.append("}")
    v_lines.append("#endif")

    # ---- FRAGMENT STAGE ----
    f_body = _rewrite_body_to_glsl(fs.body, f_cbs, f_tkinds, "_pack_fs")
    f_lines = ["#ifdef FRAGMENT", version, "precision highp float;", "precision highp int;", _select_helpers(f_body + "\n_sanitize_out(")]
    for name, base, n, arr in f_unis:
        a = f"[{arr}]" if arr else ""
        f_lines.append(f"uniform {glsl_type(base, n)} {name}{a};")
    for name, kind, _ in f_texs:
        f_lines.append(sampler(name, kind))
    f_lines.extend(fs.globals)
    f_lines.extend(_emit_struct_defs(fs))

    for sem, (base, n, interp) in varyings:
        q = "flat " if (interp == "flat" or base in ("int", "uint")) else ""
        f_lines.append(f"{q}in {glsl_type(base, n)} vs_{sem};")

    fout = fs.structs[fs.ret_type]
    fout_pack = []
    for mb in fout:
        mm = re.match(r"color\((?:xlt_remap_o\[)?(\d+)", mb.attr or "")
        base, n = msl2hlsl.split_type(mb.type)
        gtype = glsl_type(base, n)
        if mm:
            loc = int(mm.group(1))
            f_lines.append(f"layout(location = {loc}) out {gtype} SV_Target{loc};")
            if base == "float":
                fout_pack.append(f"    SV_Target{loc} = _sanitize_out({gtype}(o.{mb.name}));")
            else:
                fout_pack.append(f"    SV_Target{loc} = {gtype}(o.{mb.name});")
        elif (mb.attr or "").startswith("depth"):
            fout_pack.append(f"    gl_FragDepth = float(o.{mb.name});")
        else:
            raise Unsupported(f"fragment output [[{mb.attr}]]")

    f_lines.append(f"void _pack_fs({fs.ret_type} o) {{")
    f_lines.extend(fout_pack)
    f_lines.append("}")

    f_body_pre = []
    if f_in:
        fin_t, fin_n = f_in
        f_body_pre.append(f"    {fin_t} _mtl_in;")
        for mb in fs.structs[fin_t]:
            if mb.attr == "position":
                f_body_pre.append(f"    _mtl_in.{mb.name} = gl_FragCoord;")
            elif mb.attr and mb.attr.startswith("user("):
                sem = mb.attr[5:-1].strip()
                base, n = msl2hlsl.split_type(mb.type)
                v_n = dict(varyings)[sem][1]
                if n < v_n:
                    f_body_pre.append(f"    _mtl_in.{mb.name} = vs_{sem}.{msl2hlsl.swz(n)};")
                else:
                    f_body_pre.append(f"    _mtl_in.{mb.name} = {glsl_type(base, n)}(vs_{sem});")
            else:
                raise Unsupported(f"fragment input [[{mb.attr}]]")
    for t, name, attr in f_sys:
        if attr == "position":
            f_body_pre.append(f"    vec4 {name} = gl_FragCoord;")
        elif attr == "front_facing":
            f_body_pre.append(f"    bool {name} = gl_FrontFacing;")
        else:
            raise Unsupported(f"fragment sys attr {attr}")
    f_lines.append("void main() {")
    f_lines.extend(f_body_pre)
    f_lines.append(f_body)
    f_lines.append("}")
    f_lines.append("#endif")

    return "\n".join(v_lines + f_lines) + "\n"


STUB_GLES3 = """#ifdef VERTEX
#version 300 es
precision highp float;
in vec4 in_POSITION0;
void main() {
    gl_Position = vec4(0.0, 0.0, 0.0, 1.0);
}
#endif
#ifdef FRAGMENT
#version 300 es
precision highp float;
layout(location = 0) out vec4 SV_Target0;
void main() {
    discard;
    SV_Target0 = vec4(0.0);
}
#endif
"""

"""Translate Unity HLSLcc Metal (MSL) vertex/fragment subprograms to GLSL ES 3.00 (#version 300 es)."""
from __future__ import annotations
import re
from contextvars import ContextVar
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import msl2hlsl

Unsupported = msl2hlsl.Unsupported

TEXTURE_GLSL = {
    "texture2d": "sampler2D",
    "texture3d": "sampler3D",
    "texturecube": "samplerCube",
    "texture2d_array": "sampler2DArray",
    "texturecube_array": "samplerCubeArray",
    "depth2d": "sampler2DShadow",
    "depth2d_array": "sampler2DArrayShadow",
    "depthcube": "samplerCubeShadow",
}

GLSL_PREFIX = {
    "float": "float",
    "int": "int",
    "uint": "uint",
    "bool": "bool",
}

GLSL_VEC = {
    "float": "vec",
    "int": "ivec",
    "uint": "uvec",
    "bool": "bvec",
}


def glsl_type(base: str, n: int) -> str:
    return GLSL_PREFIX[base] if n == 1 else f"{GLSL_VEC[base]}{n}"


def split_type_glsl(t: str) -> str:
    base, n = msl2hlsl.split_type(t)
    return glsl_type(base, n)


def _strip_half_literals(s: str) -> str:
    def _repl(m):
        num, exp = m.group(1), m.group(2) or ""
        return f"{num}.0" if ("." not in num and not exp) else f"{num}{exp}"
    return re.sub(r"\b(\d+(?:\.\d*)?|\.\d+)([eE][+-]?\d+)?h\b", _repl, s)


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


def _strip_parens_rewrite(text: str, pat_str: str, fn) -> str:
    out, pos = [], 0
    pat = re.compile(pat_str)
    while True:
        m = pat.search(text, pos)
        if not m:
            out.append(text[pos:])
            return "".join(out)
        i = m.end()
        depth, j = 1, i
        while depth and j < len(text):
            depth += {"(": 1, ")": -1}.get(text[j], 0)
            j += 1
        args = msl2hlsl.split_args(text[i:j - 1])
        out.append(text[pos:m.start()])
        out.append(fn(m, [_rewrite_exprs(a) for a in args]))
        pos = j


_CURRENT_TEX_KINDS = ContextVar("shader_texture_kinds", default={})


def _rewrite_tex_call(m, args):
    tex, method = m.group(1), m.group(2)
    kind = _CURRENT_TEX_KINDS.get().get(tex, "texture2d")
    is_array = kind.endswith("_array")
    extra = {}
    plain = []
    for a in args:
        mm = re.fullmatch(r"(level|bias|gradient2d|min_lod_clamp)\((.*)\)", a, re.S)
        if mm:
            extra[mm.group(1)] = msl2hlsl.split_args(mm.group(2))
        else:
            plain.append(a)
    if method == "read":
        if not plain:
            raise Unsupported(f"{tex}.read has no coordinate argument")
        coord = plain[0]
        lod = plain[1] if len(plain) > 1 else "0"
        if is_array:
            slc = plain[1]
            lod = plain[2] if len(plain) > 2 else "0"
            return f"texelFetch({tex}, ivec3(ivec2({coord}), int({slc})), int({lod}))"
        if kind == "texture3d":
            return f"texelFetch({tex}, ivec3({coord}), int({lod}))"
        return f"texelFetch({tex}, ivec2({coord}), int({lod}))"
    # .sample / .sample_compare: plain = [sampler, coord, ...]
    if len(plain) < 2:
        raise Unsupported(f"{tex}.{method} has no sampler or coordinate argument")
    coord = plain[1]
    rest = plain[2:]
    if is_array:
        if not rest:
            raise Unsupported(f"{tex}.{method} has no array slice argument")
        slc = rest[0]
        rest = rest[1:]
        coord = f"vec3({coord}, float({slc}))"
    if method == "sample_compare":
        if not rest:
            raise Unsupported(f"{tex}.sample_compare has no reference argument")
        ref = rest[0]
        off = rest[1] if len(rest) > 1 else None
        pcoord = f"vec3({coord}, {ref})" if kind == "depth2d" else f"vec4({coord}, {ref})"
        if off is not None and kind == "depth2d":
            return f"textureOffset({tex}, {pcoord}, ivec2({off}))"
        return f"texture({tex}, {pcoord})"
    off = rest[0] if rest else None
    if off is not None and kind in ("texture2d", "texture2d_array", "texture3d"):
        ocast = f"ivec3({off})" if kind == "texture3d" else f"ivec2({off})"
        if "level" in extra:
            return f"textureLodOffset({tex}, {coord}, {extra['level'][0]}, {ocast})"
        if "gradient2d" in extra:
            return f"textureGradOffset({tex}, {coord}, {extra['gradient2d'][0]}, {extra['gradient2d'][1]}, {ocast})"
        if "bias" in extra:
            return f"textureOffset({tex}, {coord}, {ocast}, {extra['bias'][0]})"
        return f"textureOffset({tex}, {coord}, {ocast})"
    if "level" in extra:
        return f"textureLod({tex}, {coord}, {extra['level'][0]})"
    if "gradient2d" in extra:
        return f"textureGrad({tex}, {coord}, {extra['gradient2d'][0]}, {extra['gradient2d'][1]})"
    if "bias" in extra:
        return f"texture({tex}, {coord}, {extra['bias'][0]})"
    return f"texture({tex}, {coord})"


def _rewrite_exprs(text: str) -> str:
    text = _strip_parens_rewrite(text, r"\bselect\(", lambda m, a: f"_sel({a[0]}, {a[1]}, {a[2]})")
    text = _strip_parens_rewrite(text, r"\bbitFieldExtractU\(", lambda m, a: f"_bfeU({a[0]}, {a[1]}, {a[2]})")
    text = _strip_parens_rewrite(text, r"\b(\w+)\.(sample_compare|sample|read)\(", _rewrite_tex_call)
    return text


def _tokenize_glsl(text: str) -> list[str]:
    pat = re.compile(
        r"""\s+|[A-Za-z_]\w*|\d+(?:\.\d*)?(?:[eE][+-]?\d+)?[uUfF]?|\.\d+(?:[eE][+-]?\d+)?[uUfF]?|"""
        r"""<<=|>>=|<=|>=|==|!=|&&|\|\||\+\+|--|\+=|-=|\*=|/=|%=|&=|\|=|\^=|<<|>>|."""
    )
    return pat.findall(text)


_CMP_FN = {
    "<": "_lt",
    "<=": "_le",
    ">": "_gt",
    ">=": "_ge",
    "==": "_eq",
    "!=": "_ne",
}
_STOP_LEFT = {"(", "[", "{", ";", ",", "?", ":", "=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", "&&", "||", "&", "^", "|", "return", "case", "else"}
_STOP_RIGHT = {")", "]", "}", ";", ",", "?", ":", "=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", "&&", "||", "&", "^", "|", "<", "<=", ">", ">=", "==", "!="}


def _rewrite_flat_cmp(tokens: list[str], target_ops: set[str]) -> list[str]:
    i = 0
    out = list(tokens)
    while i < len(out):
        tok = out[i]
        if tok in target_ops:
            # Scan backward for LHS start at depth 0
            depth = 0
            l = i - 1
            while l >= 0:
                t = out[l]
                if t in (")", "]", "}"):
                    depth += 1
                elif t in ("(", "[", "{"):
                    if depth == 0:
                        break
                    depth -= 1
                elif depth == 0 and t in _STOP_LEFT:
                    break
                l -= 1
            l += 1
            while l < i and out[l].isspace():
                l += 1
            # Scan forward for RHS end at depth 0
            depth = 0
            r = i + 1
            while r < len(out):
                t = out[r]
                if t in ("(", "[", "{"):
                    depth += 1
                elif t in (")", "]", "}"):
                    if depth == 0:
                        break
                    depth -= 1
                elif depth == 0 and t in _STOP_RIGHT:
                    break
                r += 1
            r -= 1
            while r > i and out[r].isspace():
                r -= 1
            lhs = "".join(out[l:i]).strip()
            rhs = "".join(out[i + 1:r + 1]).strip()
            if lhs and rhs:
                call_tok = f"{_CMP_FN[tok]}({lhs}, {rhs})"
                out = out[:l] + [call_tok] + out[r + 1:]
                i = l + 1
                continue
        i += 1
    return out


def _rewrite_comparisons(text: str) -> str:
    tokens = _tokenize_glsl(text)
    def process_group(toks: list[str]) -> list[str]:
        res = []
        i = 0
        while i < len(toks):
            t = toks[i]
            if t in ("(", "["):
                close_ch = ")" if t == "(" else "]"
                depth = 1
                j = i + 1
                while j < len(toks) and depth > 0:
                    if toks[j] == t:
                        depth += 1
                    elif toks[j] == close_ch:
                        depth -= 1
                    j += 1
                inner = process_group(toks[i + 1:j - 1])
                res.append(t + "".join(inner) + (toks[j - 1] if j - 1 < len(toks) else close_ch))
                i = j
            else:
                res.append(t)
                i += 1
        res = _rewrite_flat_cmp(res, {"<", "<=", ">", ">="})
        res = _rewrite_flat_cmp(res, {"==", "!="})
        return res
    return "".join(process_group(tokens))


def _rewrite_body_to_glsl(body: str, cb_names: list[str], tex_kinds: dict[str, str], pack_fn: str) -> str:
    _CURRENT_TEX_KINDS.set(tex_kinds)
    b = body
    if not re.search(r"\bthread\s+\w+\s*[*&]", b):
        b = re.sub(r"\bthread\s+(?=[A-Za-z_])", "", b)
    if re.search(r"\b(thread|device|threadgroup)\b", b):
        raise Unsupported("address space qualifier in body")
    for cb in cb_names:
        b = re.sub(rf"\b{cb}\.", "", b)
    b = b.replace("mtl_FragCoord", "gl_FragCoord")
    b = b.replace("discard_fragment()", "discard")
    b = re.sub(r"\brsqrt\(", "_safe_rsqrt(", b)
    b = re.sub(r"\bsqrt\(", "_safe_sqrt(", b)
    b = re.sub(r"\bpow\(", "_safe_pow(", b)
    b = re.sub(r"\bdfdx\(", "dFdx(", b)
    b = re.sub(r"\bdfdy\(", "dFdy(", b)
    b = re.sub(r"\brint\(", "roundEven(", b)
    # Remove any C-style vec<T, N> templates -> TN
    b = re.sub(r"\bvec<(\w+),\s*(\d)>", lambda m: split_type_glsl(m.group(1) + m.group(2)), b)
    # Metal half literals like 1.0h, 0h, or 1e-5h
    b = _strip_half_literals(b)
    # as_type<T>(x) -> _as_<T>(x)
    b = re.sub(r"\bas_type<(float|half|uint|int|short|ushort)([234]?)>\(",
               lambda m: f"_as_{'float' if m.group(1)=='half' else ('int' if m.group(1)=='short' else ('uint' if m.group(1)=='ushort' else m.group(1)))}{m.group(2)}(", b)
    # Type identifiers: half/float/int/short/ushort/uint/bool + 2/3/4
    def repl_type(m):
        base = {"half": "float", "short": "int", "ushort": "uint"}.get(m.group(1), m.group(1))
        n = int(m.group(2) or 1)
        return glsl_type(base, n)
    b = re.sub(r"\b(float|half|int|uint|bool|short|ushort)([234]?)\b", repl_type, b)
    # Strip Metal constexpr sampler inside body if any
    b = re.sub(r"constexpr\s+sampler\s+\w+\s*\([^;]*\)\s*;\s*\n?", "", b, flags=re.S)
    b = _rewrite_exprs(b)
    b = re.sub(r"\binput\b", "_mtl_in", b)
    b = re.sub(r"\boutput\b", "_mtl_out", b)
    # Handle returns cleanly (`return output;` or unused `output.mtl_Layer = ...;`)
    b = re.sub(r"\breturn\s+_mtl_out\s*;", f"{pack_fn}(_mtl_out); return;", b)
    b = _rewrite_comparisons(b)
    return b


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

_G_RSQRT = """float _safe_rsqrt(float x) { return inversesqrt(max(x, 1e-12)); }
vec2 _safe_rsqrt(vec2 x) { return inversesqrt(max(x, vec2(1e-12))); }
vec3 _safe_rsqrt(vec3 x) { return inversesqrt(max(x, vec3(1e-12))); }
vec4 _safe_rsqrt(vec4 x) { return inversesqrt(max(x, vec4(1e-12))); }"""

_G_SQRT = """float _safe_sqrt(float x) { return sqrt(max(x, 0.0)); }
vec2 _safe_sqrt(vec2 x) { return sqrt(max(x, vec2(0.0))); }
vec3 _safe_sqrt(vec3 x) { return sqrt(max(x, vec3(0.0))); }
vec4 _safe_sqrt(vec4 x) { return sqrt(max(x, vec4(0.0))); }"""

_G_POW = """float _safe_pow(float x, float y) { return pow(max(x, 1e-6), y); }
vec2 _safe_pow(vec2 x, vec2 y) { return pow(max(x, vec2(1e-6)), y); }
vec3 _safe_pow(vec3 x, vec3 y) { return pow(max(x, vec3(1e-6)), y); }
vec4 _safe_pow(vec4 x, vec4 y) { return pow(max(x, vec4(1e-6)), y); }"""

_G_SANITIZE = """float _sanitize_out(float v) { return (isnan(v) || isinf(v)) ? 0.0 : clamp(v, -65504.0, 65504.0); }
vec2 _sanitize_out(vec2 v) { return vec2(_sanitize_out(v.x), _sanitize_out(v.y)); }
vec3 _sanitize_out(vec3 v) { return vec3(_sanitize_out(v.x), _sanitize_out(v.y), _sanitize_out(v.z)); }
vec4 _sanitize_out(vec4 v) { return vec4(_sanitize_out(v.x), _sanitize_out(v.y), _sanitize_out(v.z), _sanitize_out(v.w)); }"""

_G_AS_FLOAT = """float _as_float(int x) { return intBitsToFloat(x); }
float _as_float(uint x) { return uintBitsToFloat(x); }
float _as_float(float x) { return x; }
vec2 _as_float2(ivec2 x) { return intBitsToFloat(x); }
vec2 _as_float2(uvec2 x) { return uintBitsToFloat(x); }
vec3 _as_float3(ivec3 x) { return intBitsToFloat(x); }
vec3 _as_float3(uvec3 x) { return uintBitsToFloat(x); }
vec4 _as_float4(ivec4 x) { return intBitsToFloat(x); }
vec4 _as_float4(uvec4 x) { return uintBitsToFloat(x); }"""

_G_AS_UINT = """uint _as_uint(float x) { return floatBitsToUint(x); }
uint _as_uint(int x) { return uint(x); }
uint _as_uint(uint x) { return x; }
uvec2 _as_uint2(vec2 x) { return floatBitsToUint(x); }
uvec3 _as_uint3(vec3 x) { return floatBitsToUint(x); }
uvec4 _as_uint4(vec4 x) { return floatBitsToUint(x); }"""

_G_AS_INT = """int _as_int(float x) { return floatBitsToInt(x); }
int _as_int(uint x) { return int(x); }
int _as_int(int x) { return x; }
ivec2 _as_int2(vec2 x) { return floatBitsToInt(x); }
ivec3 _as_int3(vec3 x) { return floatBitsToInt(x); }
ivec4 _as_int4(vec4 x) { return floatBitsToInt(x); }"""

_G_SEL = """bool _sel(bool a, bool b, bool c) { return c ? b : a; }
bvec2 _sel(bvec2 a, bvec2 b, bvec2 c) { return bvec2(c.x ? b.x : a.x, c.y ? b.y : a.y); }
bvec3 _sel(bvec3 a, bvec3 b, bvec3 c) { return bvec3(c.x ? b.x : a.x, c.y ? b.y : a.y, c.z ? b.z : a.z); }
bvec4 _sel(bvec4 a, bvec4 b, bvec4 c) { return bvec4(c.x ? b.x : a.x, c.y ? b.y : a.y, c.z ? b.z : a.z, c.w ? b.w : a.w); }
float _sel(float a, float b, bool c) { return c ? b : a; }
vec2 _sel(vec2 a, vec2 b, bool c) { return c ? b : a; }
vec3 _sel(vec3 a, vec3 b, bool c) { return c ? b : a; }
vec4 _sel(vec4 a, vec4 b, bool c) { return c ? b : a; }
vec2 _sel(vec2 a, vec2 b, bvec2 c) { return mix(a, b, c); }
vec3 _sel(vec3 a, vec3 b, bvec3 c) { return mix(a, b, c); }
vec4 _sel(vec4 a, vec4 b, bvec4 c) { return mix(a, b, c); }
int _sel(int a, int b, bool c) { return c ? b : a; }
ivec2 _sel(ivec2 a, ivec2 b, bool c) { return c ? b : a; }
ivec3 _sel(ivec3 a, ivec3 b, bool c) { return c ? b : a; }
ivec4 _sel(ivec4 a, ivec4 b, bool c) { return c ? b : a; }
ivec2 _sel(ivec2 a, ivec2 b, bvec2 c) { return ivec2(c.x ? b.x : a.x, c.y ? b.y : a.y); }
ivec3 _sel(ivec3 a, ivec3 b, bvec3 c) { return ivec3(c.x ? b.x : a.x, c.y ? b.y : a.y, c.z ? b.z : a.z); }
ivec4 _sel(ivec4 a, ivec4 b, bvec4 c) { return ivec4(c.x ? b.x : a.x, c.y ? b.y : a.y, c.z ? b.z : a.z, c.w ? b.w : a.w); }
uint _sel(uint a, uint b, bool c) { return c ? b : a; }
uvec2 _sel(uvec2 a, uvec2 b, bool c) { return c ? b : a; }
uvec3 _sel(uvec3 a, uvec3 b, bool c) { return c ? b : a; }
uvec4 _sel(uvec4 a, uvec4 b, bool c) { return c ? b : a; }
uvec2 _sel(uvec2 a, uvec2 b, bvec2 c) { return uvec2(c.x ? b.x : a.x, c.y ? b.y : a.y); }
uvec3 _sel(uvec3 a, uvec3 b, bvec3 c) { return uvec3(c.x ? b.x : a.x, c.y ? b.y : a.y, c.z ? b.z : a.z); }
uvec4 _sel(uvec4 a, uvec4 b, bvec4 c) { return uvec4(c.x ? b.x : a.x, c.y ? b.y : a.y, c.z ? b.z : a.z, c.w ? b.w : a.w); }"""

_G_BFE = """uint _bfeU(uint v, int o, int n) { return bitfieldExtract(v, o, n); }
uvec2 _bfeU(uvec2 v, int o, int n) { return bitfieldExtract(v, o, n); }
uvec3 _bfeU(uvec3 v, int o, int n) { return bitfieldExtract(v, o, n); }
uvec4 _bfeU(uvec4 v, int o, int n) { return bitfieldExtract(v, o, n); }
uint _bfeU(uint v, uint o, uint n) { return bitfieldExtract(v, int(o), int(n)); }"""

_G_LT = """bool _lt(float a, float b) { return a < b; }
bool _lt(int a, int b) { return a < b; }
bool _lt(uint a, uint b) { return a < b; }
bvec2 _lt(vec2 a, vec2 b) { return lessThan(a, b); }
bvec3 _lt(vec3 a, vec3 b) { return lessThan(a, b); }
bvec4 _lt(vec4 a, vec4 b) { return lessThan(a, b); }
bvec2 _lt(ivec2 a, ivec2 b) { return lessThan(a, b); }
bvec3 _lt(ivec3 a, ivec3 b) { return lessThan(a, b); }
bvec4 _lt(ivec4 a, ivec4 b) { return lessThan(a, b); }
bvec2 _lt(uvec2 a, uvec2 b) { return lessThan(a, b); }
bvec3 _lt(uvec3 a, uvec3 b) { return lessThan(a, b); }
bvec4 _lt(uvec4 a, uvec4 b) { return lessThan(a, b); }
bvec2 _lt(vec2 a, float b) { return lessThan(a, vec2(b)); }
bvec3 _lt(vec3 a, float b) { return lessThan(a, vec3(b)); }
bvec4 _lt(vec4 a, float b) { return lessThan(a, vec4(b)); }
bvec2 _lt(float a, vec2 b) { return lessThan(vec2(a), b); }
bvec3 _lt(float a, vec3 b) { return lessThan(vec3(a), b); }
bvec4 _lt(float a, vec4 b) { return lessThan(vec4(a), b); }"""

_G_LE = """bool _le(float a, float b) { return a <= b; }
bool _le(int a, int b) { return a <= b; }
bool _le(uint a, uint b) { return a <= b; }
bvec2 _le(vec2 a, vec2 b) { return lessThanEqual(a, b); }
bvec3 _le(vec3 a, vec3 b) { return lessThanEqual(a, b); }
bvec4 _le(vec4 a, vec4 b) { return lessThanEqual(a, b); }
bvec2 _le(ivec2 a, ivec2 b) { return lessThanEqual(a, b); }
bvec3 _le(ivec3 a, ivec3 b) { return lessThanEqual(a, b); }
bvec4 _le(ivec4 a, ivec4 b) { return lessThanEqual(a, b); }
bvec2 _le(uvec2 a, uvec2 b) { return lessThanEqual(a, b); }
bvec3 _le(uvec3 a, uvec3 b) { return lessThanEqual(a, b); }
bvec4 _le(uvec4 a, uvec4 b) { return lessThanEqual(a, b); }
bvec2 _le(vec2 a, float b) { return lessThanEqual(a, vec2(b)); }
bvec3 _le(vec3 a, float b) { return lessThanEqual(a, vec3(b)); }
bvec4 _le(vec4 a, float b) { return lessThanEqual(a, vec4(b)); }
bvec2 _le(float a, vec2 b) { return lessThanEqual(vec2(a), b); }
bvec3 _le(float a, vec3 b) { return lessThanEqual(vec3(a), b); }
bvec4 _le(float a, vec4 b) { return lessThanEqual(vec4(a), b); }"""

_G_GT = """bool _gt(float a, float b) { return a > b; }
bool _gt(int a, int b) { return a > b; }
bool _gt(uint a, uint b) { return a > b; }
bvec2 _gt(vec2 a, vec2 b) { return greaterThan(a, b); }
bvec3 _gt(vec3 a, vec3 b) { return greaterThan(a, b); }
bvec4 _gt(vec4 a, vec4 b) { return greaterThan(a, b); }
bvec2 _gt(ivec2 a, ivec2 b) { return greaterThan(a, b); }
bvec3 _gt(ivec3 a, ivec3 b) { return greaterThan(a, b); }
bvec4 _gt(ivec4 a, ivec4 b) { return greaterThan(a, b); }
bvec2 _gt(uvec2 a, uvec2 b) { return greaterThan(a, b); }
bvec3 _gt(uvec3 a, uvec3 b) { return greaterThan(a, b); }
bvec4 _gt(uvec4 a, uvec4 b) { return greaterThan(a, b); }
bvec2 _gt(vec2 a, float b) { return greaterThan(a, vec2(b)); }
bvec3 _gt(vec3 a, float b) { return greaterThan(a, vec3(b)); }
bvec4 _gt(vec4 a, float b) { return greaterThan(a, vec4(b)); }
bvec2 _gt(float a, vec2 b) { return greaterThan(vec2(a), b); }
bvec3 _gt(float a, vec3 b) { return greaterThan(vec3(a), b); }
bvec4 _gt(float a, vec4 b) { return greaterThan(vec4(a), b); }"""

_G_GE = """bool _ge(float a, float b) { return a >= b; }
bool _ge(int a, int b) { return a >= b; }
bool _ge(uint a, uint b) { return a >= b; }
bvec2 _ge(vec2 a, vec2 b) { return greaterThanEqual(a, b); }
bvec3 _ge(vec3 a, vec3 b) { return greaterThanEqual(a, b); }
bvec4 _ge(vec4 a, vec4 b) { return greaterThanEqual(a, b); }
bvec2 _ge(ivec2 a, ivec2 b) { return greaterThanEqual(a, b); }
bvec3 _ge(ivec3 a, ivec3 b) { return greaterThanEqual(a, b); }
bvec4 _ge(ivec4 a, ivec4 b) { return greaterThanEqual(a, b); }
bvec2 _ge(uvec2 a, uvec2 b) { return greaterThanEqual(a, b); }
bvec3 _ge(uvec3 a, uvec3 b) { return greaterThanEqual(a, b); }
bvec4 _ge(uvec4 a, uvec4 b) { return greaterThanEqual(a, b); }
bvec2 _ge(vec2 a, float b) { return greaterThanEqual(a, vec2(b)); }
bvec3 _ge(vec3 a, float b) { return greaterThanEqual(a, vec3(b)); }
bvec4 _ge(vec4 a, float b) { return greaterThanEqual(a, vec4(b)); }
bvec2 _ge(float a, vec2 b) { return greaterThanEqual(vec2(a), b); }
bvec3 _ge(float a, vec3 b) { return greaterThanEqual(vec3(a), b); }
bvec4 _ge(float a, vec4 b) { return greaterThanEqual(vec4(a), b); }"""

_G_EQ = """bool _eq(float a, float b) { return a == b; }
bool _eq(int a, int b) { return a == b; }
bool _eq(uint a, uint b) { return a == b; }
bool _eq(int a, uint b) { return uint(a) == b; }
bool _eq(uint a, int b) { return a == uint(b); }
bool _eq(bool a, bool b) { return a == b; }
bvec2 _eq(vec2 a, vec2 b) { return equal(a, b); }
bvec3 _eq(vec3 a, vec3 b) { return equal(a, b); }
bvec4 _eq(vec4 a, vec4 b) { return equal(a, b); }
bvec2 _eq(ivec2 a, ivec2 b) { return equal(a, b); }
bvec3 _eq(ivec3 a, ivec3 b) { return equal(a, b); }
bvec4 _eq(ivec4 a, ivec4 b) { return equal(a, b); }
bvec2 _eq(uvec2 a, uvec2 b) { return equal(a, b); }
bvec3 _eq(uvec3 a, uvec3 b) { return equal(a, b); }
bvec4 _eq(uvec4 a, uvec4 b) { return equal(a, b); }
bvec2 _eq(bvec2 a, bvec2 b) { return equal(a, b); }
bvec3 _eq(bvec3 a, bvec3 b) { return equal(a, b); }
bvec4 _eq(bvec4 a, bvec4 b) { return equal(a, b); }
bvec2 _eq(vec2 a, float b) { return equal(a, vec2(b)); }
bvec3 _eq(vec3 a, float b) { return equal(a, vec3(b)); }
bvec4 _eq(vec4 a, float b) { return equal(a, vec4(b)); }
bvec2 _eq(float a, vec2 b) { return equal(vec2(a), b); }
bvec3 _eq(float a, vec3 b) { return equal(vec3(a), b); }
bvec4 _eq(float a, vec4 b) { return equal(vec4(a), b); }"""

_G_NE = """bool _ne(float a, float b) { return a != b; }
bool _ne(int a, int b) { return a != b; }
bool _ne(uint a, uint b) { return a != b; }
bool _ne(int a, uint b) { return uint(a) != b; }
bool _ne(uint a, int b) { return a != uint(b); }
bool _ne(bool a, bool b) { return a != b; }
bvec2 _ne(vec2 a, vec2 b) { return notEqual(a, b); }
bvec3 _ne(vec3 a, vec3 b) { return notEqual(a, b); }
bvec4 _ne(vec4 a, vec4 b) { return notEqual(a, b); }
bvec2 _ne(ivec2 a, ivec2 b) { return notEqual(a, b); }
bvec3 _ne(ivec3 a, ivec3 b) { return notEqual(a, b); }
bvec4 _ne(ivec4 a, ivec4 b) { return notEqual(a, b); }
bvec2 _ne(uvec2 a, uvec2 b) { return notEqual(a, b); }
bvec3 _ne(uvec3 a, uvec3 b) { return notEqual(a, b); }
bvec4 _ne(uvec4 a, uvec4 b) { return notEqual(a, b); }
bvec2 _ne(bvec2 a, bvec2 b) { return notEqual(a, b); }
bvec3 _ne(bvec3 a, bvec3 b) { return notEqual(a, b); }
bvec4 _ne(bvec4 a, bvec4 b) { return notEqual(a, b); }
bvec2 _ne(vec2 a, float b) { return notEqual(a, vec2(b)); }
bvec3 _ne(vec3 a, float b) { return notEqual(a, vec3(b)); }
bvec4 _ne(vec4 a, float b) { return notEqual(a, vec4(b)); }
bvec2 _ne(float a, vec2 b) { return notEqual(vec2(a), b); }
bvec3 _ne(float a, vec3 b) { return notEqual(vec3(a), b); }
bvec4 _ne(float a, vec4 b) { return notEqual(vec4(a), b); }"""

HELPER_GROUPS = (
    ("_safe_rsqrt", _G_RSQRT),
    ("_safe_sqrt", _G_SQRT),
    ("_safe_pow", _G_POW),
    ("_sanitize_out", _G_SANITIZE),
    ("_as_float", _G_AS_FLOAT),
    ("_as_uint", _G_AS_UINT),
    ("_as_int", _G_AS_INT),
    ("_sel", _G_SEL),
    ("_bfeU", _G_BFE),
    ("_lt", _G_LT),
    ("_le", _G_LE),
    ("_gt", _G_GT),
    ("_ge", _G_GE),
    ("_eq", _G_EQ),
    ("_ne", _G_NE),
)

HELPER_DEFS = "\n".join([CORE_HELPER_DEFS, *(grp for _, grp in HELPER_GROUPS)])


def _select_helpers(code: str) -> str:
    parts = [CORE_HELPER_DEFS]
    for prefix, block in HELPER_GROUPS:
        if re.search(rf"\b{prefix}[234]?\(", code):
            parts.append(block)
    return "\n".join(parts) + "\n"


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


def _unflip_metal_y_in_vertex(body: str, shader_name: str) -> str:
    """Undo compile-time UNITY_UV_STARTS_AT_TOP=1 Metal Y-flips when targeting GLES3 (UNITY_UV_STARTS_AT_TOP=0)."""
    if shader_name.startswith("Hidden/PostProcessing/"):
        body = re.sub(
            r"fma\(([^,\n]+),\s*vec2\(0\.5,\s*-0\.5\),\s*vec2\(0\.5,\s*0\.5\)\)",
            r"fma(\1, vec2(0.5, 0.5), vec2(0.5, 0.5))",
            body,
        )
        body = re.sub(
            r"fma\(([^,\n]+),\s*vec2\(0\.5,\s*-0\.5\),\s*vec2\(0\.0,\s*1\.0\)\)",
            r"((\1) * vec2(0.5, 0.5))",
            body,
        )
        body = re.sub(
            r"fma\(([^,\n]+),\s*vec4\(0\.5,\s*-0\.5,\s*0\.5,\s*-0\.5\),\s*vec4\(0\.0,\s*1\.0,\s*0\.0,\s*1\.0\)\)",
            r"((\1) * vec4(0.5, 0.5, 0.5, 0.5))",
            body,
        )
        if shader_name.startswith(("Hidden/PostProcessing/CopyStd", "Hidden/PostProcessing/SubpixelMorphologicalAntialiasing", "Hidden/PostProcessing/Debug/")):
            body = re.sub(
                r"fma\(([^,\n]+),\s*vec2\(1\.0,\s*-1\.0\),\s*vec2\(0\.0,\s*1\.0\)\)",
                r"(\1)",
                body,
            )
            body = body.replace("vec2(0.5, -0.5)", "vec2(0.5, 0.5)")
    elif shader_name == "Particles/Standard Unlit":
        body = re.sub(
            r"\*\s*vec3\(0\.5,\s*0\.5,\s*-0\.5\)",
            "* vec3(0.5, 0.5, 0.5)",
            body,
        )
        body = re.sub(
            r"fma\(([^,\n]+),\s*vec2\(0\.5,\s*-0\.5\),\s*([^)\n]+)\)",
            r"fma(\1, vec2(0.5, 0.5), \2)",
            body,
        )
    return body


def emit_pair_gles3(vs: msl2hlsl.MslProgram, fs: msl2hlsl.MslProgram, tex_unit_map: dict[str, int], shader_name: str = ""):
    """Emit combined '#ifdef VERTEX ... #endif\n#ifdef FRAGMENT ... #endif' GLSL ES 3.00 source
    plus unified uniform/texture metadata for Unity's GLES3 subprogram blob.
    """
    varyings = msl2hlsl.union_varyings([vs, fs])

    v_cbs, v_unis, v_texs, v_tkinds, v_in, v_sys = _extract_stage_uniforms_and_textures(vs)
    f_cbs, f_unis, f_texs, f_tkinds, f_in, f_sys = _extract_stage_uniforms_and_textures(fs)

    # ---- VERTEX STAGE ----
    v_body = _rewrite_body_to_glsl(vs.body, v_cbs, v_tkinds, "_pack_vs")
    v_body = _unflip_metal_y_in_vertex(v_body, shader_name)
    v_lines = ["#ifdef VERTEX", "#version 300 es", "precision highp float;", "precision highp int;", _select_helpers(v_body)]
    for name, base, n, arr in v_unis:
        a = f"[{arr}]" if arr else ""
        v_lines.append(f"uniform {glsl_type(base, n)} {name}{a};")
    for name, kind, _ in v_texs:
        unit = tex_unit_map[name]
        v_lines.append(f"UNITY_LOCATION({unit}) uniform {TEXTURE_GLSL[kind]} {name};")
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
    f_lines = ["#ifdef FRAGMENT", "#version 300 es", "precision highp float;", "precision highp int;", _select_helpers(f_body + "\n_sanitize_out(")]
    for name, base, n, arr in f_unis:
        a = f"[{arr}]" if arr else ""
        f_lines.append(f"uniform {glsl_type(base, n)} {name}{a};")
    for name, kind, _ in f_texs:
        unit = tex_unit_map[name]
        f_lines.append(f"UNITY_LOCATION({unit}) uniform {TEXTURE_GLSL[kind]} {name};")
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

"""Pure-data MSL -> GLSL ES 3.00 string/token/helper rewriting passes."""
from __future__ import annotations

import os
import re
import sys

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


def strip_half_literals(s: str) -> str:
    def _repl(m):
        num, exp = m.group(1), m.group(2) or ""
        return f"{num}.0" if ("." not in num and not exp) else f"{num}{exp}"

    return re.sub(r"\b(\d+(?:\.\d*)?|\.\d+)([eE][+-]?\d+)?h\b", _repl, s)


def _strip_parens_rewrite(text: str, pat_str: str, fn, tex_kinds: dict[str, str]) -> str:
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
        args = msl2hlsl.split_args(text[i : j - 1])
        out.append(text[pos : m.start()])
        out.append(fn(m, [_rewrite_exprs(a, tex_kinds) for a in args]))
        pos = j


def _rewrite_tex_call(m, args: list[str], tex_kinds: dict[str, str]) -> str:
    tex, method = m.group(1), m.group(2)
    kind = tex_kinds.get(tex, "texture2d")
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


def _rewrite_exprs(text: str, tex_kinds: dict[str, str]) -> str:
    text = _strip_parens_rewrite(
        text, r"\bselect\(", lambda m, a: f"_sel({a[0]}, {a[1]}, {a[2]})", tex_kinds
    )
    text = _strip_parens_rewrite(
        text, r"\bbitFieldExtractU\(", lambda m, a: f"_bfeU({a[0]}, {a[1]}, {a[2]})", tex_kinds
    )
    text = _strip_parens_rewrite(
        text,
        r"\b(\w+)\.(sample_compare|sample|read)\(",
        lambda m, a: _rewrite_tex_call(m, a, tex_kinds),
        tex_kinds,
    )
    return text


def tokenize_glsl(text: str) -> list[str]:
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
_STOP_LEFT = {
    "(", "[", "{", ";", ",", "?", ":", "=", "+=", "-=", "*=", "/=", "%=",
    "&=", "|=", "^=", "<<=", ">>=", "&&", "||", "&", "^", "|", "return", "case", "else",
}
_STOP_RIGHT = {
    ")", "]", "}", ";", ",", "?", ":", "=", "+=", "-=", "*=", "/=", "%=",
    "&=", "|=", "^=", "<<=", ">>=", "&&", "||", "&", "^", "|",
    "<", "<=", ">", ">=", "==", "!=",
}


def _rewrite_flat_cmp(tokens: list[str], target_ops: set[str]) -> list[str]:
    i = 0
    out = list(tokens)
    while i < len(out):
        tok = out[i]
        if tok in target_ops:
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
            rhs = "".join(out[i + 1 : r + 1]).strip()
            if lhs and rhs:
                call_tok = f"{_CMP_FN[tok]}({lhs}, {rhs})"
                out = out[:l] + [call_tok] + out[r + 1 :]
                i = l + 1
                continue
        i += 1
    return out


def rewrite_comparisons(text: str) -> str:
    tokens = tokenize_glsl(text)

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
                inner = process_group(toks[i + 1 : j - 1])
                res.append(t + "".join(inner) + (toks[j - 1] if j - 1 < len(toks) else close_ch))
                i = j
            else:
                res.append(t)
                i += 1
        res = _rewrite_flat_cmp(res, {"<", "<=", ">", ">="})
        res = _rewrite_flat_cmp(res, {"==", "!="})
        return res

    return "".join(process_group(tokens))


def rewrite_body_to_glsl(body: str, cb_names: list[str], tex_kinds: dict[str, str], pack_fn: str) -> str:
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
    b = re.sub(r"\bvec<(\w+),\s*(\d)>", lambda m: split_type_glsl(m.group(1) + m.group(2)), b)
    b = strip_half_literals(b)
    b = re.sub(
        r"\bas_type<(float|half|uint|int|short|ushort)([234]?)>\(",
        lambda m: f"_as_{'float' if m.group(1) == 'half' else ('int' if m.group(1) == 'short' else ('uint' if m.group(1) == 'ushort' else m.group(1)))}{m.group(2)}(",
        b,
    )

    def repl_type(m):
        base = {"half": "float", "short": "int", "ushort": "uint"}.get(m.group(1), m.group(1))
        n = int(m.group(2) or 1)
        return glsl_type(base, n)

    b = re.sub(r"\b(float|half|int|uint|bool|short|ushort)([234]?)\b", repl_type, b)
    b = re.sub(r"constexpr\s+sampler\s+\w+\s*\([^;]*\)\s*;\s*\n?", "", b, flags=re.S)
    b = _rewrite_exprs(b, tex_kinds)
    b = re.sub(r"\binput\b", "_mtl_in", b)
    b = re.sub(r"\boutput\b", "_mtl_out", b)
    b = re.sub(r"\breturn\s+_mtl_out\s*;", f"{pack_fn}(_mtl_out); return;", b)
    b = rewrite_comparisons(b)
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


def select_helpers(code: str) -> str:
    parts = [CORE_HELPER_DEFS]
    for prefix, block in HELPER_GROUPS:
        if re.search(rf"\b{prefix}[234]?\(", code):
            parts.append(block)
    return "\n".join(parts) + "\n"


def unflip_metal_y_in_vertex(body: str, shader_name: str) -> str:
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
# >>> rust-anything: gles3-rewrite-rs is on. `rust-anything disable ../../rust/gles3-rewrite-rs` removes this block.
def _rust_anything_gles3_rewrite_rs():
    import importlib, os, sys
    mode = os.environ.get("RUST_ANYTHING_MODE")
    if mode == "old" or os.environ.get("RUST_ANYTHING_UNIT_GLES3_REWRITE") == "original":
        return
    at = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../rust/gles3-rewrite-rs/python"))
    sys.path.insert(0, at)
    try:
        native = importlib.import_module("gles3_rewrite_rs")
    except ImportError:
        if mode == "new":
            raise
        return
    finally:
        sys.path.remove(at)
    globals().update({name: getattr(native, name) for name in ["strip_half_literals", "tokenize_glsl", "rewrite_comparisons", "rewrite_body_to_glsl", "select_helpers"]})


_rust_anything_gles3_rewrite_rs()
del _rust_anything_gles3_rewrite_rs
# <<< rust-anything: gles3-rewrite-rs

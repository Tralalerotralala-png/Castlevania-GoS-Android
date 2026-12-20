//! The Rust port of `tools/shaders/gles3_rewrite.py`.

#![forbid(unsafe_code)]

use fancy_regex::Regex as FancyRegex;
use regex::Regex;
use serde_json::Value;
use std::collections::{HashMap, HashSet};
use std::sync::{LazyLock, Mutex};

macro_rules! compiled_re {
    ($pat:expr) => {{
        static CELL: LazyLock<Result<Regex, String>> =
            LazyLock::new(|| Regex::new($pat).map_err(|e| format!("re.error: {e}")));
        CELL.as_ref().map_err(Clone::clone)
    }};
}

fn tex_kind_lookup(tex_kinds: &Value, tex: &str) -> Result<String, String> {
    let Some(map) = tex_kinds.as_object() else {
        return Err("AttributeError: 'tex_kinds' object has no attribute 'get'".to_owned());
    };
    Ok(map
        .get(tex)
        .and_then(Value::as_str)
        .unwrap_or("texture2d")
        .to_owned())
}

fn glsl_type_str(base: &str, n: i64) -> Result<String, String> {
    if n == 1 {
        match base {
            "float" | "int" | "uint" | "bool" => Ok(base.to_owned()),
            _ => Err(format!("KeyError: '{base}'")),
        }
    } else {
        let prefix = match base {
            "float" => "vec",
            "int" => "ivec",
            "uint" => "uvec",
            "bool" => "bvec",
            _ => return Err(format!("KeyError: '{base}'")),
        };
        Ok(format!("{prefix}{n}"))
    }
}

fn split_type_inner(t: &str) -> Result<(&'static str, i64), String> {
    let re = compiled_re!(r"^(float|half|int|uint|bool|short|ushort)([1-4]?)$")?;
    let Some(cap) = re.captures(t) else {
        return Err(unsupported(format!("type {t}")));
    };
    let raw = cap.get(1).map_or("", |m| m.as_str());
    let base = match raw {
        "half" | "float" => "float",
        "short" | "int" => "int",
        "ushort" | "uint" => "uint",
        "bool" => "bool",
        _ => return Err(unsupported(format!("type {t}"))),
    };
    let n = cap
        .get(2)
        .map_or("", |m| m.as_str())
        .parse::<i64>()
        .unwrap_or(1);
    Ok((base, n))
}

/// Port of `glsl_type` (`tools/shaders/gles3_rewrite.py:39`).
pub fn glsl_type(base: String, n: i64) -> Result<String, String> {
    glsl_type_str(&base, n)
}

/// Port of `split_type_glsl` (`tools/shaders/gles3_rewrite.py:43`).
pub fn split_type_glsl(t: String) -> Result<String, String> {
    let (base, n) = split_type_inner(&t)?;
    glsl_type_str(base, n)
}

/// Port of `strip_half_literals` (`tools/shaders/gles3_rewrite.py:48`).
pub fn strip_half_literals(s: String) -> Result<String, String> {
    if !s.contains('h') {
        return Ok(s);
    }
    let re = compiled_re!(r"\b(\d+(?:\.\d*)?|\.\d+)([eE][+-]?\d+)?h\b")?;
    Ok(re
        .replace_all(&s, |c: &regex::Captures<'_>| {
            let num = &c[1];
            let exp = c.get(2).map_or("", |m| m.as_str());
            if !num.contains('.') && exp.is_empty() {
                format!("{num}.0")
            } else {
                format!("{num}{exp}")
            }
        })
        .into_owned())
}

fn split_args_str(s: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut depth: i32 = 0;
    let mut cur = String::new();
    for ch in s.chars() {
        if matches!(ch, '(' | '[' | '<') {
            depth += 1;
        } else if matches!(ch, ')' | ']' | '>') {
            depth -= 1;
        }
        if ch == ',' && depth == 0 {
            out.push(cur.trim().to_owned());
            cur.clear();
        } else {
            cur.push(ch);
        }
    }
    if !cur.trim().is_empty() {
        out.push(cur.trim().to_owned());
    }
    out
}

fn unsupported(msg: impl std::fmt::Display) -> String {
    format!("gles3_rewrite.Unsupported: {msg}")
}

fn strip_parens_rewrite(
    text: &str,
    pat: &Regex,
    tex_kinds: &Value,
    mut f: impl FnMut(&regex::Captures<'_>, Vec<String>) -> Result<String, String>,
) -> Result<String, String> {
    let mut out = String::new();
    let mut pos = 0usize;
    let bytes = text.as_bytes();
    while let Some(caps) = pat.captures(&text[pos..]) {
        let full = caps
            .get(0)
            .ok_or_else(|| "Internal regex match missing".to_owned())?;
        let start = pos + full.start();
        let i = pos + full.end();
        let mut depth: i32 = 1;
        let mut j = i;
        while depth != 0 && j < bytes.len() {
            match bytes[j] {
                b'(' => depth += 1,
                b')' => depth -= 1,
                _ => {}
            }
            j += 1;
        }
        let args: Vec<String> = split_args_str(&text[i..j.saturating_sub(1)])
            .into_iter()
            .map(|a| rewrite_exprs(&a, tex_kinds))
            .collect::<Result<Vec<_>, _>>()?;
        out.push_str(&text[pos..start]);
        out.push_str(&f(&caps, args)?);
        pos = j;
    }
    out.push_str(&text[pos..]);
    Ok(out)
}

fn rewrite_tex_call(
    tex: &str,
    method: &str,
    args: &[String],
    tex_kinds: &Value,
) -> Result<String, String> {
    let re_extra = compiled_re!(r"(?s)^(level|bias|gradient2d|min_lod_clamp)\((.*)\)$")?;
    let kind_owned = tex_kind_lookup(tex_kinds, tex)?;
    let kind = kind_owned.as_str();
    let is_array = kind.ends_with("_array");
    let mut extra: HashMap<String, Vec<String>> = HashMap::new();
    let mut plain: Vec<String> = Vec::new();
    for a in args {
        if let Some(mm) = re_extra.captures(a) {
            extra.insert(mm[1].to_owned(), split_args_str(&mm[2]));
        } else {
            plain.push(a.clone());
        }
    }
    if method == "read" {
        if plain.is_empty() {
            return Err(unsupported(format!(
                "{tex}.read has no coordinate argument"
            )));
        }
        let coord = &plain[0];
        if is_array {
            let slc = &plain[1];
            let lod = plain.get(2).map_or("0", String::as_str);
            return Ok(format!(
                "texelFetch({tex}, ivec3(ivec2({coord}), int({slc})), int({lod}))"
            ));
        }
        let lod = plain.get(1).map_or("0", String::as_str);
        if kind == "texture3d" {
            return Ok(format!("texelFetch({tex}, ivec3({coord}), int({lod}))"));
        }
        return Ok(format!("texelFetch({tex}, ivec2({coord}), int({lod}))"));
    }
    if plain.len() < 2 {
        return Err(unsupported(format!(
            "{tex}.{method} has no sampler or coordinate argument"
        )));
    }
    let mut coord = plain[1].clone();
    let mut rest = &plain[2..];
    if is_array {
        if rest.is_empty() {
            return Err(unsupported(format!(
                "{tex}.{method} has no array slice argument"
            )));
        }
        coord = format!("vec3({coord}, float({}))", rest[0]);
        rest = &rest[1..];
    }
    if method == "sample_compare" {
        if rest.is_empty() {
            return Err(unsupported(format!(
                "{tex}.sample_compare has no reference argument"
            )));
        }
        let ref_v = &rest[0];
        let off = rest.get(1);
        let pcoord = if kind == "depth2d" {
            format!("vec3({coord}, {ref_v})")
        } else {
            format!("vec4({coord}, {ref_v})")
        };
        if let Some(off_s) = off
            && kind == "depth2d"
        {
            return Ok(format!("textureOffset({tex}, {pcoord}, ivec2({off_s}))"));
        }
        return Ok(format!("texture({tex}, {pcoord})"));
    }
    let off = rest.first();
    if let Some(off_s) = off
        && matches!(kind, "texture2d" | "texture2d_array" | "texture3d")
    {
        let ocast = if kind == "texture3d" {
            format!("ivec3({off_s})")
        } else {
            format!("ivec2({off_s})")
        };
        if let Some(lv) = extra.get("level") {
            return Ok(format!(
                "textureLodOffset({tex}, {coord}, {}, {ocast})",
                lv[0]
            ));
        }
        if let Some(gr) = extra.get("gradient2d") {
            return Ok(format!(
                "textureGradOffset({tex}, {coord}, {}, {}, {ocast})",
                gr[0], gr[1]
            ));
        }
        if let Some(bs) = extra.get("bias") {
            return Ok(format!("textureOffset({tex}, {coord}, {ocast}, {})", bs[0]));
        }
        return Ok(format!("textureOffset({tex}, {coord}, {ocast})"));
    }
    if let Some(lv) = extra.get("level") {
        return Ok(format!("textureLod({tex}, {coord}, {})", lv[0]));
    }
    if let Some(gr) = extra.get("gradient2d") {
        return Ok(format!("textureGrad({tex}, {coord}, {}, {})", gr[0], gr[1]));
    }
    if let Some(bs) = extra.get("bias") {
        return Ok(format!("texture({tex}, {coord}, {})", bs[0]));
    }
    Ok(format!("texture({tex}, {coord})"))
}

fn rewrite_exprs(text: &str, tex_kinds: &Value) -> Result<String, String> {
    let mut t = text.to_owned();
    if t.contains("select(") {
        let re_sel = compiled_re!(r"\bselect\(")?;
        t = strip_parens_rewrite(&t, re_sel, tex_kinds, |_m, a| {
            Ok(format!("_sel({}, {}, {})", a[0], a[1], a[2]))
        })?;
    }
    if t.contains("bitFieldExtractU(") {
        let re_bfe = compiled_re!(r"\bbitFieldExtractU\(")?;
        t = strip_parens_rewrite(&t, re_bfe, tex_kinds, |_m, a| {
            Ok(format!("_bfeU({}, {}, {})", a[0], a[1], a[2]))
        })?;
    }
    if t.contains(".sample") || t.contains(".read(") {
        let re_tex = compiled_re!(r"\b(\w+)\.(sample_compare|sample|read)\(")?;
        t = strip_parens_rewrite(&t, re_tex, tex_kinds, |m, a| {
            rewrite_tex_call(&m[1], &m[2], &a, tex_kinds)
        })?;
    }
    Ok(t)
}

fn tokenize_glsl_vec(text: &str) -> Result<Vec<String>, String> {
    let re = compiled_re!(
        r"(?s)(?:[\x1c-\x1f]|\s)+|[A-Za-z_][\p{L}\p{N}_]*|\d+(?:\.\d*)?(?:[eE][+-]?\d+)?[uUfF]?|\.\d+(?:[eE][+-]?\d+)?[uUfF]?|<<=|>>=|<=|>=|==|!=|&&|\|\||\+\+|--|\+=|-=|\*=|/=|%=|&=|\|=|\^=|<<|>>|."
    )?;
    Ok(re.find_iter(text).map(|m| m.as_str().to_owned()).collect())
}

/// Port of `tokenize_glsl` (`tools/shaders/gles3_rewrite.py:153`).
pub fn tokenize_glsl(text: String) -> Result<Vec<String>, String> {
    tokenize_glsl_vec(&text)
}

fn is_py_space(s: &str) -> bool {
    !s.is_empty()
        && s.chars()
            .all(|c| c.is_whitespace() || ('\x1c'..='\x1f').contains(&c))
}

fn is_stop_left(t: &str) -> bool {
    matches!(
        t,
        "(" | "["
            | "{"
            | ";"
            | ","
            | "?"
            | ":"
            | "="
            | "+="
            | "-="
            | "*="
            | "/="
            | "%="
            | "&="
            | "|="
            | "^="
            | "<<="
            | ">>="
            | "&&"
            | "||"
            | "&"
            | "^"
            | "|"
            | "return"
            | "case"
            | "else"
    )
}

fn is_stop_right(t: &str) -> bool {
    matches!(
        t,
        ")" | "]"
            | "}"
            | ";"
            | ","
            | "?"
            | ":"
            | "="
            | "+="
            | "-="
            | "*="
            | "/="
            | "%="
            | "&="
            | "|="
            | "^="
            | "<<="
            | ">>="
            | "&&"
            | "||"
            | "&"
            | "^"
            | "|"
            | "<"
            | "<="
            | ">"
            | ">="
            | "=="
            | "!="
    )
}

fn cmp_fn_name(op: &str) -> Option<&'static str> {
    match op {
        "<" => Some("_lt"),
        "<=" => Some("_le"),
        ">" => Some("_gt"),
        ">=" => Some("_ge"),
        "==" => Some("_eq"),
        "!=" => Some("_ne"),
        _ => None,
    }
}

fn rewrite_flat_cmp(tokens: Vec<String>, target_ops: &[&str]) -> Vec<String> {
    let mut out = tokens;
    let mut i = 0usize;
    while i < out.len() {
        let tok = out[i].as_str();
        if target_ops.contains(&tok)
            && let Some(cfn) = cmp_fn_name(tok)
        {
            let mut depth: i32 = 0;
            let mut l_isize: isize = i as isize - 1;
            while l_isize >= 0 {
                let t = out[l_isize as usize].as_str();
                if matches!(t, ")" | "]" | "}") {
                    depth += 1;
                } else if matches!(t, "(" | "[" | "{") {
                    if depth == 0 {
                        break;
                    }
                    depth -= 1;
                } else if depth == 0 && is_stop_left(t) {
                    break;
                }
                l_isize -= 1;
            }
            let mut l = (l_isize + 1) as usize;
            while l < i && is_py_space(&out[l]) {
                l += 1;
            }

            let mut depth_r: i32 = 0;
            let mut r = i + 1;
            while r < out.len() {
                let t = out[r].as_str();
                if matches!(t, "(" | "[" | "{") {
                    depth_r += 1;
                } else if matches!(t, ")" | "]" | "}") {
                    if depth_r == 0 {
                        break;
                    }
                    depth_r -= 1;
                } else if depth_r == 0 && is_stop_right(t) {
                    break;
                }
                r += 1;
            }
            let mut r_end = r as isize - 1;
            while r_end > i as isize && is_py_space(&out[r_end as usize]) {
                r_end -= 1;
            }
            let r_idx = (r_end + 1) as usize;
            let lhs = out[l..i].concat().trim().to_owned();
            let rhs = if i < r_idx {
                out[i + 1..r_idx].concat().trim().to_owned()
            } else {
                String::new()
            };
            if !lhs.is_empty() && !rhs.is_empty() {
                let call_tok = format!("{cfn}({lhs}, {rhs})");
                out.splice(l..r_idx, [call_tok]);
                i = l + 1;
                continue;
            }
        }
        i += 1;
    }
    out
}

fn process_cmp_group(toks: &[String]) -> Vec<String> {
    let mut res = Vec::new();
    let mut i = 0usize;
    while i < toks.len() {
        let t = toks[i].as_str();
        if t == "(" || t == "[" {
            let close_ch = if t == "(" { ")" } else { "]" };
            let mut depth = 1usize;
            let mut j = i + 1;
            while j < toks.len() && depth > 0 {
                if toks[j] == t {
                    depth += 1;
                } else if toks[j] == close_ch {
                    depth -= 1;
                }
                j += 1;
            }
            let end_inner = j.saturating_sub(1);
            let inner = process_cmp_group(&toks[i + 1..end_inner]);
            let tail = toks.get(end_inner).map_or(close_ch, String::as_str);
            res.push(format!("{t}{}{tail}", inner.concat()));
            i = j;
        } else {
            res.push(toks[i].clone());
            i += 1;
        }
    }
    let res = rewrite_flat_cmp(res, &["<", "<=", ">", ">="]);
    rewrite_flat_cmp(res, &["==", "!="])
}

/// Port of `rewrite_comparisons` (`tools/shaders/gles3_rewrite.py:229`).
pub fn rewrite_comparisons(text: String) -> Result<String, String> {
    let tokens = tokenize_glsl_vec(&text)?;
    Ok(process_cmp_group(&tokens).concat())
}

fn get_cb_regex(cb: &str) -> Result<Regex, String> {
    static CACHE: LazyLock<Mutex<HashMap<String, Result<Regex, String>>>> =
        LazyLock::new(|| Mutex::new(HashMap::new()));
    if let Ok(mut cache) = CACHE.lock() {
        if let Some(entry) = cache.get(cb) {
            return entry.clone();
        }
        let compiled = compile_cb_regex(cb);
        if cache.len() >= 256 {
            cache.clear();
        }
        cache.insert(cb.to_owned(), compiled.clone());
        return compiled;
    }
    compile_cb_regex(cb)
}

fn compile_cb_regex(cb: &str) -> Result<Regex, String> {
    let bytes = cb.as_bytes();
    let mut escaped = String::with_capacity(cb.len() + 4);
    let mut prev_quant = false;
    let mut i = 0usize;
    while i < bytes.len() {
        let b = bytes[i];
        if b == b'\\' && i + 1 < bytes.len() {
            escaped.push('\\');
            escaped.push(bytes[i + 1] as char);
            prev_quant = false;
            i += 2;
            continue;
        }
        if prev_quant && matches!(b, b'*' | b'+') {
            return Err("re.error: multiple repeat".to_owned());
        }
        prev_quant = matches!(b, b'*' | b'+');
        if b == b'{' {
            let is_quant = bytes.get(i + 1).is_some_and(|c| c.is_ascii_digit());
            if !is_quant {
                escaped.push_str(r"\{");
                i += 1;
                continue;
            }
        }
        let ch = cb[i..].chars().next().unwrap_or('\0');
        escaped.push(ch);
        i += ch.len_utf8();
    }
    Regex::new(&format!(r"\b{escaped}\.")).map_err(|e| format!("re.error: {e}"))
}

/// Port of `rewrite_body_to_glsl` (`tools/shaders/gles3_rewrite.py:260`).
pub fn rewrite_body_to_glsl(
    body: String,
    cb_names: Vec<String>,
    tex_kinds: Value,
    pack_fn: String,
) -> Result<String, String> {
    static RE_THREAD_ID: LazyLock<Result<FancyRegex, String>> = LazyLock::new(|| {
        FancyRegex::new(r"\bthread\s+(?=[A-Za-z_])").map_err(|e| format!("re.error: {e}"))
    });

    let mut b = body;
    if b.contains("thread") {
        let re_ptr = compiled_re!(r"\bthread\s+\w+\s*[*&]")?;
        if !re_ptr.is_match(&b) {
            let re_tid = RE_THREAD_ID.as_ref().map_err(Clone::clone)?;
            b = re_tid.replace_all(&b, "").into_owned();
        }
        let re_addr = compiled_re!(r"\b(thread|device|threadgroup)\b")?;
        if re_addr.is_match(&b) {
            return Err(unsupported("address space qualifier in body"));
        }
    } else if (b.contains("device") || b.contains("threadgroup"))
        && compiled_re!(r"\b(thread|device|threadgroup)\b")?.is_match(&b)
    {
        return Err(unsupported("address space qualifier in body"));
    }
    for cb in &cb_names {
        let re = get_cb_regex(cb)?;
        let plain_ident = cb.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_');
        if !plain_ident || b.contains(cb.as_str()) {
            b = re.replace_all(&b, "").into_owned();
        }
    }
    if b.contains("mtl_FragCoord") {
        b = b.replace("mtl_FragCoord", "gl_FragCoord");
    }
    if b.contains("discard_fragment()") {
        b = b.replace("discard_fragment()", "discard");
    }
    if b.contains("rsqrt(") {
        b = compiled_re!(r"\brsqrt\(")?
            .replace_all(&b, "_safe_rsqrt(")
            .into_owned();
    }
    if b.contains("sqrt(") {
        b = compiled_re!(r"\bsqrt\(")?
            .replace_all(&b, "_safe_sqrt(")
            .into_owned();
    }
    if b.contains("pow(") {
        b = compiled_re!(r"\bpow\(")?
            .replace_all(&b, "_safe_pow(")
            .into_owned();
    }
    if b.contains("dfdx(") {
        b = compiled_re!(r"\bdfdx\(")?
            .replace_all(&b, "dFdx(")
            .into_owned();
    }
    if b.contains("dfdy(") {
        b = compiled_re!(r"\bdfdy\(")?
            .replace_all(&b, "dFdy(")
            .into_owned();
    }
    if b.contains("rint(") {
        b = compiled_re!(r"\brint\(")?
            .replace_all(&b, "roundEven(")
            .into_owned();
    }

    if b.contains("vec<") {
        let mut vec_err: Option<String> = None;
        b = compiled_re!(r"\bvec<(\w+),\s*(\d)>")?
            .replace_all(&b, |c: &regex::Captures<'_>| {
                let joined = format!("{}{}", &c[1], &c[2]);
                match split_type_inner(&joined).and_then(|(base, n)| glsl_type_str(base, n)) {
                    Ok(r) => r,
                    Err(e) => {
                        vec_err = Some(e);
                        String::new()
                    }
                }
            })
            .into_owned();
        if let Some(e) = vec_err {
            return Err(e);
        }
    }
    b = strip_half_literals(b)?;
    if b.contains("as_type<") {
        b = compiled_re!(r"\bas_type<(float|half|uint|int|short|ushort)([234]?)>\(")?
            .replace_all(&b, |c: &regex::Captures<'_>| {
                let ty = match &c[1] {
                    "half" => "float",
                    "short" => "int",
                    "ushort" => "uint",
                    other => other,
                };
                format!("_as_{ty}{}(", &c[2])
            })
            .into_owned();
    }
    b = compiled_re!(r"\b(float|half|int|uint|bool|short|ushort)([234]?)\b")?
        .replace_all(&b, |c: &regex::Captures<'_>| {
            let base = match &c[1] {
                "half" => "float",
                "short" => "int",
                "ushort" => "uint",
                other => other,
            };
            let n = c[2].parse::<i64>().unwrap_or(1);
            glsl_type_str(base, n).unwrap_or_default()
        })
        .into_owned();
    if b.contains("constexpr") {
        b = compiled_re!(r"(?s)constexpr\s+sampler\s+\w+\s*\([^;]*\)\s*;\s*\n?")?
            .replace_all(&b, "")
            .into_owned();
    }
    b = rewrite_exprs(&b, &tex_kinds)?;
    if b.contains("input") {
        b = compiled_re!(r"\binput\b")?
            .replace_all(&b, "_mtl_in")
            .into_owned();
    }
    if b.contains("output") {
        b = compiled_re!(r"\boutput\b")?
            .replace_all(&b, "_mtl_out")
            .into_owned();
    }
    if b.contains("_mtl_out") {
        b = compiled_re!(r"\breturn\s+_mtl_out\s*;")?
            .replace_all(&b, format!("{pack_fn}(_mtl_out); return;"))
            .into_owned();
    }
    rewrite_comparisons(b)
}

const CORE_HELPER_DEFS: &str = "precision highp sampler2D;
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
#define saturate(x) clamp((x), 0.0, 1.0)";

const G_RSQRT: &str = "float _safe_rsqrt(float x) { return inversesqrt(max(x, 1e-12)); }
vec2 _safe_rsqrt(vec2 x) { return inversesqrt(max(x, vec2(1e-12))); }
vec3 _safe_rsqrt(vec3 x) { return inversesqrt(max(x, vec3(1e-12))); }
vec4 _safe_rsqrt(vec4 x) { return inversesqrt(max(x, vec4(1e-12))); }";

const G_SQRT: &str = "float _safe_sqrt(float x) { return sqrt(max(x, 0.0)); }
vec2 _safe_sqrt(vec2 x) { return sqrt(max(x, vec2(0.0))); }
vec3 _safe_sqrt(vec3 x) { return sqrt(max(x, vec3(0.0))); }
vec4 _safe_sqrt(vec4 x) { return sqrt(max(x, vec4(0.0))); }";

const G_POW: &str = "float _safe_pow(float x, float y) { return pow(max(x, 1e-6), y); }
vec2 _safe_pow(vec2 x, vec2 y) { return pow(max(x, vec2(1e-6)), y); }
vec3 _safe_pow(vec3 x, vec3 y) { return pow(max(x, vec3(1e-6)), y); }
vec4 _safe_pow(vec4 x, vec4 y) { return pow(max(x, vec4(1e-6)), y); }";

const G_SANITIZE: &str = "float _sanitize_out(float v) { return (isnan(v) || isinf(v)) ? 0.0 : clamp(v, -65504.0, 65504.0); }
vec2 _sanitize_out(vec2 v) { return vec2(_sanitize_out(v.x), _sanitize_out(v.y)); }
vec3 _sanitize_out(vec3 v) { return vec3(_sanitize_out(v.x), _sanitize_out(v.y), _sanitize_out(v.z)); }
vec4 _sanitize_out(vec4 v) { return vec4(_sanitize_out(v.x), _sanitize_out(v.y), _sanitize_out(v.z), _sanitize_out(v.w)); }";

const G_AS_FLOAT: &str = "float _as_float(int x) { return intBitsToFloat(x); }
float _as_float(uint x) { return uintBitsToFloat(x); }
float _as_float(float x) { return x; }
vec2 _as_float2(ivec2 x) { return intBitsToFloat(x); }
vec2 _as_float2(uvec2 x) { return uintBitsToFloat(x); }
vec3 _as_float3(ivec3 x) { return intBitsToFloat(x); }
vec3 _as_float3(uvec3 x) { return uintBitsToFloat(x); }
vec4 _as_float4(ivec4 x) { return intBitsToFloat(x); }
vec4 _as_float4(uvec4 x) { return uintBitsToFloat(x); }";

const G_AS_UINT: &str = "uint _as_uint(float x) { return floatBitsToUint(x); }
uint _as_uint(int x) { return uint(x); }
uint _as_uint(uint x) { return x; }
uvec2 _as_uint2(vec2 x) { return floatBitsToUint(x); }
uvec3 _as_uint3(vec3 x) { return floatBitsToUint(x); }
uvec4 _as_uint4(vec4 x) { return floatBitsToUint(x); }";

const G_AS_INT: &str = "int _as_int(float x) { return floatBitsToInt(x); }
int _as_int(uint x) { return int(x); }
int _as_int(int x) { return x; }
ivec2 _as_int2(vec2 x) { return floatBitsToInt(x); }
ivec3 _as_int3(vec3 x) { return floatBitsToInt(x); }
ivec4 _as_int4(vec4 x) { return floatBitsToInt(x); }";

const G_SEL: &str = "bool _sel(bool a, bool b, bool c) { return c ? b : a; }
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
uvec4 _sel(uvec4 a, uvec4 b, bvec4 c) { return uvec4(c.x ? b.x : a.x, c.y ? b.y : a.y, c.z ? b.z : a.z, c.w ? b.w : a.w); }";

const G_BFE: &str = "uint _bfeU(uint v, int o, int n) { return bitfieldExtract(v, o, n); }
uvec2 _bfeU(uvec2 v, int o, int n) { return bitfieldExtract(v, o, n); }
uvec3 _bfeU(uvec3 v, int o, int n) { return bitfieldExtract(v, o, n); }
uvec4 _bfeU(uvec4 v, int o, int n) { return bitfieldExtract(v, o, n); }
uint _bfeU(uint v, uint o, uint n) { return bitfieldExtract(v, int(o), int(n)); }";

fn cmp_helper_block(fn_name: &str, op: &str, vec_fn: &str, with_bool_mix: bool) -> String {
    let mut lines = vec![
        format!("bool {fn_name}(float a, float b) {{ return a {op} b; }}"),
        format!("bool {fn_name}(int a, int b) {{ return a {op} b; }}"),
        format!("bool {fn_name}(uint a, uint b) {{ return a {op} b; }}"),
    ];
    if with_bool_mix {
        lines.push(format!(
            "bool {fn_name}(int a, uint b) {{ return uint(a) {op} b; }}"
        ));
        lines.push(format!(
            "bool {fn_name}(uint a, int b) {{ return a {op} uint(b); }}"
        ));
        lines.push(format!(
            "bool {fn_name}(bool a, bool b) {{ return a {op} b; }}"
        ));
    }
    for prefix in ["vec", "ivec", "uvec"] {
        for n in 2..=4 {
            lines.push(format!(
                "bvec{n} {fn_name}({prefix}{n} a, {prefix}{n} b) {{ return {vec_fn}(a, b); }}"
            ));
        }
    }
    if with_bool_mix {
        for n in 2..=4 {
            lines.push(format!(
                "bvec{n} {fn_name}(bvec{n} a, bvec{n} b) {{ return {vec_fn}(a, b); }}"
            ));
        }
    }
    for n in 2..=4 {
        lines.push(format!(
            "bvec{n} {fn_name}(vec{n} a, float b) {{ return {vec_fn}(a, vec{n}(b)); }}"
        ));
    }
    for n in 2..=4 {
        lines.push(format!(
            "bvec{n} {fn_name}(float a, vec{n} b) {{ return {vec_fn}(vec{n}(a), b); }}"
        ));
    }
    lines.join("\n")
}

static HELPER_BLOCKS: LazyLock<[(&'static str, String); 15]> = LazyLock::new(|| {
    [
        ("_safe_rsqrt", G_RSQRT.to_owned()),
        ("_safe_sqrt", G_SQRT.to_owned()),
        ("_safe_pow", G_POW.to_owned()),
        ("_sanitize_out", G_SANITIZE.to_owned()),
        ("_as_float", G_AS_FLOAT.to_owned()),
        ("_as_uint", G_AS_UINT.to_owned()),
        ("_as_int", G_AS_INT.to_owned()),
        ("_sel", G_SEL.to_owned()),
        ("_bfeU", G_BFE.to_owned()),
        ("_lt", cmp_helper_block("_lt", "<", "lessThan", false)),
        ("_le", cmp_helper_block("_le", "<=", "lessThanEqual", false)),
        ("_gt", cmp_helper_block("_gt", ">", "greaterThan", false)),
        (
            "_ge",
            cmp_helper_block("_ge", ">=", "greaterThanEqual", false),
        ),
        ("_eq", cmp_helper_block("_eq", "==", "equal", true)),
        ("_ne", cmp_helper_block("_ne", "!=", "notEqual", true)),
    ]
});

/// Port of `select_helpers` (`tools/shaders/gles3_rewrite.py:546`).
pub fn select_helpers(code: String) -> Result<String, String> {
    if !code.contains('_') {
        return Ok(format!("{CORE_HELPER_DEFS}\n"));
    }
    let re_helper = compiled_re!(
        r"\b(_safe_rsqrt|_safe_sqrt|_safe_pow|_sanitize_out|_as_float|_as_uint|_as_int|_sel|_bfeU|_lt|_le|_gt|_ge|_eq|_ne)[234]?\("
    )?;
    let used: HashSet<&str> = re_helper
        .captures_iter(&code)
        .filter_map(|c| c.get(1).map(|m| m.as_str()))
        .collect();
    if used.is_empty() {
        return Ok(format!("{CORE_HELPER_DEFS}\n"));
    }
    let mut parts: Vec<&str> = vec![CORE_HELPER_DEFS];
    for (prefix, block) in HELPER_BLOCKS.iter() {
        if used.contains(prefix) {
            parts.push(block.as_str());
        }
    }
    Ok(parts.join("\n") + "\n")
}

/// Port of `unflip_metal_y_in_vertex` (`tools/shaders/gles3_rewrite.py:554`).
pub fn unflip_metal_y_in_vertex(body: String, shader_name: String) -> Result<String, String> {
    let mut b = body;
    if shader_name.starts_with("Hidden/PostProcessing/") {
        b = compiled_re!(r"fma\(([^,\n]+),\s*vec2\(0\.5,\s*-0\.5\),\s*vec2\(0\.5,\s*0\.5\)\)")?
            .replace_all(&b, "fma($1, vec2(0.5, 0.5), vec2(0.5, 0.5))")
            .into_owned();
        b = compiled_re!(r"fma\(([^,\n]+),\s*vec2\(0\.5,\s*-0\.5\),\s*vec2\(0\.0,\s*1\.0\)\)")?
            .replace_all(&b, "(($1) * vec2(0.5, 0.5))")
            .into_owned();
        b = compiled_re!(r"fma\(([^,\n]+),\s*vec4\(0\.5,\s*-0\.5,\s*0\.5,\s*-0\.5\),\s*vec4\(0\.0,\s*1\.0,\s*0\.0,\s*1\.0\)\)")?
            .replace_all(&b, "(($1) * vec4(0.5, 0.5, 0.5, 0.5))")
            .into_owned();
        if shader_name.starts_with("Hidden/PostProcessing/CopyStd")
            || shader_name.starts_with("Hidden/PostProcessing/SubpixelMorphologicalAntialiasing")
            || shader_name.starts_with("Hidden/PostProcessing/Debug/")
        {
            b = compiled_re!(r"fma\(([^,\n]+),\s*vec2\(1\.0,\s*-1\.0\),\s*vec2\(0\.0,\s*1\.0\)\)")?
                .replace_all(&b, "($1)")
                .into_owned();
            b = b.replace("vec2(0.5, -0.5)", "vec2(0.5, 0.5)");
        }
    } else if shader_name == "Particles/Standard Unlit" {
        b = compiled_re!(r"\*\s*vec3\(0\.5,\s*0\.5,\s*-0\.5\)")?
            .replace_all(&b, "* vec3(0.5, 0.5, 0.5)")
            .into_owned();
        b = compiled_re!(r"fma\(([^,\n]+),\s*vec2\(0\.5,\s*-0\.5\),\s*([^)\n]+)\)")?
            .replace_all(&b, "fma($1, vec2(0.5, 0.5), $2)")
            .into_owned();
    }
    Ok(b)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rewrites_comparisons_and_selects_helpers() {
        let out = rewrite_comparisons("if (a < b && c == d) return x >= y;".to_owned()).unwrap();
        assert_eq!(out, "if (_lt(a, b) && _eq(c, d)) return _ge(x, y);");
        let helpers = select_helpers(out).unwrap();
        assert!(helpers.contains("bool _lt(") && helpers.contains("bool _ge("));
        assert!(!helpers.contains("_safe_rsqrt("));
    }

    #[test]
    fn rewrites_body_to_gles3_shader() {
        let out = rewrite_body_to_glsl(
            "half4 c = _Tex.sample(s, input.uv);\noutput.col = select(c, 0h, cb.f < 1h);\nreturn output;".to_owned(),
            vec!["cb".to_owned()],
            json!({"_Tex": "texture2d"}),
            "_pack_fs".to_owned(),
        )
        .unwrap();
        assert!(out.contains("texture(_Tex, _mtl_in.uv)"));
        assert!(out.contains("_sel(c, 0.0, _lt(f, 1.0))"));
        assert!(out.contains("_pack_fs(_mtl_out); return;"));
    }
}

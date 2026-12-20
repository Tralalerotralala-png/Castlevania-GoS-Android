//! The Rust port of `tools/shaders/shader_blob.py`.

#![forbid(unsafe_code)]

use serde_json::{Map, Value, json};

const METAL_HEADER: usize = 56;

fn py_type_name(v: &Value) -> &'static str {
    match v {
        Value::Null => "NoneType",
        Value::Bool(_) => "bool",
        Value::Number(n) => {
            if (n.is_i64() || n.is_u64()) && !n.is_f64() {
                "int"
            } else {
                "float"
            }
        }
        Value::String(_) => "str",
        Value::Array(_) => "list",
        Value::Object(o) if o.len() == 1 => {
            if o.contains_key("$tuple") {
                "tuple"
            } else if o.contains_key("$set") {
                "set"
            } else if o.contains_key("$bytes") {
                "bytes"
            } else {
                "dict"
            }
        }
        Value::Object(_) => "dict",
    }
}

fn unpack_i32(buf: &[u8], offset: usize) -> Result<i32, String> {
    let end = offset
        .checked_add(4)
        .ok_or_else(|| "OverflowError: offset overflow".to_owned())?;
    let Some(slice) = buf.get(offset..end) else {
        return Err(format!(
            "shader_blob._StructError: unpack_from requires a buffer of at least {end} bytes for unpacking 4 bytes at offset {offset} (actual buffer size is {})",
            buf.len()
        ));
    };
    Ok(i32::from_le_bytes([slice[0], slice[1], slice[2], slice[3]]))
}

fn py_slice(buf: &[u8], start: isize, stop: isize) -> &[u8] {
    let len = buf.len() as isize;
    let clamp = |idx: isize| -> usize {
        let resolved = if idx < 0 { len + idx } else { idx };
        resolved.clamp(0, len) as usize
    };
    let s = clamp(start);
    let e = clamp(stop);
    if e <= s { &[] } else { &buf[s..e] }
}

struct Reader<'a> {
    b: &'a [u8],
    p: isize,
}

impl<'a> Reader<'a> {
    fn new(b: &'a [u8]) -> Self {
        Self { b, p: 0 }
    }

    fn i32(&mut self) -> Result<i32, String> {
        if self.p < 0 {
            return Err(format!(
                "shader_blob._StructError: offset {} out of range",
                self.p
            ));
        }
        let v = unpack_i32(self.b, self.p as usize)?;
        self.p += 4;
        Ok(v)
    }

    fn align(&mut self) {
        self.p = (self.p + 3) & !3;
    }

    fn raw_chunk(&mut self) -> Result<&'a [u8], String> {
        let n = self.i32()? as isize;
        let start = self.p;
        let end = start + n;
        let slice = py_slice(self.b, start, end);
        self.p = end;
        self.align();
        Ok(slice)
    }

    fn string(&mut self) -> Result<String, String> {
        let bytes = self.raw_chunk()?;
        Ok(String::from_utf8_lossy(bytes).into_owned())
    }

    fn blob(&mut self) -> Result<Vec<u8>, String> {
        Ok(self.raw_chunk()?.to_vec())
    }
}

struct Writer {
    buf: Vec<u8>,
}

impl Writer {
    fn new() -> Self {
        Self {
            buf: Vec::with_capacity(256),
        }
    }

    fn raw(&mut self, b: &[u8]) {
        self.buf.extend_from_slice(b);
    }

    fn i32(&mut self, v: i32) {
        self.buf.extend_from_slice(&v.to_le_bytes());
    }

    fn align(&mut self) {
        let pad = (4 - (self.buf.len() & 3)) & 3;
        if pad != 0 {
            self.buf.resize(self.buf.len() + pad, 0);
        }
    }

    fn string(&mut self, s: &str) -> Result<(), String> {
        let bytes = s.as_bytes();
        let len = i32::try_from(bytes.len()).map_err(
            |_| "shader_blob._StructError: 'i' format requires -2147483648 <= number <= 2147483647",
        )?;
        self.i32(len);
        self.raw(bytes);
        self.align();
        Ok(())
    }

    fn blob(&mut self, b: &[u8]) -> Result<(), String> {
        let len = i32::try_from(b.len()).map_err(
            |_| "shader_blob._StructError: 'i' format requires -2147483648 <= number <= 2147483647",
        )?;
        self.i32(len);
        self.raw(b);
        self.align();
        Ok(())
    }
}

fn dict_get<'a>(v: &'a Value, key: &str) -> Result<&'a Value, String> {
    let Some(map) = v.as_object() else {
        return Err(subscript_err(v));
    };
    if map.len() == 1
        && (map.contains_key("$tuple")
            || map.contains_key("$set")
            || map.contains_key("$bytes")
            || map.contains_key("$dict"))
    {
        return Err(subscript_err(v));
    }
    map.get(key).ok_or_else(|| format!("KeyError: '{key}'"))
}

fn subscript_err(v: &Value) -> String {
    match v {
        Value::Array(_) => "TypeError: list indices must be integers or slices, not str".to_owned(),
        Value::Object(o) if o.contains_key("$tuple") => {
            "TypeError: tuple indices must be integers or slices, not str".to_owned()
        }
        Value::String(_) => "TypeError: string indices must be integers, not 'str'".to_owned(),
        Value::Object(o) if o.contains_key("$bytes") => {
            "TypeError: byte indices must be integers or slices, not str".to_owned()
        }
        _ => format!(
            "TypeError: '{}' object is not subscriptable",
            py_type_name(v)
        ),
    }
}

fn val_i32(v: &Value) -> Result<i32, String> {
    let raw = match v {
        Value::Bool(b) => i64::from(*b),
        Value::Number(n) if !n.is_f64() => n
            .as_i64()
            .ok_or_else(|| "shader_blob._StructError: argument out of range".to_owned())?,
        _ => {
            return Err("shader_blob._StructError: required argument is not an integer".to_owned());
        }
    };
    i32::try_from(raw).map_err(|_| {
        "shader_blob._StructError: 'i' format requires -2147483648 <= number <= 2147483647"
            .to_owned()
    })
}

fn val_bytes(v: &Value) -> Result<Vec<u8>, String> {
    let Some(arr) = v
        .as_object()
        .and_then(|o| o.get("$bytes"))
        .and_then(Value::as_array)
    else {
        return Err(format!(
            "TypeError: a bytes-like object is required, not '{}'",
            py_type_name(v)
        ));
    };
    Ok(arr
        .iter()
        .filter_map(Value::as_u64)
        .map(|b| b as u8)
        .collect())
}

fn val_slice(v: &Value) -> Result<&[Value], String> {
    v.as_array()
        .map(Vec::as_slice)
        .or_else(|| {
            v.as_object()
                .and_then(|o| o.get("$tuple"))
                .and_then(Value::as_array)
                .map(Vec::as_slice)
        })
        .ok_or_else(|| format!("TypeError: '{}' object is not iterable", py_type_name(v)))
}

fn tuple_val(items: Vec<Value>) -> Value {
    json!({"$tuple": items})
}

/// Port of `read_entries` (`tools/shaders/shader_blob.py:68`).
pub fn read_entries(raw: Vec<u8>) -> Result<Vec<Value>, String> {
    let n = unpack_i32(&raw, 0)?;
    if n <= 0 {
        return Ok(Vec::new());
    }
    let count = n as usize;
    let mut out = Vec::with_capacity(count.min(4096));
    for i in 0..count {
        let base = 4 + 12 * i;
        let a = unpack_i32(&raw, base)?;
        let b = unpack_i32(&raw, base + 4)?;
        let c = unpack_i32(&raw, base + 8)?;
        out.push(tuple_val(vec![json!(a), json!(b), json!(c)]));
    }
    Ok(out)
}

/// Port of `read_subprogram` (`tools/shaders/shader_blob.py:73`).
pub fn read_subprogram(sub: Vec<u8>) -> Result<Value, String> {
    let mut r = Reader::new(&sub);
    let mut o = Map::new();
    o.insert("version".to_owned(), json!(r.i32()?));
    o.insert("type".to_owned(), json!(r.i32()?));
    let mut stats = Vec::with_capacity(4);
    for _ in 0..4 {
        stats.push(json!(r.i32()?));
    }
    o.insert("stats".to_owned(), Value::Array(stats));

    let nk = r.i32()?;
    let mut kws = Vec::with_capacity((nk.max(0) as usize).min(4096));
    for _ in 0..nk {
        kws.push(Value::String(r.string()?));
    }
    o.insert("keywords".to_owned(), Value::Array(kws));

    let nlk = r.i32()?;
    let mut lkws = Vec::with_capacity((nlk.max(0) as usize).min(4096));
    for _ in 0..nlk {
        lkws.push(Value::String(r.string()?));
    }
    o.insert("local_keywords".to_owned(), Value::Array(lkws));

    let code = r.blob()?;
    o.insert("code".to_owned(), json!({"$bytes": code}));
    o.insert("source_map".to_owned(), json!(r.i32()?));

    let nch = r.i32()?;
    let mut channels = Vec::with_capacity((nch.max(0) as usize).min(4096));
    for _ in 0..nch {
        channels.push(tuple_val(vec![json!(r.i32()?), json!(r.i32()?)]));
    }
    o.insert("channels".to_owned(), Value::Array(channels));

    let ncb = r.i32()?;
    let mut cbs = Vec::with_capacity((ncb.max(0) as usize).min(4096));
    for _ in 0..ncb {
        let mut cb = Map::new();
        cb.insert("name".to_owned(), Value::String(r.string()?));
        cb.insert("size".to_owned(), json!(r.i32()?));
        let nprm = r.i32()?;
        let mut params = Vec::with_capacity((nprm.max(0) as usize).min(4096));
        for _ in 0..nprm {
            let mut p = Map::new();
            p.insert("name".to_owned(), Value::String(r.string()?));
            p.insert("type".to_owned(), json!(r.i32()?));
            p.insert("rows".to_owned(), json!(r.i32()?));
            p.insert("cols".to_owned(), json!(r.i32()?));
            p.insert("matrix".to_owned(), json!(r.i32()?));
            p.insert("array".to_owned(), json!(r.i32()?));
            p.insert("offset".to_owned(), json!(r.i32()?));
            params.push(Value::Object(p));
        }
        cb.insert("params".to_owned(), Value::Array(params));
        cb.insert("struct_params".to_owned(), json!(r.i32()?));
        cbs.push(Value::Object(cb));
    }
    o.insert("cbuffers".to_owned(), Value::Array(cbs));

    let nb = r.i32()?;
    let mut binds = Vec::with_capacity((nb.max(0) as usize).min(4096));
    for _ in 0..nb {
        let mut b = Map::new();
        b.insert("name".to_owned(), Value::String(r.string()?));
        let kind = r.i32()?;
        b.insert("kind".to_owned(), json!(kind));
        b.insert("index".to_owned(), json!(r.i32()?));
        b.insert("extra".to_owned(), json!(r.i32()?));
        if kind == 0 {
            b.insert("dim".to_owned(), json!(r.i32()?));
        }
        binds.push(Value::Object(b));
    }
    o.insert("bindings".to_owned(), Value::Array(binds));

    if r.p != sub.len() as isize {
        return Err("ValueError: unparsed subprogram tail".to_owned());
    }
    Ok(Value::Object(o))
}

/// Port of `write_subprogram` (`tools/shaders/shader_blob.py:111`).
pub fn write_subprogram(o: Value) -> Result<Vec<u8>, String> {
    let mut w = Writer::new();
    w.i32(val_i32(dict_get(&o, "version")?)?);
    w.i32(val_i32(dict_get(&o, "type")?)?);
    for s in val_slice(dict_get(&o, "stats")?)? {
        w.i32(val_i32(s)?);
    }

    let kws = val_slice(dict_get(&o, "keywords")?)?;
    w.i32(i32::try_from(kws.len()).unwrap_or(i32::MAX));
    for k in kws {
        let ks = k.as_str().ok_or_else(|| {
            format!(
                "AttributeError: '{}' object has no attribute 'encode'",
                py_type_name(k)
            )
        })?;
        w.string(ks)?;
    }

    let lkws = val_slice(dict_get(&o, "local_keywords")?)?;
    w.i32(i32::try_from(lkws.len()).unwrap_or(i32::MAX));
    for k in lkws {
        let ks = k.as_str().ok_or_else(|| {
            format!(
                "AttributeError: '{}' object has no attribute 'encode'",
                py_type_name(k)
            )
        })?;
        w.string(ks)?;
    }

    w.blob(&val_bytes(dict_get(&o, "code")?)?)?;
    w.i32(val_i32(dict_get(&o, "source_map")?)?);

    let chans = val_slice(dict_get(&o, "channels")?)?;
    w.i32(i32::try_from(chans.len()).unwrap_or(i32::MAX));
    for pair in chans {
        let items = val_slice(pair)?;
        if items.len() != 2 {
            return Err("ValueError: channel must be 2-tuple".to_owned());
        }
        w.i32(val_i32(&items[0])?);
        w.i32(val_i32(&items[1])?);
    }

    let cbs = val_slice(dict_get(&o, "cbuffers")?)?;
    w.i32(i32::try_from(cbs.len()).unwrap_or(i32::MAX));
    for cb in cbs {
        let cb_name = dict_get(cb, "name")?
            .as_str()
            .ok_or_else(|| "AttributeError: cbuffer name must be str".to_owned())?;
        w.string(cb_name)?;
        w.i32(val_i32(dict_get(cb, "size")?)?);
        let params = val_slice(dict_get(cb, "params")?)?;
        w.i32(i32::try_from(params.len()).unwrap_or(i32::MAX));
        for p in params {
            let pname = dict_get(p, "name")?
                .as_str()
                .ok_or_else(|| "AttributeError: param name must be str".to_owned())?;
            w.string(pname)?;
            for k in ["type", "rows", "cols", "matrix", "array", "offset"] {
                w.i32(val_i32(dict_get(p, k)?)?);
            }
        }
        w.i32(val_i32(dict_get(cb, "struct_params")?)?);
    }

    let binds = val_slice(dict_get(&o, "bindings")?)?;
    w.i32(i32::try_from(binds.len()).unwrap_or(i32::MAX));
    for b in binds {
        let bname = dict_get(b, "name")?
            .as_str()
            .ok_or_else(|| "AttributeError: binding name must be str".to_owned())?;
        w.string(bname)?;
        let kind = val_i32(dict_get(b, "kind")?)?;
        w.i32(kind);
        w.i32(val_i32(dict_get(b, "index")?)?);
        w.i32(val_i32(dict_get(b, "extra")?)?);
        if kind == 0 {
            w.i32(val_i32(dict_get(b, "dim")?)?);
        }
    }
    Ok(w.buf)
}

/// Port of `write_entries` (`tools/shaders/shader_blob.py:150`).
pub fn write_entries(subs: Vec<Vec<u8>>) -> Result<Vec<u8>, String> {
    let total_payload: usize = subs.iter().map(Vec::len).sum();
    let head = 4 + 12 * subs.len();
    let mut buf = Vec::with_capacity(head + total_payload);
    let count = i32::try_from(subs.len()).map_err(
        |_| "shader_blob._StructError: 'i' format requires -2147483648 <= number <= 2147483647",
    )?;
    buf.extend_from_slice(&count.to_le_bytes());
    let mut off = head;
    for s in &subs {
        let off_i32 = i32::try_from(off).map_err(
            |_| "shader_blob._StructError: 'i' format requires -2147483648 <= number <= 2147483647",
        )?;
        let len_i32 = i32::try_from(s.len()).map_err(
            |_| "shader_blob._StructError: 'i' format requires -2147483648 <= number <= 2147483647",
        )?;
        buf.extend_from_slice(&off_i32.to_le_bytes());
        buf.extend_from_slice(&len_i32.to_le_bytes());
        buf.extend_from_slice(&0_i32.to_le_bytes());
        off += s.len();
    }
    for s in &subs {
        buf.extend_from_slice(s);
    }
    Ok(buf)
}

/// Port of `msl_of` (`tools/shaders/shader_blob.py:165`).
pub fn msl_of(sub: Value) -> Result<String, String> {
    let code_val = dict_get(&sub, "code")?;
    let bytes = val_bytes(code_val)?;
    if bytes.len() <= METAL_HEADER {
        return Ok(String::new());
    }
    Ok(String::from_utf8_lossy(&bytes[METAL_HEADER..])
        .trim_end_matches('\0')
        .to_owned())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn entries_and_subprogram_round_trip() {
        let sub = json!({
            "version": 20200301,
            "type": 23,
            "stats": [1, 2, 3, 4],
            "keywords": ["DIR"],
            "local_keywords": [],
            "code": {"$bytes": vec![0u8; 60]},
            "source_map": 1,
            "channels": [{"$tuple": [0, 0]}],
            "cbuffers": [{"name": "$Globals", "size": 16, "params": [], "struct_params": 0}],
            "bindings": [{"name": "_Tex", "kind": 0, "index": 0, "extra": 0, "dim": 4}]
        });
        let raw = write_subprogram(sub).unwrap();
        let parsed = read_subprogram(raw.clone()).unwrap();
        assert_eq!(parsed["version"], json!(20200301));
        assert_eq!(parsed["bindings"][0]["dim"], json!(4));
        let packed = write_entries(vec![raw.clone()]).unwrap();
        let entries = read_entries(packed).unwrap();
        assert_eq!(entries.len(), 1);
    }
}

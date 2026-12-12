"""Instrument GLES calls in the private diagnostic build, including inline helpers."""
from pathlib import Path
import re


def bind_gl_trace(source):
    include = "#include <GLES3/gl3.h>"
    entry = "        if (!g_guestRenderEvent) return;"
    if source.count(include) != 1 or source.count(entry) != 1:
        raise ValueError("Recheck the iOS 1.4.2 GLES callback")
    inputs = [source]
    for header in ("spfx_stencil_scope.h", "spfx_color_source.h", "spfx_parameter_pair.h", "spfx_mipmap_guard.h"):
        inputs.append(Path(__file__).with_name(header).read_text())
    names = sorted(set(re.findall(r"\b(gl[A-Z]\w*)\s*\(", "\n".join(inputs))) - {"glGetError"})
    macros = [f"#define {name}(...) GOS_TRACE_GL({name}, __VA_ARGS__)" for name in names]
    return source.replace(include, "\n".join([include, '#include "spfx_gl_trace.h"', *macros])).replace(
        entry, entry + '\n        gos_trace::Callback trace(eventId);')

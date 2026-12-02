"""Bind stencil preservation to the iOS 1.4.2 guest render callback and imports."""


def bind_stencil(source):
    include = "#include <GLES3/gl3.h>"
    call = "        CallGuestHostAddr(g_guestRenderEvent, static_cast<uint64_t>(int64_t(eventId)));"
    hooks = {
        include: include + '\n#include "spfx_stencil_scope.h"',
        call: "        {\n            gos_spfx::StencilScope stencil;\n    " + call + "\n        }",
    }
    for kind in ("Func", "Mask", "Op"):
        fn = f"glStencil{kind}Separate(static_cast<GLenum>(c.x[0])"
        hooks[fn] = "gos_spfx::StencilScope::beforeChange(); " + fn
    if "spfx_stencil_scope.h" in source or any(source.count(anchor) != 1 for anchor in hooks):
        raise ValueError("Recheck iOS 1.4.2 stencil imports and render callback")
    for anchor, replacement in hooks.items():
        source = source.replace(anchor, replacement)
    return source

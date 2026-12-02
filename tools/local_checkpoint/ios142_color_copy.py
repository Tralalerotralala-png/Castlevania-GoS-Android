"""Adapt the proven GLES color source to reviewed iOS 1.4.2 wrapper shapes."""
import re


def bind_color_copy(source: str) -> str:
    """Reject changed/ambiguous hosts; never transplant donor addresses."""
    include = '#include <GLES3/gl3.h>'
    if source.count(include) != 1 or 'gos_spfx::UnityColorSource' in source or 'spfx_color_source.h' in source:
        raise ValueError('Recheck iOS 1.4.2 GLES3 include or existing color-copy adaptation')
    wrappers = (
        ('GlCopyTexImage2DFn', 'glCopyTexImage2D',
         ('GLenum', 'GLint', 'GLenum', 'GLint', 'GLint', 'GLsizei', 'GLsizei', 'GLint'), (3, 4, 5, 6)),
        ('GlCopyTexSubImage2DFn', 'glCopyTexSubImage2D',
         ('GLenum', 'GLint', 'GLint', 'GLint', 'GLint', 'GLint', 'GLsizei', 'GLsizei'), (4, 5, 6, 7)),
    )
    for name, function, types, coords in wrappers:
        pattern = rf'(?m)^    void {name}\(Ctx& c\)\s*\{{(?P<body>.*?)^    \}}'
        matches = list(re.finditer(pattern, source, re.S))
        if len(matches) != 1 or source.count(f'void {name}(') != 1:
            raise ValueError(f'Recheck iOS 1.4.2 {name} signature')
        match = matches[0]
        body = re.sub(r'//[^\n]*', '', match.group('body'))
        actual = re.sub(r'\s+', '', body)
        args = [f'static_cast<{t}>(c.x[{i}])' for i, t in enumerate(types)]
        allowed = {f'{function}({",".join(args)});'}
        if function == 'glCopyTexImage2D':
            # GLES requires a zero border; both known argument forms are safe.
            allowed.add(f'{function}({",".join(args[:-1] + ["0"])});')
        if actual not in allowed:
            raise ValueError(f'Recheck iOS 1.4.2 {name} argument mapping/body')
        arguments = ', '.join(f'static_cast<GLint>(c.x[{i}])' for i in coords)
        insertion = f'\n        gos_spfx::UnityColorSource source({arguments});\n        if (!source) return;'
        if function == 'glCopyTexImage2D':
            if actual.endswith(',0);'):
                args[-1] = '0'
            insertion += f'\n        if (gos_spfx::copyMutableColor({", ".join(args)})) return;'
        at = match.start('body')
        source = source[:at] + insertion + source[at:]
    return source.replace(include, include + '\n#include "spfx_color_source.h"', 1)

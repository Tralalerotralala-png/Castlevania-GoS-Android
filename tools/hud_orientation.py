#!/usr/bin/env python3
"""Reference calculations for a targeted GLES HUD pass. No game files, no images.

This module does not assume that Metal -> GLES implies a Y flip. It distinguishes
UV addressing, clip-coordinate correction and depth-range conversion; choose
only after inspecting actual producer/consumer transforms on the owner PC.
"""
from dataclasses import dataclass
from math import isfinite

@dataclass(frozen=True)
class AffineY:
    scale: float = 1.0
    bias: float = 0.0

    def __call__(self, y):
        return self.scale * y + self.bias

    def then(self, next_transform):
        return AffineY(next_transform.scale * self.scale,
                       next_transform.scale * self.bias + next_transform.bias)

    def inverse(self):
        if not isfinite(self.scale) or not isfinite(self.bias) or self.scale == 0:
            raise ValueError('non-invertible or nonfinite transform')
        return AffineY(1 / self.scale, -self.bias / self.scale)


def texture_y(y, flip=False):
    """Normalized UV correction at one identified texture sample boundary."""
    return 1.0 - y if flip else y


def clip_position(x, y, z, w, *, flip_y=False, zero_to_one_depth=False):
    """Optional homogeneous correction; depth conversion only for 0..w input.
    Never apply depth conversion if the Unity projection already emits GLES Z.
    """
    if not all(isfinite(v) for v in (x, y, z, w)):
        raise ValueError('nonfinite clip position')
    return x, -y if flip_y else y, 2*z-w if zero_to_one_depth else z, w


def infer_affine(source0, source1, observed0, observed1):
    """Fit two distinct numeric coordinate probes, never image content."""
    if not all(isfinite(v) for v in (source0, source1, observed0, observed1)) or source0 == source1:
        raise ValueError('need finite, distinct source probes')
    scale = (observed1-observed0)/(source1-source0)
    return AffineY(scale, observed0-scale*source0)


def correction(observed, expected):
    """Correction AFTER observed transform. A third probe must validate fit."""
    return observed.inverse().then(expected)

if __name__ == '__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',nargs=3,type=float,required=True)
    p.add_argument('--observed',nargs=3,type=float,required=True)
    p.add_argument('--expected',nargs=3,type=float,required=True)
    p.add_argument('--tolerance',type=float,default=1e-5)
    a=p.parse_args()
    if not isfinite(a.tolerance) or a.tolerance < 0:
        p.error('tolerance must be finite and nonnegative')
    if len(set(a.source))!=3 or not all(isfinite(v) for v in a.source+a.observed+a.expected):
        p.error('three finite and distinct source coordinates required')
    o=infer_affine(*a.source[:2],*a.observed[:2]); e=infer_affine(*a.source[:2],*a.expected[:2])
    if abs(o(a.source[2])-a.observed[2])>a.tolerance or abs(e(a.source[2])-a.expected[2])>a.tolerance:
        p.error('third probe contradicts affine assumption; investigate projection/layout')
    try: c=correction(o,e)
    except ValueError as exc: p.error(str(exc))
    import json
    print(json.dumps({'classification':'numeric reference only, not game or device proof','observed':o.__dict__,'expected':e.__dict__,'correction_after_observed':c.__dict__,'third_probe_corrected':c(a.observed[2]),'third_probe_expected':a.expected[2]},indent=2))

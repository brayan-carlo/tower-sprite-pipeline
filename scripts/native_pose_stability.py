"""Pixel checks for a translated rigid feature and a localized pose correction.

Inputs use the same RGBA convention and half-open pixel rectangles. Compare
PNG against PNG and decoded GIF against decoded GIF. Supply a region that
includes the old and new silhouettes, including the joint transition.
"""
import numpy as np
from PIL import ImageChops


def check_front_patch(source_xy, projected_xy):
    """Reject folded or collapsed elements of a continuously front-facing patch.

    Each array holds corresponding planar triangles of shape (N, 3, 2). Use
    source image coordinates and projected pixels with the same axis convention.
    Exclude surfaces that turn away from the camera by design.
    """
    source = np.asarray(source_xy, dtype=float)
    target = np.asarray(projected_xy, dtype=float)
    if (source.ndim != 3 or source.shape[1:] != (3, 2) or not len(source)
            or target.shape != source.shape):
        raise ValueError("Expected matching, nonempty (N, 3, 2) triangles")

    def winding(triangles):
        a, b, c = triangles.transpose(1, 0, 2)
        u, v = b - a, c - a
        return u[:, 0]*v[:, 1] - u[:, 1]*v[:, 0]

    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        original = winding(source)
        mapped = winding(target)
        ratios = mapped / original
    if not np.all(np.isfinite(original)) or np.any(original == 0):
        raise ValueError("Invalid source triangle")
    bad = np.flatnonzero(~np.isfinite(ratios) | (ratios <= 0))
    if len(bad):
        raise ValueError(f"{len(bad)} invalid projected triangles, first index {bad[0]}")
    return float(ratios.min()), float(ratios.max())


def _check_bounds(image, box):
    if image.mode != "RGBA":
        raise ValueError("Expected RGBA")
    left, top, right, bottom = box
    if not all(type(n) is int for n in (left, top, right, bottom)):
        raise ValueError("Use integer pixel bounds")
    if not 0 <= left < right <= image.width or not 0 <= top < bottom <= image.height:
        raise ValueError("Empty or out-of-bounds patch")


def check_translated_patch(reference, frame, source_box, offset):
    """Check that an unoccluded patch keeps its pixels after translation."""
    x, y, r, b = source_box
    dx, dy = offset
    _check_bounds(reference, (x, y, r, b))
    anchor = reference.crop((x, y, r, b))
    if not anchor.getchannel("A").getbbox():
        raise ValueError("Reference patch is entirely transparent")
    if type(dx) is not int or type(dy) is not int:
        raise ValueError("Use an integer translation")
    target = (x+dx, y+dy, r+dx, b+dy)
    _check_bounds(frame, target)
    current = frame.crop(target)
    if anchor.tobytes() != current.tobytes():
        raise ValueError("Rigid patch changed after registration")


def check_local_change(before, after, allowed_box):
    """Return the bounds of all RGBA differences, rejecting any outside the box."""
    if before.size != after.size or before.mode != after.mode:
        raise ValueError("Frame size or mode changed")
    _check_bounds(before, allowed_box)
    # Check every band. RGB changes can have a zero alpha difference.
    bounds = ImageChops.difference(before, after).getbbox(alpha_only=False)
    if bounds is not None:
        x, y, r, b = allowed_box
        left, top, right, bottom = bounds
        if left < x or top < y or right > r or bottom > b:
            raise ValueError(f"Pixels outside the correction area changed: {bounds}")
    return bounds

"""Exact regression checks for an appearance-only pass on a skinned sprite."""
import numpy as np

def check_material_frame(before, after, visible):
    """Compare two lossless RGBA frames against a depth-tested material mask.

    The mask has to come from geometry, independently of any color difference.
    An occluded material can leave a frame unchanged. Check the visible views
    for a nonzero change at the clip level.
    """
    a, b, mask = map(np.asarray, (before, after, visible))
    if a.ndim != 3 or a.shape[-1] != 4 or a.shape != b.shape:
        raise ValueError('Expected two equally sized H x W x 4 frames')
    if a.dtype != np.uint8 or b.dtype != np.uint8:
        raise ValueError('Expected lossless 8-bit RGBA')
    if mask.shape != a.shape[:2] or mask.dtype != np.bool_:
        raise ValueError('Expected a boolean H x W mask')
    if np.any(mask & (a[..., 3] == 0)):
        raise ValueError('Visibility mask extends past the sprite')
    if not np.array_equal(a[..., 3], b[..., 3]):
        raise ValueError('Alpha changed')
    diff = np.any(a[..., :3] != b[..., :3], axis=-1)
    leaks = int(np.count_nonzero(diff & ~mask))
    if leaks:
        y, x = np.argwhere(diff & ~mask)[0]
        raise ValueError(f'{leaks} changed pixels outside the material, first at ({x}, {y})')
    return dict(visible=int(mask.sum()), changed=int(diff.sum()), outside=leaks)

def check_motion(control, candidate):
    """Require identical finite matrices for each frame or subsample and bone."""
    a, b = map(np.asarray, (control, candidate))
    if a.shape != b.shape or a.ndim != 4 or a.shape[-2:] != (4, 4) or not a.size:
        raise ValueError('Expected matching nonempty arrays of frame x bone x 4 x 4')
    if not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError('Invalid matrix')
    if not np.array_equal(a, b):
        i, j = np.argwhere(np.any(a != b, axis=(-1, -2)))[0]
        raise ValueError(f'Motion changed at sample {i}, bone {j}')
    return int(a.shape[0] * a.shape[1])

def check_geometry_frame(before, after, old_visible, new_visible, outline=False):
    """Check an actual mesh edit against separate depth passes at matching poses.

    Use outline=True only for a renderer with a one-pixel outline.
    The stricter check_material_frame still requires identical alpha for paint edits.
    """
    a, b, u, v = map(np.asarray, (before, after, old_visible, new_visible))
    if a.ndim != 3 or a.shape[-1] != 4 or a.shape != b.shape:
        raise ValueError('Expected two equally sized H x W x 4 frames')
    if a.dtype != np.uint8 or b.dtype != np.uint8:
        raise ValueError('Expected lossless 8-bit RGBA')
    if any(m.shape != a.shape[:2] or m.dtype != np.bool_ for m in (u, v)):
        raise ValueError('Expected two independent boolean visibility masks')
    mask = u | v
    if outline:
        # The image edges are not connected.
        g = mask.copy()
        g[1:] |= mask[:-1]
        g[:-1] |= mask[1:]
        g[:, 1:] |= mask[:, :-1]
        g[:, :-1] |= mask[:, 1:]
        mask = g
    diff = np.any(a != b, axis=-1)
    if np.any(diff & ~mask):
        y, x = np.argwhere(diff & ~mask)[0]
        raise ValueError(f'Change outside old and new geometry at ({x}, {y})')
    alpha = a[..., 3] != b[..., 3]
    return dict(visible=int(mask.sum()), changed=int(diff.sum()), outside=0,
                alpha_changed=int(alpha.sum()))

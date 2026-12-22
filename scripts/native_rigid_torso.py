"""Rigid chest in camera coordinates (right, down, depth toward viewer).

Author the rest surface once from the art. Rotate the full rib cage and
both shoulder sockets with one pose. Only ignore depth when rasterizing.
"""
from math import cos, radians, sin

import numpy as np


def _vector(value):
    point = np.asarray(value)
    if point.shape != (3,) or point.dtype.kind not in "iuf" or not np.isfinite(point).all():
        raise ValueError("Expected a finite XYZ point")
    return point.astype(float, copy=True)


class RigidTorso:
    """Move rest_pivot to pivot, with local yaw, pitch and screen roll in degrees."""

    def __init__(self, rest_pivot, pivot, *, yaw=0, pitch=0, roll=0):
        self.rest = _vector(rest_pivot)
        self.pivot = _vector(pivot)
        angles = _vector((yaw, pitch, roll))
        y, p, r = map(radians, angles)
        # Positive yaw brings the right shoulder toward the camera.
        turn = np.array([[cos(y), 0, -sin(y)], [0, 1, 0], [sin(y), 0, cos(y)]])
        nod = np.array([[1, 0, 0], [0, cos(p), sin(p)], [0, -sin(p), cos(p)]])
        tilt = np.array([[cos(r), -sin(r), 0], [sin(r), cos(r), 0], [0, 0, 1]])
        self.rotation = tilt @ nod @ turn

    def transform(self, points):
        """Transform a point or grid with a final XYZ dimension."""
        pts = np.asarray(points)
        if (pts.ndim == 0 or pts.shape[-1] != 3 or pts.dtype.kind not in "iuf"
                or not pts.size or not np.isfinite(pts).all()):
            raise ValueError("Expected finite XYZ coordinates")
        return (pts - self.rest) @ self.rotation.T + self.pivot


def check_rigid_landmarks(rest, posed, *, tolerance=1e-6):
    """Check 3D distances on the geometry actually passed to the renderer.

    Provide corresponding non-collinear points across both sides and heights.
    Projected XY distances alone can change during a valid turn.
    """
    if type(tolerance) not in (float, int) or not np.isfinite(tolerance) or tolerance < 0:
        raise ValueError("Expected a nonnegative absolute tolerance")
    a, b = np.asarray(rest, dtype=float), np.asarray(posed, dtype=float)
    if (a.ndim != 2 or a.shape[1] != 3 or a.shape[0] < 3 or a.shape != b.shape
            or not np.isfinite(a).all() or not np.isfinite(b).all()):
        raise ValueError("Expected matching finite XYZ landmarks")
    if np.linalg.matrix_rank(a - a[0]) < 2:
        raise ValueError("Landmarks must span the chest")
    i, j = np.triu_indices(len(a), 1)
    original = np.linalg.norm(a[i] - a[j], axis=1)
    current = np.linalg.norm(b[i] - b[j], axis=1)
    error = np.abs(current - original)
    if not np.isfinite(error).all() or error.max() > tolerance:
        k = int(np.argmax(error))
        raise ValueError(f"Chest span {i[k]} to {j[k]} changed by {error[k]:.6g}")
    return float(error.max())

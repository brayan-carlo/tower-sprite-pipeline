"""Position two rigid leg layers and a shoe in canvas coordinates (Y down).

The caller authors the stride, pitch, visible contact and occlusion order.
Angles are deltas from the supplied art, in native_articulation conventions.
"""
from math import atan2, cos, degrees, dist, isfinite, radians, sin, sqrt


def _point(value):
    if (not isinstance(value, (list, tuple)) or len(value) != 2
            or not all(type(c) in (int, float) and isfinite(c) for c in value)):
        raise ValueError("Expected a finite screen point")
    return value


def _angle(start, end):
    return degrees(atan2(end[1] - start[1], end[0] - start[0]))


def _delta(start, end):
    return (end - start + 180) % 360 - 180


def project(point, origin, target, angle):
    """Map a landmark with a unit-scale layer rotation and translation."""
    x, y = _point(point)
    ox, oy = _point(origin)
    tx, ty = _point(target)
    if type(angle) not in (int, float) or not isfinite(angle):
        raise ValueError("Expected a finite angle")
    c, s = cos(radians(angle)), sin(radians(angle))
    return tx + c * (x - ox) - s * (y - oy), ty + s * (x - ox) + c * (y - oy)


def sole_pitch(heel, toe, *, facing):
    """Degrees above horizontal from heel to toe, positive for toe up.

    Use homologous sole landmarks. Compare with a flat view of this
    boot at the same camera angle. Do not infer hidden contact pixels.
    """
    if facing not in ("left", "right"):
        raise ValueError("Expected left or right")
    hx, hy = _point(heel)
    tx, ty = _point(toe)
    forward = (tx - hx) * (1 if facing == "right" else -1)
    if forward <= 0:
        raise ValueError("Toe must project ahead of the heel")
    return degrees(atan2(hy - ty, forward))


def solve_leg(hip, knee, ankle, *, hip_target, foot_point, foot_target, pitch, facing,
              stride_projection=1.0):
    """Pin a shoe landmark to a target and bend the knee towards the facing side.

    All source points share one coordinate space. During swing, foot_point can
    be the ankle itself. Unreachable strides must be re-authored, never stretched.

    For an oblique walk use a fixed horizontal projection of the walking
    plane (cosine of its yaw from a side view). Vertical distances are
    unchanged. Supply the full bone lengths via the rest pose. The shoe
    landmarks and pitch already describe the visible view. Align both
    rigid art segments at the projected knee and hide excess length at
    the hip and ankle with overlaps. Check those overlaps in every pose.
    """
    if facing not in ("left", "right"):
        raise ValueError("Expected left or right")
    if type(stride_projection) not in (float, int) or not 0 < stride_projection <= 1:
        raise ValueError("Expected a stride projection in (0, 1]")
    x, y = _point(hip_target)
    a, b = dist(_point(hip), _point(knee)), dist(knee, _point(ankle))
    goal = project(ankle, foot_point, foot_target, pitch)
    sagittal_goal = (goal if stride_projection == 1 else
                     (x + (goal[0] - x) / stride_projection, goal[1]))
    length = dist(hip_target, sagittal_goal)
    if min(a, b, length) <= 0 or not abs(a - b) <= length <= a + b:
        raise ValueError(f"Unreachable leg length {length:.2f} outside [{abs(a-b):.2f}, {a+b:.2f}]")
    dx, dy = (sagittal_goal[0] - x) / length, (goal[1] - y) / length
    along = (a*a - b*b + length*length) / (2 * length)
    bend = sqrt(max(0, a*a - along*along)) * (1 if facing == "left" else -1)
    joint = x + stride_projection * (dx * along - dy * bend), y + dy * along + dx * bend
    return {
        "hip": tuple(hip_target), "knee": joint, "ankle": goal,
        "thigh_angle": _delta(_angle(hip, knee), _angle(hip_target, joint)),
        "shin_angle": _delta(_angle(knee, ankle), _angle(joint, goal)),
        "foot_angle": pitch,
    }

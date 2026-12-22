"""Ankle motion for an articulated walking cycle, in the walking plane.

Distances use one art scale. Positive pitch raises the toe. Y points down.
Angles are in degrees. Speed and pitch rate must use the same time unit.
"""
from math import cos, isfinite, radians, sin, sqrt


def _check(*args):
    if any(type(v) not in (float, int) or not isfinite(v) for v in args):
        raise ValueError("Expected finite animation controls")


def ankle_boundary(origin, lane, *, speed, pitch, pitch_rate, yaw, heel, toe, height):
    """Ankle (forward, lateral) position and velocity at a support boundary.

    The virtual flat-foot origin moves backwards at speed. Fixed yaw keeps
    the loaded edge in its lane. Rotation about that edge contributes to
    both horizontal components of ankle velocity.
    """
    _check(origin, lane, speed, pitch, pitch_rate, yaw, heel, toe, height)
    if not heel < 0 < toe or height <= 0 or not -90 < pitch < 90:
        raise ValueError("Invalid boot geometry")
    if pitch == 0 and pitch_rate != 0:
        raise ValueError("A flat handoff needs a stationary pitch")
    edge = heel if pitch >= 0 else toe
    c, s = cos(radians(pitch)), sin(radians(pitch))
    cy, sy = cos(radians(yaw)), sin(radians(yaw))
    offset = edge * (1. - c) - height * s
    rate = (edge * s - height * c) * radians(pitch_rate)
    return (origin + offset * cy, lane - offset * sy), (-speed + rate * cy, -rate * sy)


def airborne_origin(ankle_forward, ankle_lateral, *, pitch, yaw, heel, toe, height):
    """Recover the virtual sole origin from an independently posed ankle."""
    _check(ankle_forward, ankle_lateral)
    delta, _ = ankle_boundary(0., 0., speed=0., pitch=pitch, pitch_rate=0.,
                              yaw=yaw, heel=heel, toe=toe, height=height)
    return ankle_forward - delta[0], ankle_lateral - delta[1]


def descent_for_reach(hip, ankle, *, thigh, shin, min_bend):
    """Downward clearance needed at the pelvis to retain a minimum knee bend.

    The bend is zero at full extension. Use the result to plan a smooth
    approach, then solve and check both legs along the entire pelvis path.
    """
    if len(hip) != 3 or len(ankle) != 3:
        raise ValueError("Expected two XYZ points")
    _check(*hip, *ankle, thigh, shin, min_bend)
    if min(thigh, shin) <= 0 or not 0 <= min_bend < 180 or hip[1] >= ankle[1]:
        raise ValueError("Invalid leg geometry")
    lateral2 = (ankle[0] - hip[0])**2 + (ankle[2] - hip[2])**2
    if lateral2 + (ankle[1] - hip[1])**2 < (thigh - shin)**2:
        raise ValueError("Leg is already folded beyond its inner reach")
    span2 = thigh**2 + shin**2 + 2 * thigh * shin * cos(radians(min_bend))
    reserve = span2 - lateral2
    if reserve <= 0:
        raise ValueError("Shorten the stride or advance the pelvis")
    return max(0., ankle[1] - hip[1] - sqrt(reserve))

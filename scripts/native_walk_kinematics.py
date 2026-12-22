"""Sagittal walk kinematics. Positions in art units, forward positive, Y down.

All angles are degrees. The floor is in the walking plane, before camera
projection. A positive shoe angle raises the toes. Sole extents are signed
distances from the vertical through the ankle in the flat pose.
"""
from math import cos, hypot, isfinite, radians, sin, sqrt


def _finite(*numbers):
    if any(type(x) not in (int, float) or not isfinite(x) for x in numbers):
        raise ValueError("Expected finite coordinates")


def foot_landmark(ankle, pitch, forward, down):
    """World point of a local landmark, including the heel or ball."""
    x, y = ankle
    _finite(x, y, pitch, forward, down)
    c, s = cos(radians(pitch)), sin(radians(pitch))
    return x + forward*c + down*s, y - forward*s + down*c


def rolling_foot(origin, floor, *, heel, toe, height, pitch, lift):
    """Rotate a flat sole about its loaded edge along a moving ground track.

    origin is where the ankle would stand on that track with the sole flat.
    Positive lift translates the whole boot up for a caller-authored swing.
    """
    _finite(origin, floor, heel, toe, height, pitch, lift)
    if not heel < 0 < toe or height <= 0 or lift < 0 or not -90 < pitch < 90:
        raise ValueError("Invalid foot profile or motion")
    pivot = heel if pitch >= 0 else toe
    ankle = foot_landmark((origin + pivot, floor - lift), pitch, -pivot, -height)
    return {
        "ankle": ankle,
        "heel": foot_landmark(ankle, pitch, heel, height),
        "toe": foot_landmark(ankle, pitch, toe, height),
    }


def bend_knee(hip, ankle, thigh, shin):
    """Find the forward intersection of two circles without length scaling."""
    x, y = hip
    u, v = ankle
    _finite(x, y, u, v, thigh, shin)
    dx, dy = u-x, v-y
    length = hypot(dx, dy)
    if min(thigh, shin, dy) <= 0 or not abs(thigh-shin) <= length <= thigh+shin:
        raise ValueError(f"Unreachable walk pose at distance {length:.3f}")
    along = (thigh**2 - shin**2 + length**2) / (2*length)
    bend = sqrt(max(0, thigh**2 - along**2))
    return (x + (dx*along + dy*bend)/length,
            y + (dy*along - dx*bend)/length)


def knee_in_space(hip, ankle, thigh, shin, *, swivel=0):
    """Return a forward knee in (forward, down, lateral) walk coordinates.

    Start with lateral separation divided in proportion to the link lengths.
    Optionally rotate this knee about the line from hip to ankle. Swivel is
    in degrees, with negative angles opening towards positive lateral.
    """
    x, y, side = hip
    u, v, other = ankle
    _finite(x, y, side, u, v, other, thigh, shin, swivel)
    if not -90 < swivel < 90:
        raise ValueError("Expected a forward knee bend")
    lateral = other - side
    if min(thigh, shin) <= 0 or abs(lateral) >= thigh + shin:
        raise ValueError("Invalid lengths or lateral reach")
    share = lateral / (thigh + shin)
    scale = sqrt(1 - share**2)
    knee = bend_knee((x, y), (u, v), thigh*scale, shin*scale)
    point = (*knee, side + share*thigh)
    if swivel == 0:
        return point

    # Rodrigues rotation about the hip-ankle line keeps both radii fixed.
    length = hypot(u-x, v-y, lateral)
    a, b, c = (u-x)/length, (v-y)/length, lateral/length
    dx, dy, dz = point[0]-x, point[1]-y, point[2]-side
    along = a*dx + b*dy + c*dz
    co, si = cos(radians(swivel)), sin(radians(swivel))
    cross = (b*dz-c*dy, c*dx-a*dz, a*dy-b*dx)
    return tuple(origin + co*offset + si*normal + (1-co)*along*axis
                 for origin, offset, normal, axis in
                 zip((x, y, side), (dx, dy, dz), cross, (a, b, c)))


def sole_in_space(origin, floor, lateral, *, yaw, **profile):
    """Place ankle and both sole ends in a lane with an independent foot yaw.

    Positive yaw turns towards negative lateral. The loaded point stays put
    for a fixed origin and yaw as the shoe rolls on that end of the sole.
    """
    _finite(lateral, yaw)
    foot = rolling_foot(origin, floor, **profile)
    c, s = cos(radians(yaw)), sin(radians(yaw))
    return {
        name: (origin + (x-origin)*c, y, lateral - (x-origin)*s)
        for name, (x, y) in foot.items()
    }


def view(point, lateral, *, heading, elevation):
    """Orthographic camera coordinates (screen X, screen Y, depth).

    Heading is measured from front towards screen left. Elevation is the
    camera angle above a horizontal view. Depth increases towards the camera.
    """
    forward, down = point
    _finite(forward, down, lateral, heading, elevation)
    h, e = radians(heading), radians(elevation)
    x = lateral*cos(h) - forward*sin(h)
    z = lateral*sin(h) + forward*cos(h)
    return x, down*cos(e)+z*sin(e), z*cos(e)-down*sin(e)

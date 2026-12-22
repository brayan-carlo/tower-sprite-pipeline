"""Two-foot support timing and socket placement for a cyclic biped walk.

Inputs are animation controls in consistent time/length units. Load fractions
are blend weights for a pose, not a ground reaction force measurement.
"""
from math import cos, dist, isfinite, radians, sin


def _numbers(*values):
    if any(type(x) not in (float, int) or not isfinite(x) for x in values):
        raise ValueError("Expected finite scalar controls")


def support_share(phase, *, step, overlap, period=None):
    """Load on one foot from heel strike until the other takes over.

    Step is the time until the other heel lands. For asymmetric motion use
    the same period on both feet and complementary step lengths in time.
    """
    _numbers(phase, step, overlap)
    if period is None:
        period = 2 * step
    _numbers(period)
    if not 0 < overlap < min(step, period - step):
        raise ValueError("Double support should be shorter than the step")
    t = phase % period
    receiving = t < step
    x = min(1., (t if receiving else t - step) / overlap)
    # Zero speed and acceleration as each foot takes or releases full load.
    value = max(0., min(1., x**3 * (10 + x * (6*x - 15))))
    return value if receiving else 1. - value


def hip_sockets(center, *, width, yaw, drop):
    """Return near and far hips of one rigid pelvis in (forward, down, lateral).

    Positive yaw advances the near hip. Positive drop lowers the near hip.
    All angles are degrees. Apply the camera after solving both legs.
    """
    if len(center) != 3:
        raise ValueError("Expected a three-dimensional pelvic midpoint")
    _numbers(*center, width, yaw, drop)
    if width <= 0 or max(abs(yaw), abs(drop)) >= 90:
        raise ValueError("Invalid hip width or pelvis orientation")
    y, d = radians(yaw), radians(drop)
    axis = (cos(d)*sin(y), sin(d), cos(d)*cos(y))
    return tuple(tuple(v + sign * .5 * width * a for v, a in zip(center, axis))
                 for sign in (1, -1))


def knee_frame(hip, knee, ankle):
    """Return the down tangent, outward bend normal and half-angle cosine.

    Work in 3D. The normal follows the front of the flexing joint. Project the
    tangent only after construction. At full extension the normal is zero.
    """
    for p in (hip, knee, ankle):
        if len(p) != 3:
            raise ValueError("Expected three XYZ joint points")
        _numbers(*p)
    a, b = dist(hip, knee), dist(knee, ankle)
    if min(a, b) <= 1e-9:
        raise ValueError("Missing thigh or shin")
    incoming = [(v-u)/a for u, v in zip(hip, knee)]
    outgoing = [(v-u)/b for u, v in zip(knee, ankle)]
    avg = tuple((u+v)/2 for u, v in zip(incoming, outgoing))
    bend = tuple((u-v)/2 for u, v in zip(incoming, outgoing))
    compression = dist(avg, (0., 0., 0.))
    if compression < 1e-8:
        raise ValueError("Folded joint needs an explicit orientation")
    return tuple(v/compression for v in avg), bend, min(1., compression)

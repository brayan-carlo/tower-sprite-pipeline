"""Terminal swing in ground coordinates. Units are chosen by the rig."""
from math import cos, isfinite, pi, radians, sin


def _check(*values):
    if any(type(x) not in (int, float) or not isfinite(x) for x in values):
        raise ValueError("Expected finite animation controls")


def settle(start, target, *, velocity, acceleration, elapsed, duration):
    """Quintic approach with given incoming derivatives and a stationary end.

    Use on one coordinate in the frame of the landing surface. Both the
    velocity and acceleration are zero at touchdown. The initial derivatives
    and the duration must use the same clock. Check clearance and speed along
    the result, since arbitrary incoming derivatives may cause overshoot.
    """
    _check(start, target, velocity, acceleration, elapsed, duration)
    if duration <= 0 or not 0 <= elapsed <= duration:
        raise ValueError("Expected an instant in a positive landing interval")
    if elapsed == 0:
        return float(start)
    u = elapsed / duration
    gap = start - target
    rate = velocity * duration
    half = .5 * acceleration * duration**2
    return target + (1 - u)**3 * (gap * (1 + u * (3 + 6*u))
                                  + rate * u * (1 + 3*u) + half * u*u)

def cubic_state(left, right, tangent_left, tangent_right, u):
    """Position and first two derivatives of a unit-interval Hermite cubic."""
    _check(left, right, tangent_left, tangent_right, u)
    if not 0 <= u <= 1:
        raise ValueError("Expected a fraction of the cubic interval")
    delta = right - left
    b = 3*delta - 2*tangent_left - tangent_right
    c = tangent_left + tangent_right - 2*delta
    return (left + u*(tangent_left + u*(b + u*c)),
            tangent_left + u*(2*b + 3*u*c), 2*b + 6*u*c)


def heel_state(forward, lateral, pitch, yaw, *, heel, height):
    """Forward and lateral heel motion from the ankle and two rotations.

    Every input state is a (position, velocity, acceleration) triple in the
    same time unit. Rotation inputs use degrees. For a moving root include
    its motion in the ankle state before computing a ground-relative stop.
    """
    for state in (forward, lateral, pitch, yaw):
        if len(state) != 3:
            raise ValueError("Expected position, velocity and acceleration")
        _check(*state)
    _check(heel, height)
    if heel >= 0 or height <= 0 or abs(pitch[0]) >= 90:
        raise ValueError("Invalid heel placement")
    angle, rate, acc = map(radians, pitch)
    z, spin, acc_z = map(radians, yaw)
    f = heel*cos(angle) + height*sin(angle)
    g = -heel*sin(angle) + height*cos(angle)
    v = g*rate
    a = g*acc - f*rate**2

    def component(u, base):
        ca, sa = cos(u), sin(u)
        offset = f*ca
        velocity = v*ca - f*sa*spin
        accel = (a - f*spin*spin)*ca - (2*v*spin + f*acc_z)*sa
        return base[0] + offset, base[1] + velocity, base[2] + accel

    return component(z, forward), component(z + pi/2, lateral)

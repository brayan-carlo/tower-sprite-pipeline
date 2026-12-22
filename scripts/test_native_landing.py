import math
import unittest

from native_landing import cubic_state, heel_state, settle
from native_walk_kinematics import sole_in_space


class LandingTests(unittest.TestCase):
    def test_start_and_touchdown_position_velocity_acceleration(self):
        def f(t):
            return settle(3., 101., velocity=15., acceleration=-3., elapsed=t, duration=4.)
        h = 1.e-3
        for time, step, expected in ((0., h, (3., 15., -3.)), (4., -h, (101., 0., 0.))):
            a, b, c, d = (f(time + i*step) for i in range(4))
            self.assertEqual(a, expected[0])
            self.assertAlmostEqual((-3*a + 4*b - c)/(2*step), expected[1], delta=1.e-4)
            self.assertAlmostEqual((2*a - 5*b + 4*c - d)/step**2, expected[2], delta=1.e-4)

    def test_smooth_braking_in_either_direction(self):
        for sign in (-1., 1.):
            path = [settle(0., sign*50., velocity=sign, acceleration=0.,
                           elapsed=t, duration=100.) for t in range(101)]
            speed = [(b-a)*sign for a, b in zip(path, path[1:])]
            self.assertTrue(all(a > b > 0 for a, b in zip(speed, speed[1:])))
            self.assertLess(speed[-1], .0001)

    def test_same_pose_on_millisecond_and_second_clocks(self):
        for t in range(81):
            ms = settle(-40., 28., velocity=.98, acceleration=-.002, elapsed=t, duration=80.)
            sec = settle(-40., 28., velocity=980., acceleration=-2000.,
                         elapsed=t/1000., duration=.08)
            self.assertAlmostEqual(ms, sec)

    def test_cubic_state_including_off_knot_position(self):
        # f(u) = 3u^3 - 2u^2 + 4u + 5
        for t in (0., .3, .5, .82, 1.):
            state = cubic_state(5., 10., 4., 9., t)
            self.assertLess(math.dist(state, (3*t**3 - 2*t*t + 4*t + 5,
                                               9*t*t - 4*t + 4, 18*t - 4)), 1.e-10)

    def test_projected_heel_matches_a_rotating_sole(self):
        for initial_pitch in (-25., 12.):
            states = (21., 75., -11.), (-31., 1., -9.), (initial_pitch, 37., 3.), (9., 14., -8.)
            fx, fz = heel_state(*states, heel=-34., height=79.)
            def sample(t):
                x, z, pitch, yaw = [a + b*t + .5*c*t*t for a, b, c in states]
                foot = sole_in_space(0., 0., 0., pitch=pitch, yaw=yaw, heel=-34.,
                                     toe=112., height=79., lift=11.)
                return tuple(v + foot["heel"][i] - foot["ankle"][i]
                             for v, i in ((x, 0), (z, 2)))
            h = 1.e-4
            for i, (p, v, a) in enumerate((fx, fz)):
                self.assertAlmostEqual(sample(0)[i], p)
                self.assertAlmostEqual((sample(h)[i]-sample(-h)[i])/(2*h), v, delta=1.e-5)
                self.assertAlmostEqual((sample(h)[i]+sample(-h)[i]-2*p)/h**2, a, delta=1.e-4)

    def test_invalid_bounds_and_geometry(self):
        for t, duration in ((-1, 10), (11, 10), (0, 0), (True, 10), (math.inf, 3)):
            with self.assertRaises(ValueError):
                settle(0, 1, velocity=1, acceleration=0, elapsed=t, duration=duration)
        for u in (-.1, 1.1, math.nan):
            with self.assertRaises(ValueError):
                cubic_state(1, 2, 3, 4, u)
        flat = (0, 0, 0)
        for bad in ((0, 1), (0, 1, False), (90, 0, 0), (1, 2, math.nan)):
            with self.assertRaises(ValueError):
                heel_state(flat, flat, bad, flat, heel=-34, height=79)


if __name__ == "__main__":
    unittest.main()

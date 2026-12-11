"""Clock and moving-target playback for eight-view, two-dimensional game art.

All positions use package pixels (+Y down). Time is absolute in milliseconds.
A target sampler returns its current feet (x, y), or None while out of play.
"""
from dataclasses import dataclass
import math


DIRECTIONS = ("e", "se", "s", "sw", "w", "nw", "n", "ne")
PHASES = ("ready", "prepare", "release", "reload")


@dataclass(frozen=True)
class Shot:
    started: int
    origin: tuple
    target: tuple
    velocity: tuple
    lifetime: float
    control: tuple
    travel_ms: float
    initial_angle: float
    initial_scale: float
    extra_lift: float = 0

    def _progress(self, time_ms):
        return max(0., (time_ms - self.started) / self.travel_ms)

    def _tangent(self, u):
        x, y = (2*((1-u)*(c-a) + u*(b-c)) for a,c,b in zip(self.origin, self.control, self.target))
        return x, y - 32*self.extra_lift*u*(1-u)*(1-2*u)

    def position(self, time_ms):
        u = self._progress(time_ms)
        if u >= 1:
            return tuple(b + (u-1)*v for b,v in zip(self.target, self._tangent(1)))
        x, y = ((1-u)**2*a + 2*(1-u)*u*c + u**2*b for a,c,b in zip(self.origin, self.control, self.target))
        return x, y - self.extra_lift * (4*u*(1-u))**2

    def appearance(self, time_ms):
        u = min(1., self._progress(time_ms))
        dx, dy = self._tangent(u)
        angle = math.degrees(math.atan2(dy, dx)) if u and (dx or dy) else self.initial_angle
        blend = u*u*(3-2*u)
        return angle, self.initial_scale + (1-self.initial_scale)*blend

    def active(self, time_ms):
        return 0 <= time_ms - self.started < self.lifetime


class CombatClock:
    """Advance deterministic simulation independently of GIF/display frame rate."""

    sample_ms = 10
    turn_ms = 70
    hysteresis_deg = 4

    def __init__(self, spec):
        self.spec = spec
        self.direction = spec["initial_direction"]
        self.phase = "ready"
        self.phase_start = self.time_ms = 0
        self.next_sample = self.next_turn = 0
        self.has_target = False
        self.shots = []
        self.events = []

    @property
    def elapsed(self):
        return self.time_ms - self.phase_start

    def _event(self, kind, **details):
        self.events.append(dict(time_ms=self.time_ms, event=kind, direction=self.direction,
                                phase=self.phase, **details))

    def _phase(self, phase):
        self.phase = phase
        self.phase_start = self.time_ms
        self._event("phase")

    def _track(self, target):
        x, y = self.spec["ground"]
        dx, dy = target[0] - x, target[1] - y
        if dx == dy == 0:
            return False
        bearing = math.degrees(math.atan2(dy, dx))
        current = DIRECTIONS.index(self.direction)
        delta = (bearing - 45 * current + 180) % 360 - 180
        if abs(delta) <= 22.5 + self.hysteresis_deg:
            return True
        if self.time_ms >= self.next_turn:
            current = (current + (1 if delta > 0 else -1)) % 8
            self.direction = DIRECTIONS[current]
            self.next_turn = self.time_ms + self.turn_ms
            self._event("turn")
        return abs((bearing - 45 * current + 180) % 360 - 180) <= 22.5 + self.hysteresis_deg

    def _emit(self, target):
        pose = self.spec["views"][self.direction]["release"][0]
        origin = tuple(pose["socket"])
        dx, dy = target[0] - origin[0], target[1] - origin[1]
        distance = math.hypot(dx, dy)
        if distance:
            ux, uy = dx / distance, dy / distance
        else:
            angle = math.radians(DIRECTIONS.index(self.direction) * 45)
            ux, uy = math.cos(angle), math.sin(angle)
        extent = max(self.spec["size"])
        speed = extent / 290
        velocity = (ux * speed, uy * speed)
        projectile = self.spec["projectile"]
        lift = projectile.get("arc_px", 0)
        angle = math.degrees(math.atan2(uy, ux))
        control = (origin[0] + dx/2, origin[1] + dy/2 - 2*lift)
        travel = max(1., distance/speed)
        extra_lift = 0
        if projectile["rotates"] and "ammo_angle" in pose:
            angle = pose["ammo_angle"]
            heading = math.radians(angle)
            reach = min(distance*.8, max(extent*.10, distance*.35))
            control = (origin[0] + reach*math.cos(heading), origin[1] + reach*math.sin(heading))
            # A high mount and a nearby target can have almost no screen-space
            # separation. Leave enough display time to follow the curved projection.
            travel = max(250., travel)
            extra_lift = lift
        shot = Shot(self.time_ms, origin, tuple(target), velocity, travel + extent*.55/speed,
                    control, travel, angle, pose.get("ammo_scale", 1), extra_lift)
        self.shots.append(shot)
        self._event("shot", number=len(self.shots), origin=list(origin), target=list(target),
                    velocity=list(velocity), lifetime_ms=shot.lifetime, travel_ms=travel,
                    control=list(control), initial_angle=angle, initial_scale=shot.initial_scale, arc_px=lift)

    def _step(self, target):
        if target is None:
            if self.has_target and self.phase == "prepare":
                self._event("cancel")
                self._phase("ready")
            self.has_target = False
        elif not self.has_target:
            self.has_target = True
            if self.phase == "ready":
                self.phase_start = self.time_ms
        # Release art holds the emitted bearing. Reload resumes tracking.
        aligned = target is not None and self.phase != "release" and self._track(target)
        if self.elapsed < self.spec["timing_ms"][self.phase]:
            return
        if self.phase == "ready" and target is not None:
            self._phase("prepare")
        elif self.phase == "prepare" and aligned:
            self._phase("release")
            self._emit(target)
        elif self.phase == "release":
            self._phase("reload")
            if target is not None:
                self._track(target)
        elif self.phase == "reload":
            self._phase("ready")

    def advance(self, until_ms, target_at):
        """Sample the path at 10 ms and exact phase boundaries, even on a long frame."""
        if type(until_ms) is not int or until_ms < self.time_ms:
            raise ValueError("advance requires a nondecreasing integer time in ms")
        while self.next_sample <= until_ms:
            self.time_ms = self.next_sample
            self._step(target_at(self.time_ms))
            tick = (self.time_ms // self.sample_ms + 1) * self.sample_ms
            deadline = self.phase_start + self.spec["timing_ms"][self.phase]
            self.next_sample = min(tick, deadline) if deadline > self.time_ms else tick
        self.time_ms = until_ms
        return self

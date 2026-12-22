"""Local cyclic 3D walk retargeting. Right handed, centimetres, +X left, -Y forward, +Z up.

An in-place loop starts with left heel strike. Column vectors, global anatomical
frames. No renderer, Blender, network or project-specific bone names required.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, fields
import json
from pathlib import Path

import numpy as np

AXIAL = ("pelvis", "lumbar", "chest", "neck", "head")
SIDES = (("L", 1), ("R", -1))
ARMS = ("clavicle", "arm", "forearm", "hand")
INPUT = AXIAL + tuple(f"{bone}.{s}" for s, _ in SIDES for bone in (*ARMS, "foot", "toes"))


@dataclass(frozen=True)
class Body:
    thigh: float = 46
    shin: float = 44
    hip: float = 10  # distance from midline
    ankle: float = 8.4
    heel: float = 6.4
    ball: float = 11
    toe: float = 7
    sacrum: float = 6.5
    waist: float = 4.5
    chest: float = 40
    neck_forward: float = 3
    head_forward: float = 9
    neck: float = 9
    sternum: float = 3
    shoulder_height: float = 36.7
    clavicle: float = 20
    arm: float = 26.6
    forearm: float = 24.8

    def __post_init__(self):
        for key in fields(self):
            x = getattr(self, key.name)
            lower = 0 if key.name.endswith("_forward") else 1e-6
            if not np.isfinite(x) or x < lower:
                raise ValueError(f"invalid body dimension: {key.name}")

    @property
    def leg(self):
        return self.thigh + self.shin

    def sole(self):
        return np.array([[0., self.heel, -self.ankle], [0., -self.ball, -self.ankle],
                         [0., -self.toe, 0.]])


@dataclass(frozen=True)
class Gait:
    left_load: float = 0.
    right_load: float = 0.
    left_clearance: float = 0.
    right_clearance: float = 0.
    transfer: float = 1.
    recovery: float = 1.
    stabilization: float = .38
    knee_min: float = 8.
    knee_max: float = 125.
    elbow_min: float = 6.
    elbow_max: float = 140.
    arms: str = "symmetric"
    front_reach: float = 0.
    coordination: str = "auto"

    def __post_init__(self):
        for x in (self.left_load, self.right_load, self.transfer, self.recovery):
            if not 0 <= x <= 2:
                raise ValueError("relative loads and gains must be in [0, 2]")
        if not 0 <= self.stabilization <= 1:
            raise ValueError("stabilization must be in [0, 1]")
        if not 0 <= self.front_reach <= 1.25:
            raise ValueError("front_reach must be in [0, 1.25]")
        for deg in (self.left_clearance, self.right_clearance):
            if not 0 <= deg <= 20:
                raise ValueError("arm clearance must be in [0, 20] degrees")
        if self.coordination not in ("auto", "preserve"):
            raise ValueError("coordination must be auto or preserve")
        if self.arms not in ("source", "symmetric", "mirror"):
            raise ValueError("unknown arm style")
        for low, high in ((self.knee_min, self.knee_max), (self.elbow_min, self.elbow_max)):
            if not 0 < low < high < 180:
                raise ValueError("invalid joint limits")


def normalize(v):
    norm = np.linalg.norm(v, axis=-1, keepdims=True)
    if np.any(norm < 1e-9):
        raise ValueError("degenerate joint axis")
    return v / norm


def turn(axis, degrees):
    rad = np.deg2rad(degrees)
    out = np.broadcast_to(np.eye(3), rad.shape + (3, 3)).copy()
    a, b = (axis + 1) % 3, (axis + 2) % 3
    out[..., a, a] = out[..., b, b] = np.cos(rad)
    out[..., a, b] = -np.sin(rad)
    out[..., b, a] = np.sin(rad)
    return out


def euler(r):
    values = np.stack([np.arctan2(r[:, 2, 1], r[:, 2, 2]),
                       -np.arcsin(np.clip(r[:, 2, 0], -1, 1)),
                       np.arctan2(r[:, 1, 0], r[:, 0, 0])], axis=1)
    return np.rad2deg(np.unwrap(values, axis=0))


def rotation(xyz):
    return turn(2, xyz[:, 2]) @ turn(1, xyz[:, 1]) @ turn(0, xyz[:, 0])


def frame(p, r):
    result = np.broadcast_to(np.eye(4), (len(p), 4, 4)).copy()
    result[:, :3, 3], result[:, :3, :3] = p, r
    return result


def smooth(t, start, end):
    t = np.clip((t - start) / (end - start), 0., 1.)
    return t * t * (3. - 2. * t)


def response(x, fps, hz, damping=0.84):
    """Periodic steady state of y''+2*d*w*y'+w²*y=w²*x, without warmup frames."""
    ratio = np.fft.rfftfreq(len(x), 1 / fps) / hz
    gain = 1 / (1 - ratio ** 2 + 2j * damping * ratio)
    spectrum = np.fft.rfft(x, axis=0)
    spectrum *= gain.reshape((-1,) + (1,) * (x.ndim - 1))
    return np.fft.irfft(spectrum, n=len(x), axis=0)


def check_clip(clip):
    fps = float(clip["fps"])
    stride = float(clip["stride"])
    size = len(clip["pelvis"])
    if not (np.isfinite([fps, stride]).all() and fps > 0 and stride > 0 and size >= 16 and size % 2 == 0):
        raise ValueError("expected even samples, positive stride and frequency")
    for k in INPUT:
        a = clip[k]
        if a.shape != (size, 4, 4) or not np.isfinite(a).all():
            raise ValueError("invalid track " + k)
        r = a[:, :3, :3]
        if not (np.allclose(a[:, 3, :], [0, 0, 0, 1]) and
                np.allclose(r.transpose(0, 2, 1) @ r, np.eye(3), atol=2e-5) and
                np.allclose(np.linalg.det(r), 1, atol=2e-5)):
            raise ValueError("expected rigid anatomical frames for " + k)
    return size, fps, stride


def foot(clip, side, sign, source, body, phase, recovery, front_reach=0.):
    """Change sole dimensions about the active pivot, blending only on flat or free phases."""
    key = "foot." + side
    r = clip[key][:, :3, :3]
    toe_r = clip["toes." + side][:, :3, :3]
    scale = body.leg / source.leg
    ankle = clip[key][:, :3, 3] * scale
    angle = euler(r)[:, 2]
    yaw = turn(2, angle)
    heel, ball, tip = body.sole()
    dh, db, dt = body.sole() - source.sole() * scale
    use_ball = smooth(phase, .12, .29) - smooth(phase, .76, .98)
    use_tip = smooth(phase, .39, .51) - smooth(phase, .72, .91)
    ankle[:, 0] += .9 * sign * (body.hip - scale * source.hip)
    ankle[:, 2] += body.ankle - scale * source.ankle
    ankle += (yaw - r) @ dh + ((yaw - r) @ (db - dh)) * use_ball[:, None]
    ankle += ((yaw - toe_r) @ dt) * use_tip[:, None]
    # Pull up the trailing heel, lead with the knee, then settle before braking.
    up = smooth(phase, .598, .705) * (1 - smooth(phase, .705, .895))
    thru = smooth(phase, .688, .796) * (1 - smooth(phase, .796, .945))
    gain = body.leg * recovery
    ankle[:, 2] += gain * (.039 * up + .006 * thru)
    ankle[:, 1] += gain * (.013 * up - .021 * thru)
    ankle[:, 0] += sign * .006 * gain * thru
    flex = turn(0, recovery * (3.2 * up - 3.6 * thru))
    r, toe_r = r @ flex, toe_r @ flex
    if front_reach:
        # Bias the footprint forward at unchanged stride and cadence. A constant
        # offset throughout support keeps the active heel, ball and toe planted.
        def ramp(start, stop):
            u = np.clip((phase - start) / (stop - start), 0., 1.)
            return u**3 * (10 + u * (-15 + 6*u))

        free = ramp(.598, .735) - ramp(.747, .965)
        ankle[:, 1] -= body.leg * front_reach * (.068 - .041 * free)
        # Dorsiflex about the heel. Return to the original pitch before foot flat.
        roll = 1 - smooth(phase, 0, .105) + smooth(phase, .79, .943)
        pitch = turn(0, -5.8 * front_reach * roll)
        raised = r @ pitch
        ankle += (r - raised) @ heel
        r, toe_r = raised, toe_r @ pitch
        # The heel follows a descending arc into the first heel contact.
        fall = np.clip((phase - .90) / (1 - .90), 0., 1.)
        ankle[:, 2] += body.leg * front_reach * .018 * (smooth(phase, .811, .90) - fall**2 * (1.8 - .8 * fall))
    base = ankle + r @ ball
    return {"foot": frame(ankle, r), "toes": frame(base, toe_r),
            "heel": frame(ankle + r @ heel, r), "tip": frame(base + toe_r @ tip, toe_r)}


def leg_chain(hip, foot_t, sign, body, gait):
    ankle = foot_t[:, :3, 3]
    dist = np.linalg.norm(ankle - hip, axis=1)
    upper, lower = body.thigh, body.shin
    bend = np.degrees(np.arccos(np.clip((dist**2 - upper**2 - lower**2) / (2*upper*lower), -1, 1)))
    if bend.max() > gait.knee_max or bend.min() < gait.knee_min - .001:
        raise ValueError("stride outside knee range, recalibrate the profile")
    axis = normalize(ankle - hip)
    # The same hinge axis serves the thigh, the shin and the knee armour.
    yaw = euler(foot_t[:, :3, :3])[:, 2]
    pole = turn(2, .78 * yaw + 1.7 * sign) @ [0., -1., 0.]
    x = normalize(np.cross(pole, axis))
    along = (upper**2 - lower**2 + dist**2) / (2 * dist)
    height = np.sqrt(np.maximum(0, upper**2 - along**2))
    knee = hip + along[:, None]*axis + height[:, None]*np.cross(axis, x)

    def segment(z):
        z = normalize(z)
        return np.stack((x, np.cross(z, x), z), axis=2)

    cap = segment(normalize(hip - knee) + normalize(knee - ankle))
    patella = knee + cap @ [0., -body.shin * .103, 0.]
    patella += cap[:, :, 2] * ((25 - bend) * .00055 * body.shin)[:, None]
    return {"thigh": frame(hip, segment(hip - knee)), "shin": frame(knee, segment(knee - ankle)),
            "knee": frame(knee, cap), "patella": frame(patella, cap)}, bend


def arm_chain(clip, side, sign, body, gait, trunk, chest_delta, fps, impact):
    other = "R" if side == "L" else "L"
    load = gait.left_load if side == "L" else gait.right_load

    def track(key):
        current = clip[key + "." + side][:, :3, :3]
        if gait.arms == "source":
            return current
        mirror = np.diag([-1., 1., 1.])
        opposite = clip[key + "." + other][:, :3, :3]
        reflected = mirror @ np.roll(opposite, len(current)//2, axis=0) @ mirror
        if gait.arms == "mirror":
            return reflected
        return rotation((euler(current) + euler(reflected)) * .5)

    clav, arm, fore, hand = map(track, ARMS)
    angles = euler(arm)
    # Shoulder girdle glides around the rib cage as the humerus swings.
    reach = (angles[:, 0].mean() - angles[:, 0]) / 14.
    slide = response(reach, fps, 5.8)
    lift = 1.5 * np.abs(slide) - 2.15 * load - 1.8 * impact
    girdle = turn(2, -sign * 5.1 * slide) @ turn(1, -sign * lift)
    collar = chest_delta @ clav @ girdle
    base = trunk[:, :3, 3] + trunk[:, :3, :3] @ [sign * body.sternum, 0., body.shoulder_height]
    shoulder = base + collar @ [sign * body.clavicle, 0., 0.]
    blade = collar @ turn(2, sign * (27 - 7 * slide)) @ turn(0, -12.)
    scapula = shoulder + collar @ (np.array([-sign * .46, .36, -.18]) * body.clavicle)

    # One elbow hinge, calibrated carrying angle, and axial rotation about the radius.
    hz = 5.7 / np.sqrt(1 + load)
    lag = response(angles, fps, hz)
    upper = rotation(.36 * angles + .64 * lag) @ turn(0, -.95 * load)
    # Abduct from the shoulder while the arm sweeps past bulky hip gear.
    clearance = gait.left_clearance if side == "L" else gait.right_clearance
    beside = smooth(lag[:, 0], -12., 1.)
    upper = turn(1, -sign * clearance * beside) @ upper
    elbow = shoulder - upper[:, :, 2] * body.arm
    rel = arm.transpose(0, 2, 1) @ fore
    bend = np.rad2deg(np.arctan2(rel[:, 1, 2], rel[:, 2, 2]))
    carry = np.rad2deg(np.arcsin(np.clip(rel[:, 0, 2], -1, 1))).mean()
    twist = np.rad2deg(np.arctan2(-rel[:, 0, 1], rel[:, 0, 0]))
    bend = response(bend, fps, hz * .91) + 3.4 * load + 2.2 * impact
    bend = np.clip(bend, gait.elbow_min, gait.elbow_max)
    twist = response(twist + sign * (4. * slide - 2. * load), fps, hz)
    hinge = upper @ turn(0, -bend) @ turn(1, np.clip(carry, -13., 13.))
    lower = hinge @ turn(2, twist)
    wrist = elbow - lower[:, :, 2] * body.forearm
    wrist_rel = euler(fore.transpose(0, 2, 1) @ hand)
    wrist_rel = response(wrist_rel, fps, hz * .78)
    palm = lower @ rotation(np.clip(wrist_rel, [-45, -25, -40], [45, 25, 40]))
    return {"scapula": frame(scapula, blade), "clavicle": frame(base, collar),
            "arm": frame(shoulder, upper), "forearm": frame(elbow, lower),
            "radius": frame(elbow * .45 + wrist * .55, hinge @ turn(2, twist * .55)),
            "hand": frame(wrist, palm)}, bend


def soften_contact(hip, world, offsets, body, gait, phase):
    """Anticipate knee extension using the vertical reach of both feet near heel strike."""
    # Convolve the flexion angle rather than the world position so near-straight
    # knees still transition smoothly. The support pivot and leg lengths stay fixed.
    old = hip[:, 2].copy()
    radius = max(2, round(.065 * len(phase)))
    steps = np.arange(-radius, radius + 1)
    kernel = np.exp(-.5 * (steps / (.020 * len(phase)))**2)
    kernel /= kernel.sum()
    for side, sign in SIDES:
        t = (phase + (0.5 if sign == 1 else 0)) % 1 - .5
        window = smooth(t, -.17, -.08) * (1 - smooth(t, .034, .14))
        target = world["foot." + side][:, :3, 3] - offsets[side]
        xy2 = np.sum((target[:, :2] - hip[:, :2])**2, axis=1)
        total = body.thigh**2 + body.shin**2
        cross = 2 * body.thigh * body.shin
        angle = np.arccos(np.clip((xy2 + (old - target[:, 2])**2 - total) / cross, -1., 1.))
        # Moderate asymmetric residuals at the end of swing, then filter cyclically.
        contact = np.exp(-.5 * ((t + .025) / .042)**2)
        delta = angle[np.argmin(abs(t + .025))] - np.deg2rad(13.5)
        adjusted = angle - contact * np.clip(delta, -.08, .135)
        bend = sum(w * np.roll(adjusted, int(step)) for step, w in zip(steps, kernel))
        bend = np.maximum(bend, np.deg2rad(gait.knee_min))
        desired = target[:, 2] + np.sqrt(np.maximum(0., total + cross * np.cos(bend) - xy2))
        shift = np.clip(desired - old, -body.leg * .015, body.leg * .015)
        hip[:, 2] += window * min(1., gait.front_reach * 2.) * shift
    z = hip[:, 2].copy()
    filtered = sum(w * np.roll(z, int(step)) for step, w in zip(steps, kernel))
    hip[:, 2] = z + .73 * min(1., gait.front_reach * 2.) * (filtered - z)


def retarget(clip, source=Body(), body=Body(), gait=Gait()):
    """Return global frames and a separate dictionary of gait diagnostics."""
    n, fps, stride = check_clip(clip)
    phase = np.arange(n) / n
    scale = body.leg / source.leg
    world, diag = {}, {"fps": fps, "stride": stride * scale}
    # Normalized load schedule, not measured ground reaction forces.
    left = smooth(phase, 0, .096) - smooth(phase, .5, .596)
    diag["support_L"] = left
    transfer = response(left * 2 - 1, fps, 2.35, .95) * gait.transfer
    hit = 4 * left * (1 - left)
    impact = response(hit, fps, 4.3)
    balance = gait.left_load - gait.right_load
    hip = clip["pelvis"][:, :3, 3] * scale
    hip[:, 0] += body.hip * (.099 * transfer - .076 * balance)
    hip[:, 2] += body.ankle - source.ankle * scale - .012 * body.leg * impact
    pr = clip["pelvis"][:, :3, :3] @ turn(1, -1.33 * transfer)
    pr = pr @ turn(2, -.82 * np.cos(phase * 2 * np.pi) * gait.transfer)
    max_dist_sq = body.thigh**2 + body.shin**2 + 2 * body.thigh * body.shin * np.cos(np.radians(gait.knee_min))
    offsets = {}
    for s, sign in SIDES:
        q = (phase + (.5 if sign < 0 else 0.)) % 1
        feet = foot(clip, s, sign, source, body, q, gait.recovery, gait.front_reach)
        world.update({k + "." + s: v for k, v in feet.items()})
        offsets[s] = pr @ [sign * body.hip, 0, 0]
        target = feet["foot"][:, :3, 3] - offsets[s]
        vertical_sq = max_dist_sq - ((hip[:, :2] - target[:, :2])**2).sum(axis=1)
        if np.any(vertical_sq <= 0):
            raise ValueError("unreachable foot target")
        cap = target[:, 2] + np.sqrt(vertical_sq)
        # Soft minimum to avoid snapping a fully extended knee.
        hip[:, 2] -= .5 * (hip[:, 2] - cap + np.hypot(hip[:, 2] - cap, .005 * body.leg))

    if gait.front_reach:
        soften_contact(hip, world, offsets, body, gait, phase)

    def angles(key):
        return euler(clip[key][:, :3, :3])

    lean = response(transfer, fps, 4.4)
    lumbar_r = rotation(angles("lumbar")) @ turn(1, -.4 * transfer) @ turn(0, 1.3 * impact)
    thorax = angles("chest")
    chest_angles = thorax * .55 + response(thorax, fps, 5.6) * .45
    chest_angles[:, 0] += 2.55 * impact + (gait.left_load + gait.right_load) * .46
    chest_angles[:, 1] += -.82 * lean - .74 * balance
    chest_angles[:, 2] *= 1.08
    chest_r = rotation(chest_angles)
    neck_r = rotation(response(angles("neck"), fps, 5.9)) @ turn(1, lean * .56)
    head = angles("head")
    head_r = rotation(head.mean(0) + response(head - head.mean(0), fps, 4.3) * [.65, .56, .87])
    lumbar = hip + pr[:, :, 2] * body.sacrum
    trunk = lumbar + lumbar_r[:, :, 2] * body.waist
    # Estimate lateral head travel and share the compensating roll across trunk and neck.
    predicted = (trunk + chest_r @ [0, -body.neck_forward, body.chest]
                 + neck_r @ [0, -body.head_forward, body.neck])[:, 0]
    offset = (predicted - predicted.mean()) * gait.stabilization
    target = np.degrees(np.arctan2(-offset, body.chest + body.neck))
    counter = np.clip(.6 * target + .4 * response(target, fps, 5.), -4., 4.)
    chest_r = turn(1, .84 * counter) @ chest_r
    neck_r = turn(1, 1.7 * counter) @ neck_r
    change = chest_r @ clip["chest"][:, :3, :3].transpose(0, 2, 1)
    neck = trunk + chest_r @ [0, -body.neck_forward, body.chest]
    skull = neck + neck_r @ [0, -body.head_forward, body.neck]
    world.update(pelvis=frame(hip, pr), lumbar=frame(lumbar, lumbar_r), chest=frame(trunk, chest_r),
                 neck=frame(neck, neck_r), head=frame(skull, head_r))
    for s, sign in SIDES:
        legs, diag["knee_" + s] = leg_chain(hip + offsets[s], world["foot." + s], sign, body, gait)
        arms, diag["elbow_" + s] = arm_chain(clip, s, sign, body, gait, world["chest"], change, fps, impact)
        world.update({k + "." + s: v for k, v in {**legs, **arms}.items()})
    check_contacts(world, diag["stride"])
    if gait.coordination == "auto":
        from humanoid_balance import coordinate
        return coordinate(world, diag, body, gait)
    return world, diag


def check_contacts(world, stride):
    n = len(world["pelvis"])
    for side, sign in SIDES:
        q = (np.arange(n) + (n//2 if sign < 0 else 0)) % n / n
        for k, start, end in (("heel", 0, .108), ("toes", .108, .532), ("tip", .532, .596)):
            pos = world[k + "." + side][:, :3, 3].copy()
            pos[:, 1] -= q * stride
            points = pos[(q >= start) & (q < end)]
            error = np.linalg.norm(points - points[0], axis=1).max()
            if error > .12 or abs(points[:, 2]).max() > .12 or pos[:, 2].min() < -.12:
                raise ValueError(f"unstable ground contact {k}.{side}")


def skinning(world, rest, mapping):
    """Map semantic frames to a target bind pose. Both use the same axes and units."""
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("one semantic frame per target bone")
    return {bone: world[key] @ np.linalg.inv(rest[bone]) for key, bone in mapping.items()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("driver", type=Path)
    p.add_argument("profile", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    profile = json.loads(args.profile.read_text(encoding="utf-8"))
    with np.load(args.driver, allow_pickle=False) as src:
        clip = dict(src)
    if "walk_control" in profile:
        from humanoid_balance import refine_fitted
        if args.driver.resolve() != (args.profile.parent / profile["walk_control"]).resolve():
            raise ValueError("use the fitted walk_control as driver for this profile")
        data = refine_fitted(clip, profile)
    else:
        source = Body(**json.loads(str(clip["source"])))
        body = Body(**profile["body"])
        world, diag = retarget(clip, source, body, Gait(**profile["gait"]))
        data = dict(target=json.dumps(asdict(body)), **world, **diag)
    with args.output.open("xb") as out:
        np.savez_compressed(out, **data)
    if "walk_review" in data:
        print(data["walk_review"])


if __name__ == "__main__":
    main()

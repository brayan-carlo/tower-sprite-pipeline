"""Local humanoid motion library. Anatomical centimetres, +Z up, -Y forward, zero-based ticks."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

import numpy as np

from humanoid_3d import Body, Gait, SIDES, frame, normalize, retarget, smooth, turn

EXAMPLES = Path(__file__).resolve().parents[1] / 'assets/examples/humanoid-3d'
VARIANTS = ('IN', 'DN', 'IC', 'DC')


class Life:
    """Minimal example for an engine adapter. One terminal transition per spawn."""
    def __init__(self, hp):
        if not np.isfinite(hp) or hp <= 0:
            raise ValueError('spawn needs positive health')
        self.hp = hp

    @property
    def dead(self):
        return self.hp == 0

    def update(self, hp):
        if not np.isfinite(hp):
            raise ValueError('non-finite health')
        if self.dead:
            return None
        self.hp = max(0, hp)
        return 'death' if self.dead else None

    def can_play(self, action):
        return not self.dead and action in ('walk', 'attack')


def choose_attack(walk_frame, distance_cm):
    """V3.3 walk phase numbered 1..62. Return the clip and its zero-based start tick."""
    if not isinstance(walk_frame, (int, np.integer)) or not 1 <= walk_frame <= 62:
        raise ValueError('walk frame must be in 1..62')
    if not 180 <= distance_cm <= 210:
        raise ValueError('outside the calibrated 180..210 cm range')
    k = walk_frame - 1
    left = 1 <= k <= 31
    wait = 31 - k if left else (62 - k) % 62
    return ('I' if left else 'D') + ('C' if distance_cm < 198.49 else 'N'), 30 - wait


def _guides(world, b):
    for side, sign in SIDES:
        s = '.' + side
        def marker(name, parent, delta):
            world[name+s] = world[parent+s].copy()
            world[name+s][:, :3, 3] += world[parent+s][:, :3, :3] @ delta
        marker('heel', 'foot', b.sole()[0])
        marker('tip', 'toes', b.sole()[2])
        marker('patella', 'knee', [0, -.103*b.shin, 0])
        marker('radius', 'forearm', [0, 0, -.55*b.forearm])
        marker('scapula', 'clavicle', np.array([sign*.54, .36, -.18])*b.clavicle)


def _result(action, body, world, fps, events, travel, **extra):
    n = len(world['pelvis'])
    if len(travel) != n or not np.isfinite(travel).all() or not all(0 <= t < n for t in events.values()):
        raise ValueError('invalid timeline')
    for key, a in world.items():
        r = a[:, :3, :3]
        if (a.shape != (n, 4, 4) or not np.isfinite(a).all()
                or not np.allclose(r.transpose(0, 2, 1) @ r, np.eye(3), atol=2e-5)
                or not np.allclose(np.linalg.det(r), 1, atol=2e-5)):
            raise ValueError('invalid rigid track ' + key)
    return dict(action=action, target=json.dumps(asdict(body)), fps=fps, loop=action == 'walk',
                events=json.dumps(events), travel_cm=travel, **world, **extra)


def attack(code, outcome):
    """Calibrated right-handed cut. Hold both branches identical through the reach tick."""
    if code not in VARIANTS or outcome not in ('resisted', 'air'):
        raise ValueError('choose a supported lead, step and outcome')
    with np.load(EXAMPLES / 'corte-v12.npz', allow_pickle=False) as lib:
        a = lib[code].astype(float)
        air = outcome == 'air'
        if air:
            a[72:116] = lib[code+'_air']
        # Remove tiny subframe scale residuals from the source walk before baking a rigid rig.
        u, scale, vt = np.linalg.svd(a[..., :3])
        if np.max(abs(scale-1)) > .0001:
            raise ValueError('nonrigid attack template')
        a[..., :3] = u @ vt
        world = {str(k): frame(a[:, j, :, 3], a[:, j, :, :3]) for j, k in enumerate(lib['names'])}
        _guides(world, Body())
        events = {'step': 30, 'heel': 61, 'reach': 71, 'withdraw': 81, 'guard': 126}
        extra = dict(variant=code, outcome=outcome, sword=world['hand.R'] @ lib['Espada'],
                     shield=world['forearm.L'] @ lib['Escudo'])
        if not air:
            events.update(contact=71, compression=73, rebound=77)
            extra.update(target_tilt_deg=lib[code+'_tilt'], target_travel_cm=lib[code+'_compression'])
        return _result('attack', Body(), world, float(lib['fps']), events,
                       lib[code+'_travel'][int(air)], **extra)


def _segment(z, x):
    return np.stack((x, np.cross(z, x), z), axis=2)


def kneel(body, first='R', knee_radius=None):
    """Staggered knee landing on level ground, followed by a bowed terminal pose."""
    if first not in ('L', 'R'):
        raise ValueError('choose first knee L or R')
    b = body
    clearance = .18*b.shin if knee_radius is None else float(knee_radius)
    if not 0 < clearance < .35*b.shin:
        raise ValueError('invalid knee clearance in centimetres')
    t = np.arange(97, dtype=float)
    n = len(t)
    E = lambda a, z: smooth(t, a, z)
    arrival = {'L': 35, 'R': 35}
    arrival[first] = 32
    bias = 1 if first == 'L' else -1
    world, knees = {}, {}
    # Roll about a fixed ball. Keep the toes planted while the heel lifts.
    for s, sign in SIDES:
        stop = arrival[s]
        u = np.clip((t - 5) / 27, 0., 1.)
        if stop > 32:
            # The trailing knee catches up after the other lands. Limit pelvic roll on long legs.
            lead = min(.047, .18*b.hip/b.shin)
            u -= lead*(E(16, 32) - E(32, stop))
        drop = u*u*(2-u)
        yaw = turn(2, np.full(n, 4.*sign))
        foot_r = yaw @ turn(0, 66*smooth(drop, .12, .95))
        base = np.tile([sign*1.13*b.hip, -b.ball + bias*sign*.009*b.shin, 0.], (n, 1))
        ankle = base - foot_r @ b.sole()[1]
        world['toes.'+s] = frame(base, yaw)
        world['foot.'+s] = frame(ankle, foot_r)
        end_angle = np.degrees(np.arccos((clearance-ankle[-1, 2])/b.shin))
        shin_r = yaw @ turn(0, 9 + (end_angle-9)*drop)
        knees[s] = ankle + b.shin*shin_r[:, :, 2]
        if np.min(knees[s][:, 2]) < clearance - 1e-5:
            raise ValueError('knee below ground, recalibrate body')
    # Solve hip height and pelvic roll jointly. The two thighs keep their lengths.
    settle = E(34, 83)
    impact = E(25, 38) - E(38, 51)
    flex = 9 + 26*E(5, 32) + 4*impact + 5*settle
    y = (knees['L'][:, 1] + knees['R'][:, 1])*.5 + b.thigh*np.sin(np.radians(flex))
    x = bias*b.hip*(.14*E(0, 19) - .24*E(19, 38) + .06*settle)
    roll = np.zeros(n)
    for _ in range(8):
        heights = {}
        for s, sign in SIDES:
            delta = x + sign*b.hip*np.cos(roll) - knees[s][:, 0]
            dz2 = b.thigh**2 - delta**2 - (y-knees[s][:, 1])**2
            if np.any(dz2 <= 0):
                raise ValueError('unreachable hips')
            heights[s] = knees[s][:, 2] + np.sqrt(dz2)
        sine = (heights['R']-heights['L'])/(2*b.hip)
        if np.max(abs(sine)) >= .8:
            raise ValueError('reduce the interval between knee contacts for this profile')
        roll = np.arcsin(sine)
    pelvis = np.column_stack([x, y, .5*(heights['L']+heights['R'])])
    pr = turn(1, np.degrees(roll)) @ turn(0, 3 + 6*settle)
    world['pelvis'] = frame(pelvis, pr)
    for s, sign in SIDES:
        hip = pelvis + pr @ [sign*b.hip, 0, 0]
        knee = knees[s]
        ankle = world['foot.'+s][:, :3, 3]
        upper, lower = normalize(hip-knee), normalize(knee-ankle)
        if np.max(abs(np.linalg.norm(hip-knee, axis=1)-b.thigh)) > 1e-4:
            raise ValueError('hip solve did not converge')
        hinge = normalize(np.cross(upper, lower))
        world['thigh.'+s] = frame(hip, _segment(upper, hinge))
        world['shin.'+s] = frame(knee, _segment(lower, hinge))
        world['knee.'+s] = frame(knee, _segment(normalize(upper+lower), hinge))

    # The ribcage follows the pelvis, then the neck and head settle a few ticks later.
    sway = bias*(3*E(4, 27) - 5*E(28, 42) + 4*settle)
    lean = 4 + 9*E(1, 19) + 6*E(14, 35) + 12*(E(32, 42)-E(42, 55)) + 18*E(46, 85)
    lumbar = pelvis + pr[:, :, 2]*b.sacrum
    lr = turn(1, sway) @ turn(0, lean*.58)
    chest = lumbar + lr[:, :, 2]*b.waist
    cr = turn(1, sway) @ turn(0, lean)
    neck = chest + cr @ [0, -b.neck_forward, b.chest]
    nr = turn(1, sway) @ turn(0, lean + 10*E(33, 64))
    skull = neck + nr @ [0, -b.head_forward, b.neck]
    nod = 5 + 3*E(4, 18) + 25*E(31, 46) - 10*E(46, 58) + 36*E(54, 90)
    hr = turn(1, 1.6*sway) @ turn(0, nod)
    world.update(lumbar=frame(lumbar, lr), chest=frame(chest, cr),
                 neck=frame(neck, nr), head=frame(skull, hr))
    for s, sign in SIDES:
        lag = 2 if s == first else 0
        recoil = E(24+lag, 40+lag)-E(40+lag, 60+lag)
        collar = chest + cr @ [sign*b.sternum, 0, b.shoulder_height]
        cl = turn(1, sway+sign*(2+6*settle)) @ turn(2, -sign*(3+5*settle))
        sh = collar + cl @ [sign*b.clavicle, 0, 0]
        arm = turn(1, -sign*(12+6*recoil-5*settle)) @ turn(0, -5-10*recoil+12*settle)
        elbow = sh - arm[:, :, 2]*b.arm
        fore = arm @ turn(0, -34 + 9*E(7, 28)-7*recoil-11*settle)
        wrist = elbow - fore[:, :, 2]*b.forearm
        palm = fore @ turn(0, 7-15*E(20, 56)+2*recoil+12*E(54, 89))
        for key, p, r in [('clavicle', collar, cl), ('arm', sh, arm),
                          ('forearm', elbow, fore), ('hand', wrist, palm)]:
            world[key+'.'+s] = frame(p, r)
    _guides(world, b)
    events = {'death': 0, 'knee_L': arrival['L'], 'knee_R': arrival['R'], 'settled': 90}
    return _result('death', b, world, 60., events, np.zeros(n), knee_radius_cm=clearance,
                   trigger='previous_hp > 0 and hp <= 0', terminal=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    punch = sub.add_parser('punch', help='unarmed right cross from the fitted ogre walk')
    punch.add_argument('output', type=Path)
    punch.set_defaults(profile=EXAMPLES/'ogro.json')
    for name in ('walk', 'attack', 'death'):
        p = sub.add_parser(name)
        p.add_argument('output', type=Path)
        if name == 'attack':
            p.add_argument('--variant', choices=VARIANTS, default='IN')
            p.add_argument('--outcome', choices=('resisted', 'air'), required=True)
        else:
            p.add_argument('--profile', type=Path, default=EXAMPLES/'guerrero-v31.json')
            if name == 'death':
                p.add_argument('--first', choices=('L', 'R'), default='R')
                p.add_argument('--knee-radius', type=float)
    args = parser.parse_args()
    if args.action == 'attack':
        data = attack(args.variant, args.outcome)
    else:
        model = json.loads(args.profile.read_text(encoding='utf-8'))
        body = Body(**model['body'])
        if args.action == 'punch' or (args.action == 'walk' and 'walk_control' in model):
            from humanoid_balance import refine_fitted
            with np.load(args.profile.parent / model['walk_control'], allow_pickle=False) as control:
                data = refine_fitted(dict(control), model)
            if args.action == 'punch':
                from humanoid_punch import solve
                data = solve(data, model)
        elif args.action == 'walk':
            with np.load(EXAMPLES/'paso_base.npz', allow_pickle=False) as source:
                world, diag = retarget(source, Body(**json.loads(str(source['source']))),
                                       body, Gait(**model['gait']))
            n = len(world['pelvis'])
            data = _result('walk', body, world, diag['fps'], {'heel_L': 0, 'heel_R': n//2},
                           np.arange(n)*diag['stride']/n, **{k:v for k,v in diag.items() if k != 'fps'})
        else:
            data = kneel(body, args.first, args.knee_radius)
    with args.output.open('xb') as f:
        np.savez_compressed(f, **data)
    print(args.action, len(data['pelvis']), 'samples', data['events'])
    if 'walk_review' in data:
        print(data['walk_review'])



if __name__ == '__main__':
    main()

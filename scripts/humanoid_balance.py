"""Contact-driven weight shift and shoulder articulation for cyclic level walks.

The lateral trajectory is an animation estimate, not a measured force or a
physics simulation. Solve the entire periodic signal, including the seam.
"""
import json
import numpy as np

from humanoid_3d import (AXIAL, SIDES, Body, Gait, check_clip, check_contacts,
                         euler, frame, leg_chain, response, rotation, smooth, turn)


def _lowpass(values, width):
    """Cyclic zero-phase Gaussian. Width is expressed as a fraction of a stride."""
    k = np.arange(len(values)//2 + 1)
    gain = np.exp(-.5 * (2*np.pi*width*k)**2)
    return np.fft.irfft(np.fft.rfft(values, axis=0) *
                        gain.reshape((-1,) + (1,)*(values.ndim-1)), n=len(values), axis=0)


def _relative(parent, child):
    return np.linalg.inv(parent) @ child


def _pelvis(w, info, body, gait, broad):
    support = info['support_L']
    fps = float(info['fps'])
    x = w['pelvis'][:, :3, 3].copy()
    old = x[:, 0] - x[:, 0].mean()
    n = len(x)
    feet = [np.median(w['foot.'+s][:, 0, 3][mask])
            for s, mask in [('L', support > .99), ('R', support < .01)]]
    # Periodic solution of x'' = (g/h)(x - p), with p blending both stance
    # centres in double support. The pelvis follows only part of that target.
    centre = (feet[0]-feet[1])*(support-support.mean())
    omega = 2*np.pi*np.fft.rfftfreq(n, 1/fps)
    track = np.fft.irfft(np.fft.rfft(centre)/(1+body.leg*omega**2/981.), n=n)
    track = _lowpass(track, .032)
    amplitude = np.clip(np.max(abs(track)), .022*body.leg, .12*body.leg)
    unit = track/max(1e-8, np.max(abs(track)))
    mix = (.52 + .42*broad)*min(gait.transfer, 1.)
    desired = unit*amplitude*(1+.43*(gait.transfer-1))
    x[:, 0] += mix*(desired-old)
    # Lead with the supporting hip. The braking impulse lowers the pelvis a
    # little later than heel contact. Limit lift using BOTH actual ankles.
    a = euler(w['pelvis'][:, :3, :3])
    a[:, 1] += mix*(a[:, 1].mean()-unit*(2.3+1.65*broad)-a[:, 1])
    pr = rotation(_lowpass(a, .019))
    hit = _lowpass(response(4*support*(1-support), fps, 5.2, .83), .035)
    x[:, 2] = _lowpass(x[:, 2], .027) - body.leg*(.010+.020*broad)*hit
    limit2 = (body.thigh**2 + body.shin**2 +
              2*body.thigh*body.shin*np.cos(np.radians(gait.knee_min)))
    caps = []
    for side, sign in SIDES:
        ankle = w['foot.'+side][:, :3, 3] - pr @ [sign*body.hip, 0, 0]
        gap = limit2 - np.sum((ankle[:, :2]-x[:, :2])**2, axis=1)
        if np.any(gap <= 0):
            raise ValueError('lateral shift exceeds leg reach')
        caps.append(ankle[:, 2]+np.sqrt(gap))
    ceiling = np.minimum(*caps)
    excess = x[:, 2]-ceiling
    x[:, 2] -= .5*(excess + np.hypot(excess, body.leg*.005))
    return frame(x, pr), unit, hit


def _trunk(w, out, body, gait, broad, unit, hit, fps):
    angles = {k: _lowpass(euler(w[k][:, :3, :3]), .027) for k in AXIAL[1:]}
    # The thorax remains rigid. Let it lean into support, give the opposite
    # shoulder the forward arc, then let the head recover through the neck.
    tilt = response(unit, fps, 6.)*min(1., gait.transfer)
    rib = angles['chest']
    roll = rib[:, 1].copy()
    mix = .44 + .53*broad
    rib[:, 1] += mix*(roll.mean()+tilt*(1.7-.75*gait.stabilization)-roll)
    twist = rib[:, 2] - rib[:, 2].mean()
    rib[:, 2] += (.69-.15*broad)*twist + .31*response(twist, fps, 7.) - twist
    rib[:, 0] += 1.4*response(hit, fps, 6.2)
    angles['lumbar'][:, 1] += .46*(rib[:, 1]-roll)
    angles['neck'][:, 1] -= gait.stabilization*1.15*(rib[:, 1]-roll)
    angles['head'][:, 1] -= gait.stabilization*.34*(rib[:, 1]-roll)
    for parent, child, delta in [
        ('pelvis', 'lumbar', [0, 0, body.sacrum]),
        ('lumbar', 'chest', [0, 0, body.waist]),
        ('chest', 'neck', [0, -body.neck_forward, body.chest]),
        ('neck', 'head', [0, -body.head_forward, body.neck])
    ]:
        p = out[parent]
        out[child] = frame(p[:, :3, 3]+p[:, :3, :3] @ delta, rotation(angles[child]))


def _steady_head(out, body, gait, fps):
    """Damp only the stride component through a rigid neck, in anatomical space."""
    root, neck, head = (out[k][:, :3, 3] for k in ('pelvis', 'neck', 'head'))
    x = head[:, 0]
    n = len(x)
    # A stride has two steps. Select its lateral fundamental and leave the
    # double-frequency vertical bounce and shorter gestures in the source.
    phase = 2*np.pi*np.arange(n)/n
    basis = np.stack((np.cos(phase), np.sin(phase)), axis=1)

    def stride(values):
        return basis @ (basis.T @ (values-values.mean()))*(2./n)

    sway, hips = stride(x), stride(root[:, 0])
    width = np.ptp(hips)
    ratio = np.ptp(sway)/max(width, 1.e-8)
    # Do not amplify a quiet head or treat a deliberate turn as lateral sway.
    coherence = np.dot(sway, hips)/max(1.e-8, np.linalg.norm(sway)*np.linalg.norm(hips))
    active = (smooth(width/body.leg, .01, .045)*smooth(ratio, .54, .86)
              * smooth(coherence, .3, .8))
    gain = float(active*min(.56, .82*gait.stabilization))
    report = dict(beforeCm=float(np.ptp(x)), pelvisCm=float(np.ptp(root[:, 0])),
                  afterCm=float(np.ptp(x)), maxCorrectionDeg=0., neckLengthErrorCm=0.,
                  maxVerticalChangeCm=0., coherence=float(coherence))
    if gain <= 1.e-8:
        return report

    # The skull follows the step with a small delay. Preserve the mean offset
    # of the loaded side. Never translate the neck base or the torso.
    lag = response(sway, fps, 5.4, .86)
    shift = gain*(-sway + (1.-gain)*.95*(lag-sway))
    length = np.hypot(body.head_forward, body.neck)
    link = head-neck
    plane = np.linalg.norm(link[:, 1:], axis=1)
    if np.any(plane < 1.e-6*length):
        raise ValueError('degenerate neck direction')
    axis = np.column_stack((np.zeros(n), link[:, 2]/plane, -link[:, 1]/plane))
    old = np.arctan2(link[:, 0], plane)
    target = np.arcsin(np.clip((link[:, 0]+shift)/length, -.98, .98))
    delta = target-old
    # Scale the entire periodic curve instead of flattening individual peaks.
    scale = min(1., np.radians(10.)/max(1.e-9, np.max(abs(delta))))
    delta *= scale
    skew = np.zeros((n, 3, 3))
    skew[:, 0, 1], skew[:, 0, 2] = -axis[:, 2], axis[:, 1]
    skew -= skew.transpose(0, 2, 1).copy()
    swing = (np.eye(3) + np.sin(delta)[:, None, None]*skew
             + (1-np.cos(delta))[:, None, None]*(skew @ skew))
    neck_r = swing @ out['neck'][:, :3, :3]
    skull = neck + neck_r @ [0., -body.head_forward, body.neck]
    # Counter only the cyclic roll and yaw. Keep pitch and mean gaze.
    a = euler(out['head'][:, :3, :3])
    for channel, fraction in ((1, .64), (2, .53)):
        a[:, channel] -= fraction*gain*scale*stride(a[:, channel])
    # Do not introduce motion on a quiet trajectory or increase its range.
    if np.ptp(skull[:, 0]) >= np.ptp(x):
        return report
    out['neck'] = frame(neck, neck_r)
    out['head'] = frame(skull, rotation(a))
    report.update(afterCm=float(np.ptp(skull[:, 0])),
                  maxCorrectionDeg=float(np.degrees(np.max(abs(delta)))),
                  maxVerticalChangeCm=float(np.max(abs(skull[:, 2]-head[:, 2]))),
                  neckLengthErrorCm=float(np.max(abs(np.linalg.norm(skull-neck, axis=1)-length))))
    return report


def _shoulder(w, out, body, gait, broad, unit, hit, fps, side, sign):
    suffix = '.'+side
    load = gait.left_load if sign > 0 else gait.right_load
    root = out['chest']
    clav, arm, fore, hand = (k+suffix for k in ('clavicle','arm','forearm','hand'))
    # Work in chest space. Stagger clavicle, humerus and wrist response so
    # that the torso does not pull the whole arm through reversal at once.
    local = euler(_relative(w['chest'], w[clav])[:, :3, :3])
    collar = _lowpass(local, .037)
    rel = collar - collar.mean(axis=0)
    delay = response(rel, fps, 6.4/np.sqrt(1+load), .86)
    collar[:, 2] += .22*(delay[:, 2]-rel[:, 2])-.17*broad*rel[:, 2]
    settle = response(hit, fps, 5.0/np.sqrt(1+load))
    collar[:, 1] += (.35*delay[:, 1]-.72*rel[:, 1] +
                     (.84+.41*load)*unit+sign*(1.65+load)*settle)
    r = root[:, :3, :3] @ rotation(collar)
    base = root[:, :3, 3] + root[:, :3, :3] @ [sign*body.sternum, 0, body.shoulder_height]
    shoulder = base + r @ [sign*body.clavicle, 0, 0]
    out[clav] = frame(base, r)
    blade = 'scapula'+suffix
    out[blade] = out[clav] @ _relative(w[clav], w[blade])

    upper = _lowpass(euler(w[arm][:, :3, :3]), .018)
    pendulum = response(upper[:, 0], fps, 4.5/np.sqrt(1+load))
    upper[:, 0] += .72*(pendulum-upper[:, 0])
    rotation_arm = rotation(upper)
    joint = _relative(w[arm], w[fore])[:, :3, :3]
    angle = np.degrees(np.arctan2(joint[:, 1, 2], joint[:, 2, 2]))
    flex = .59*_lowpass(angle, .023)+.41*response(angle, fps, 4.3/np.sqrt(1+load))
    flex = np.clip(flex + 1.7*settle, gait.elbow_min, gait.elbow_max)
    rotation_fore = rotation_arm @ turn(0, angle-flex) @ joint

    # Preserve the fitted outboard space as the shoulder moves inward.
    # Rotate the complete chain about the glenoid. Never lengthen a limb.
    if broad > 0:
        thigh = 'thigh'+suffix
        delta = shoulder - out[thigh][:, :3, 3]
        span = body.arm*rotation_arm[:, :, 2] + body.forearm*rotation_fore[:, :, 2]
        old = w[hand][:, 0, 3] - w[thigh][:, 0, 3]
        reach = body.arm + body.forearm
        beside = smooth((delta[:, 1]-span[:, 1])/reach, -.52, -.14)
        loss = sign*(old-delta[:, 0]+span[:, 0]) + .019*reach*beside*load
        correction = np.rad2deg(np.arctan2(_lowpass(np.maximum(0., loss), .028),
                                           np.maximum(span[:, 2], body.arm*.5)))
        widen = turn(1, -sign*broad*correction)
        rotation_arm, rotation_fore = widen @ rotation_arm, widen @ rotation_fore
    elbow = shoulder-body.arm*rotation_arm[:, :, 2]
    wrist = elbow-body.forearm*rotation_fore[:, :, 2]
    out[arm] = frame(shoulder, rotation_arm)
    out[fore] = frame(elbow, rotation_fore)
    out[hand] = frame(wrist, rotation_fore @ _relative(w[fore], w[hand])[:, :3, :3])
    radius = 'radius'+suffix
    out[radius] = frame(.45*elbow+.55*wrist, rotation_fore @ _relative(w[fore], w[radius])[:, :3, :3])
    return flex


def measure_walk(w, fps):
    """Frame numbers are one-based. Use cycle-centred X to retain load offset."""
    x = w['pelvis'][:, 0, 3]
    x = x-x.mean()
    n = len(x)
    report = {}
    for side, sign in SIDES:
        start = 0 if sign > 0 else n//2
        ids = np.arange(start, start+n//2)
        entering = np.flatnonzero((sign*x[ids] > 0) & (sign*x[ids-1] <= 0))
        arm = w['arm.'+side][:, :3, 3]
        # Third forward difference, wrapped at the seam. Convert cm to metres.
        jerk = np.diff(np.vstack([arm[-2:], arm, arm[:1]]), n=3, axis=0)*(fps**3/100)
        rms = np.sqrt(np.mean(np.sum(jerk**2, axis=1)))
        report[side] = dict(heelFrame=start+1,
                            pelvisCrossFrame=int(start+entering[0]+1) if len(entering) else None,
                            doubleSupportEndFrame=start+int(np.ceil(n*.096)),
                            shoulderJerkRmsMS3=float(rms),
                            shoulderSweepCm=float(np.ptp(arm[:, 1])),
                            hipExcursionCm=float((sign*x[ids]).max()))
    return report


def _review(before, after, info, gait, head_balance):
    fps = float(info['fps'])
    old, new = measure_walk(before, fps), measure_walk(after, fps)
    flags = []
    for side, _ in SIDES:
        a, b = old[side], new[side]
        crossing = b['pelvisCrossFrame']
        if gait.transfer >= 1 and (crossing is None or crossing > b['doubleSupportEndFrame']):
            flags.append('late_transfer.'+side)
        if b['shoulderJerkRmsMS3'] > 1.05*a['shoulderJerkRmsMS3']:
            flags.append('shoulder_jerk.'+side)
        if b['shoulderSweepCm'] < .55*a['shoulderSweepCm']:
            flags.append('lost_shoulder_sweep.'+side)
        for key in ('heel', 'foot', 'toes', 'tip'):
            k = key+'.'+side
            if not np.array_equal(before[k], after[k]):
                raise ValueError('contact track changed: '+k)
    if head_balance['neckLengthErrorCm'] > 1.e-6:
        raise ValueError('unstable neck length')
    if head_balance['afterCm'] < .35*head_balance['beforeCm']:
        flags.append('lost_head_sway')
    return json.dumps(dict(before=old, after=new, headBalance=head_balance, frameBase=1, fps=fps,
                           unchangedFeet=True, flags=flags), allow_nan=False, indent=2)


def coordinate(w, info, body, gait):
    """Refine anatomical tracks once. Fixed contacts, root travel and clock."""
    support = np.asarray(info['support_L'])
    n = len(w['pelvis'])
    t = np.arange(n)/n
    if (support.shape != (n,) or not np.allclose(support, smooth(t, 0, .096)-smooth(t, .5, .596))):
        raise ValueError('expected a complete alternating support schedule')
    if info.get('coordinated', False):
        raise ValueError('walk already coordinated')
    broad = float(smooth(body.hip/body.leg, .14, .28))
    fps = float(info['fps'])
    out, diag = dict(w), dict(info)
    out['pelvis'], unit, hit = _pelvis(w, info, body, gait, broad)
    _trunk(w, out, body, gait, broad, unit, hit, fps)
    head_balance = _steady_head(out, body, gait, fps)
    pelvis = out['pelvis']
    for side, sign in SIDES:
        socket = pelvis[:, :3, 3] + pelvis[:, :3, :3] @ [sign*body.hip, 0, 0]
        leg, diag['knee_'+side] = leg_chain(socket, w['foot.'+side], sign, body, gait)
        out.update({k+'.'+side: v for k, v in leg.items()})
        diag['elbow_'+side] = _shoulder(w, out, body, gait, broad, unit, hit, fps, side, sign)
    diag['coordinated'] = True
    check_contacts(out, info['stride'])
    diag['walk_review'] = _review(w, out, info, gait, head_balance)
    return out, diag


def refine_fitted(data, profile):
    """Rebuild a fitted control, preserving every parent-relative accessory track."""
    n, fps, stride = check_clip(data)
    body, gait = Body(**profile['body']), Gait(**profile['gait'])
    if str(data['action']) != 'walk' or not bool(data['loop']) or bool(data.get('coordinated', False)):
        raise ValueError('expected an unmodified cyclic walking control')
    if Body(**json.loads(str(data['target']))) != body:
        raise ValueError('control proportions do not match profile')
    if json.loads(str(data['events'])) != {'heel_L': 0, 'heel_R': n//2}:
        raise ValueError('control needs alternating heel contacts at 0 and half cycle')
    if not np.allclose(data['travel_cm'], np.arange(n)*stride/n):
        raise ValueError('inconsistent walk travel')
    w = {k:v for k,v in data.items() if np.shape(v) == (n,4,4)}
    check_contacts(w, stride)
    if gait.coordination == 'preserve':
        return dict(data)
    info = dict(fps=fps, stride=stride, support_L=data['support_L'])
    out, diag = coordinate(w, info, body, gait)
    links = profile.get('attachments', {})
    for child, parent in links.items():
        if parent in links or child not in w or parent not in out or out[child] is not w[child]:
            raise ValueError('expected an accessory on an anatomical parent')
        out[child] = out[parent] @ _relative(w[parent], w[child])
    order = list(data['order'])
    fixed = {k+'.'+side for k in ('foot','heel','tip','toes') for side, _ in SIDES}
    for key in order:
        if key not in fixed and out[key] is w[key]:
            raise ValueError('unmapped attachment: '+key)
    skin = np.stack([out[key] for key in order], axis=1) @ np.linalg.inv(data['bind'])
    return {**data, **out, **diag, 'skin': skin}

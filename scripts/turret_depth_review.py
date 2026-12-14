"""Check that a moving part crosses a real opaque foreground and remains visible in its opening."""
from hashlib import sha256

import numpy as np
from PIL import Image

from turret_combat import DIRECTIONS, PHASES
from turret_workflow import Package, compose_pose


def _box(box,size):
    if (not isinstance(box,list) or len(box)!=4 or any(type(n) is not int for n in box)
            or not (0<=box[0]<box[2]<=size[0] and 0<=box[1]<box[3]<=size[1])):
        raise ValueError("Indicar una caja de oclusión válida en píxeles del lienzo")
    return tuple(box)


def _poses(package, rule, directions):
    spec = package.spec
    if "poses" not in rule:
        fingerprints = {}
        for direction in directions:
            for phase in PHASES:
                seen = set()
                for frame, pose in enumerate(spec["views"][direction][phase], 1):
                    name = pose["file"]
                    if name not in fingerprints:
                        fingerprints[name] = sha256(package.images[name].tobytes()).digest()
                    ammo = None
                    if pose["loaded"]:
                        angle = pose.get("ammo_angle", DIRECTIONS.index(direction) * 45)
                        ammo = (tuple(pose["socket"]), pose.get("ammo_scale", 1),
                                angle % 360 if spec["projectile"]["rotates"] else 0)
                    key = (fingerprints[name], ammo)
                    if key not in seen:
                        seen.add(key)
                        yield direction, phase, frame, pose
        return
    for entry in rule["poses"]:
        direction, phase, frame = entry["direction"], entry["phase"], entry["frame"]
        if direction not in DIRECTIONS or phase not in PHASES:
            raise ValueError("Vista o fase de oclusión desconocida")
        count = len(spec["views"][direction][phase])
        if type(frame) is not int or not 1 <= frame <= count:
            raise ValueError("Cuadro de oclusión fuera de la fase (el primero es 1)")
        if direction in directions:
            yield direction, phase, frame, spec["views"][direction][phase][frame - 1]


def _fixed_foreground(spec, rule, tracks):
    if rule.get("occluder") == "mechanism":
        if "occluder_track" in rule:
            raise ValueError("Elegí un solo elemento de oclusión")
        return None, None
    if "occluder_track" in rule:
        wall = tracks.get(rule["occluder_track"])
        if not wall or wall["id"] == rule["track"] or len(wall["frames"]) != 1:
            raise ValueError("El marco intermedio debe ser otra pista fija de un cuadro")
        return wall["frames"][0], wall.get("direction")
    if "occluder" in rule or not spec.get("front"):
        raise ValueError("La revisión requiere el primer plano, un marco intermedio o el mecanismo")
    return spec["front"], None


def _inspect_rule(package, rule, tracks):
    spec = package.spec
    track = tracks.get(rule["track"])
    if track is None:
        raise ValueError(f"Pista de oclusión ausente: {rule['track']}")
    foreground, foreground_direction = _fixed_foreground(spec, rule, tracks)
    directions = [d for d in DIRECTIONS if track.get("direction", d) == d and foreground_direction in (None, d)]
    poses = list(_poses(package, rule, directions))
    sampled_frames = track["frames"] if poses else ()
    size = tuple(spec["size"])
    x, y, r, b = _box(rule["box"], size)
    wx, wy, wr, wb = _box(rule.get("window", [0, 0, *size]), size)
    occupied = np.zeros((b-y, r-x), dtype=bool)
    cleared = np.zeros_like(occupied)
    hidden_peak = visible_peak = painted_over = 0
    wrong_example = None
    other = Package(dict(spec, ambient=[a for a in spec["ambient"] if a["id"] != track["id"]]), package.images)
    backgrounds = [Image.new("RGBA", size, color) for color in ("#243037", "#dfd8ca")]

    for index, name in enumerate(sampled_frames):
        raw = np.asarray(package.images[name].getchannel("A"))
        target = raw[y:b, x:r]
        t = index * track["frame_ms"]
        for direction, phase, frame, pose in poses:
            front = np.asarray(package.images[foreground or pose["file"]].getchannel("A"), dtype=np.int16)
            solid = front[y:b, x:r]
            covered = (solid >= 250) & (target >= 96)
            occupied |= covered
            # Either the subject leaves the post, or the head uncovers the same subject.
            cleared |= ((solid >= 250) & (target < 48)) | ((solid <= 8) & (target >= 96))
            hidden_peak = max(hidden_peak, int(covered.sum()))
            window = (front[wy:wb, wx:wr] <= 8) & (raw[wy:wb, wx:wr] > 80)
            full = compose_pose(package, direction, pose, t)
            held = compose_pose(other, direction, pose, t)
            for background in backgrounds:
                a = np.asarray(Image.alpha_composite(background, full).convert("RGB"), dtype=np.int16)
                z = np.asarray(Image.alpha_composite(background, held).convert("RGB"), dtype=np.int16)
                delta = np.abs(a-z).max(axis=2)
                # Antialiased edge pixels may legitimately mix in the part behind them.
                excess = delta[y:b, x:r] > 255 - solid + 1
                collisions = int(np.count_nonzero(covered & excess))
                if collisions and wrong_example is None:
                    ms = (frame - .5) * spec["timing_ms"][phase] / len(spec["views"][direction][phase])
                    wrong_example = dict(ambient_frame=index+1, direction=direction, phase=phase,
                                         frame=frame, phase_ms=ms)
                painted_over = max(painted_over, collisions)
                visible_peak = max(visible_peak, int(np.count_nonzero(window & (delta[wy:wb, wx:wr] > 12))))

    crossed = int(np.count_nonzero(occupied & cleared))
    return dict(id=rule["id"], track=rule["track"], box=list(rule["box"]), sampled_frames=len(sampled_frames),
                sampled_poses=len(poses), crossed_pixels=crossed, hidden_peak=hidden_peak, painted_over=painted_over,
                visible_in_opening=visible_peak, first_failure=wrong_example,
                passed=bool(crossed and hidden_peak and visible_peak and not painted_over))


def review_occlusion(package):
    rules = package.spec.get("occlusion_review")
    if not isinstance(rules, list) or not rules:
        raise ValueError("La revisión requiere zonas declaradas en occlusion_review")
    tracks = {layer["id"]: layer for layer in package.spec["ambient"]}
    observations = [_inspect_rule(package, rule, tracks) for rule in rules]
    return dict(turret=package.spec["id"], passed=all(o["passed"] for o in observations), observations=observations)


def require_authored_occlusion(package):
    if "occlusion_review" not in package.spec:
        return None
    report=review_occlusion(package)
    if not report["passed"]:
        names=", ".join(o["id"] for o in report["observations"] if not o["passed"])
        raise ValueError(f"Revisá el cruce real, el vano y el orden de dibujo en {package.spec['id']}: {names}")
    return report

"""Verify the baked views and measure each named joint in the final layered composition."""
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

from turret_articulation_build import open_rig
from turret_combat import DIRECTIONS, PHASES
from turret_workflow import Package, compose_tower, load_package


def _on_background(image):
    return Image.alpha_composite(Image.new("RGBA", image.size, "#37434c"), image).convert("RGB")


def _changed_pixels(a, b):
    delta = np.abs(np.asarray(a, dtype=np.int16) - np.asarray(b, dtype=np.int16))
    return int(np.count_nonzero(delta.max(axis=2) >= 12))


def _verify_baked_frames(package, model, sequences):
    """Repeated references to the same artwork and physical pose need just one comparison per view."""
    total = 0
    for sector, direction in enumerate(DIRECTIONS):
        verified = set()
        for phase, states in sequences.items():
            poses = package.spec["views"][direction][phase]
            if len(poses) != len(states):
                raise ValueError(f"Cantidad de poses distinta del rig en {package.spec['id']}/{direction}/{phase}")
            for index, (pose, state) in enumerate(zip(poses, states), 1):
                total += 1
                key = (pose["file"], state.signature)
                if key in verified:
                    continue
                if model.paint(state, sector*45).tobytes() != package.images[pose["file"]].tobytes():
                    raise ValueError(f"El PNG difiere del rig en {package.spec['id']}/{direction}/{phase}/{index}")
                verified.add(key)
    return total


def _observation(package, model, mark, trial, scale):
    distance, phase, index, sector, held, live_xy, held_xy = trial
    direction = DIRECTIONS[sector]
    poses = package.spec["views"][direction][phase]
    images = dict(package.images)
    images[poses[index]["file"]] = model.paint(held, sector*45)
    ms = (index+.5) * package.spec["timing_ms"][phase] / len(poses)
    alternate = Package(package.spec, images)
    live = _on_background(compose_tower(package, direction, phase, ms, int(ms)))
    test = _on_background(compose_tower(alternate, direction, phase, ms, int(ms)))
    left, top = np.maximum((0,0), np.floor(np.minimum(live_xy, held_xy)-6)).astype(int)
    right, bottom = np.minimum(live.size, np.ceil(np.maximum(live_xy, held_xy)+7)).astype(int)
    # A mark beyond the canvas cannot supply evidence for this pose.
    if left >= right or top >= bottom:
        native = visible = 0
    else:
        region = (left, top, right, bottom)
        native = _changed_pixels(live.crop(region), test.crop(region))
        size = tuple(max(1, round(n*scale)) for n in live.size)
        sx, sy = size[0]/live.width, size[1]/live.height
        area = (math.floor(left*sx), math.floor(top*sy), math.ceil(right*sx), math.ceil(bottom*sy))
        small = [im.resize(size, Image.Resampling.NEAREST).crop(area) for im in (live, test)]
        visible = _changed_pixels(*small)
    return dict(label=mark["label"], part=mark["part"], direction=direction, phase=phase,
                frame=index+1, local_motion_px=round(distance, 2), visible_pixels_native=native,
                visible_pixels_map=visible)


def _visible(row):
    return row["visible_pixels_map"] > 0 and row["local_motion_px"] >= 1


def _measure_joint(package, model, mark, sequences, scale):
    part, xy = mark["part"], mark["xy"]
    trials = []
    neutral = sequences["ready"][0]
    entry = {"ready": neutral, "prepare": neutral, "release": sequences["prepare"][-1],
             "reload": sequences["release"][-1]}
    for phase in mark.get("phases", PHASES):
        reference = entry[phase] if "phases" in mark else neutral
        for index, state in enumerate(sequences[phase]):
            held = model.hold_joint(state, reference, part)
            if np.allclose(state.matrices[part], held.matrices[part]):
                continue
            for sector in range(len(DIRECTIONS)):
                live_xy = model.screen_point(state, part, xy, sector*45)
                held_xy = model.screen_point(held, part, xy, sector*45)
                distance = math.dist(live_xy, held_xy)
                trials.append((distance, phase, index, sector, held, live_xy, held_xy))
    best = None
    for trial in sorted(trials, key=lambda item: -item[0]):
        if best and trial[0] < 1:
            break
        row = _observation(package, model, mark, trial, scale)
        if _visible(row):
            return row
        if best is None or row["visible_pixels_map"] > best["visible_pixels_map"]:
            best = row
    return best


def review_articulation(directory, game_scale=.4, *, package=None, details=None, crops=None):
    if not math.isfinite(game_scale) or game_scale <= 0:
        raise ValueError("La escala de la inspección debe ser positiva")
    folder = Path(directory).resolve()
    package = package if package is not None else load_package(folder)
    spec = package.spec
    if not spec.get("articulation_recipe"):
        raise ValueError("Esta torreta no declara una receta de articulación")
    rig_file = (folder/spec["articulation_recipe"]).resolve()
    if not rig_file.is_relative_to(folder):
        raise ValueError("La receta de articulación debe estar dentro del paquete")
    rig = json.loads(rig_file.read_text(encoding="utf-8-sig"))
    model = open_rig(spec, folder, rig, rig_file.parent)
    sequences = {phase: [model.state(phase, i) for i in range(rig["phases"][phase]["frames"])]
                 for phase in PHASES}
    count = _verify_baked_frames(package, model, sequences)
    neutral = sequences["ready"][0]
    states = [(phase, i, state) for phase, poses in sequences.items() for i, state in enumerate(poses)]
    fixed, measurements, failures = [], [], []
    for mark in rig.get("witnesses", []):
        part, xy, label = mark["part"], mark["xy"], mark["label"]
        expect = mark.get("expect")
        point = neutral.world(part, xy)
        displacement = max(math.dist(state.world(part, xy), point) for _, _, state in states) * model.scale
        # A bearing can stay fixed even as the piece rotates around that very point.
        if displacement <= .01:
            if expect == "moving":
                failures.append(f"{label}: el punto que debía moverse quedó fijo")
            else:
                fixed.append(label)
            continue
        if expect == "fixed":
            failures.append(f"{label}: el apoyo se desplazó {displacement:.2f} px")
            continue
        if part == "core" and expect is None:
            continue
        row = _measure_joint(package, model, mark, sequences, game_scale)
        if row:
            measurements.append(row)
        if expect == "moving" and not (row and _visible(row)):
            phases = ", ".join(mark.get("phases", PHASES))
            failures.append(f"{label}: falta movimiento propio visible en {phases} a escala {game_scale:g}")
    visible = sorted({row["part"] for row in measurements if row["part"] != "core" and _visible(row)})
    if not visible:
        failures.append("Falta una articulación visible entre la pieza móvil y su soporte")
    result = dict(turret=spec["id"], scale=game_scale, verified_poses=count, fixed_references=fixed,
                  observations=measurements, visible_articulated_parts=visible, failures=failures)
    if details:
        from turret_detail_review import review_details
        result["details"] = review_details(details, crops, package)
        failures.extend(result["details"]["failures"])
    result["passed"] = not failures
    return result


def require_authored_articulation(package, scale):
    if not package.spec.get("articulation_recipe"):
        return
    if package.directory is None:
        raise ValueError("Cargá el paquete articulado con load_package para revisar las piezas originales")
    result = review_articulation(package.directory, scale, package=package)
    if not result["passed"]:
        raise ValueError(f"Revisá la articulación de {package.spec['id']}: " + " / ".join(result["failures"]))

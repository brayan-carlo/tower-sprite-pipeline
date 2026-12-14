"""Check named ambient details against native pixels in the two decoded demo GIFs."""
import json
import math
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageOps


DEFAULT_MIN_PIXELS = 2
DEFAULT_MIN_DELTA = 8


def validate_ambient_review(spec):
    if "ambient_review" not in spec:
        return
    observations = spec["ambient_review"]
    if not isinstance(observations, list) or not observations:
        raise ValueError("ambient_review debe ser una lista no vacía")
    width, height = spec["size"]
    tracks = {layer["id"] for layer in spec["ambient"]}
    seen = set()
    for index, detail in enumerate(observations):
        field = f"ambient_review[{index}]"
        if not isinstance(detail, dict):
            raise ValueError(f"{field} debe ser un objeto")
        name, track = detail.get("id"), detail.get("track")
        if not isinstance(name, str) or not name.strip() or name in seen:
            raise ValueError(f"{field}.id debe identificar un detalle único")
        seen.add(name)
        if not isinstance(track, str) or track not in tracks:
            raise ValueError(f"{field}.track no corresponde a una pista de ambient")
        for region in ("moving", "anchor"):
            box = detail.get(region)
            if not isinstance(box, list) or len(box) != 4 or any(type(n) is not int for n in box):
                raise ValueError(f"{field}.{region} requiere cuatro enteros")
            x0, y0, x1, y1 = box
            if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
                raise ValueError(f"{field}.{region} debe ser una caja no vacía dentro del lienzo")
        min_pixels = detail.get("min_pixels", DEFAULT_MIN_PIXELS)
        min_delta = detail.get("min_delta", DEFAULT_MIN_DELTA)
        if type(min_pixels) is not int or min_pixels < 1:
            raise ValueError(f"{field}.min_pixels debe ser un entero positivo")
        if type(min_delta) is not int or not 1 <= min_delta <= 255:
            raise ValueError(f"{field}.min_delta debe ser un entero entre 1 y 255")


def _delta(a, b):
    red, green, blue = ImageChops.difference(a, b).split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def _changed(a, b):
    return _delta(a, b).point([0] + [255] * 255)


def _local_box(box, origin):
    x, y = origin
    return box[0]-x, box[1]-y, box[2]-x, box[3]-y


def _retained_pixels(native_size, display_size, window):
    # Downscaling can omit native pixels; never count a neighbouring sample
    # twice as evidence. Use Pillow's own nearest-neighbour grid in both axes.
    axes = []
    for n, d in zip(native_size, display_size):
        indexes = Image.new("I", (n, 1))
        indexes.putdata(range(n))
        shown = indexes.resize((d, 1), Image.Resampling.NEAREST)
        restored = shown.resize((n, 1), Image.Resampling.NEAREST)
        axes.append([i == restored.getpixel((i, 0)) for i in range(n)])
    x0, y0, x1, y1 = window
    mask = bytes(255 if x and y else 0 for y in axes[1][y0:y1] for x in axes[0][x0:x1])
    return Image.frombytes("L", (x1-x0, y1-y0), mask)


def _field(package, trace, display_size, enemy):
    from turret_demo import clearing

    w, h = package.spec["size"]
    x, y = trace["tower_origin_on_canvas"]
    scale = trace["combat_display_scale"]
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("Escala de combate inválida")
    if "combat_canvas_size" in trace:
        size = tuple(trace["combat_canvas_size"])
    elif scale >= 1:
        size = tuple(round(n/scale) for n in display_size)
    else:
        # Legacy traces omit the native canvas. With a reduced GIF more than
        # one integer size can round to the same display dimensions.
        gx, gy = package.spec["ground"]
        right = math.ceil(max(0, max(w*.76, 16) + enemy.width/2 - (w-gx)) + w*.08)
        bottom = math.ceil(max(0, max(h*.43, 12) - (h-gy)) + h*.10)
        size = (x+w+right, y+h+bottom)
    if (len(size) != 2 or any(type(n) is not int or n <= 0 for n in size)
            or tuple(max(1, round(n*scale)) for n in size) != display_size
            or not (0 <= x <= size[0]-w and 0 <= y <= size[1]-h)):
        raise ValueError("El lienzo de combate no coincide con el GIF y el recorrido")
    ground = package.spec.get("demo_ground")
    background = ImageOps.fit(package.images[ground], size, Image.Resampling.LANCZOS) if ground else clearing(size)
    return size, background.crop((x, y, x+w, y+h))


def _unoccluded(package, row, enemy, bounds, sampled):
    from turret_workflow import paint_ammo

    # Ignore all enemy/flight footprints, even when they pass behind the
    # tower. The trace serializes positions at 0.001 px; allow a rounding tie.
    usable = sampled.copy()
    draw = ImageDraw.Draw(usable)
    x, y = row["target"]
    left = round(x - enemy.width/2)
    top = round(y - enemy.height + 1)
    blocked = [(left, top, left+enemy.width, top+enemy.height)]
    for flight in row["flight"]:
        projectiles = Image.new("RGBA", package.spec["size"])
        paint_ammo(projectiles, package, flight["position"], flight["angle"], flight["scale"])
        flight_box = projectiles.getchannel("A").getbbox()
        if flight_box:
            blocked.append(flight_box)
    for box in blocked:
        x0, y0, x1, y1 = _local_box(box, bounds[:2])
        draw.rectangle((x0-1, y0-1, x1, y1), fill=0)
    return usable


@dataclass
class _Frame:
    index: int
    row: dict
    predicted: Image.Image
    decoded: Image.Image
    visible: Image.Image


class _Clip:
    def __init__(self, package, field, palette, bounds, combat):
        self.package = package
        self.field = field
        self.palette = palette
        self.bounds = bounds
        self.combat = combat
        self.fixed = {}

    def render(self, row, held=None):
        from turret_workflow import Package, compose_tower, paint_front

        package = self.package
        if held:
            if held not in self.fixed:
                track, path = held
                layers = [dict(layer, frames=[path]) if layer["id"] == track else layer
                          for layer in package.spec["ambient"]]
                self.fixed[held] = Package(dict(package.spec, ambient=layers), package.images)
            package = self.fixed[held]
        t = row["time_ms"]
        tower = compose_tower(package, row["direction"], row["phase"], row["phase_ms"], t,
                              include_front=not self.combat)
        image = self.field.copy()
        image.alpha_composite(tower)
        if self.combat:
            paint_front(image, package, t, direction=row["direction"])
        return image.crop(self.bounds).convert("RGB").quantize(
            palette=self.palette, dither=Image.Dither.NONE).convert("RGB")

    def masks(self, layer, a, b, usable, decoded_change, matched):
        paths = layer["frames"]
        old, new = [paths[f.row["time_ms"] // layer["frame_ms"] % len(paths)] for f in (a, b)]
        if old == new:
            context_change = _changed(a.predicted, b.predicted)
        else:
            # With either pose held fixed, a changed pixel belongs to the
            # surroundings. Exclude it from both the moving edge and the knot.
            hold_old = self.render(b.row, (layer["id"], old))
            hold_new = self.render(a.row, (layer["id"], new))
            context_change = ImageChops.lighter(_changed(a.predicted, hold_old),
                                                _changed(b.predicted, hold_new))
        comparable = ImageChops.subtract(usable, context_change)
        expected = ImageChops.darker(comparable, _delta(a.predicted, b.predicted))
        witnessed = ImageChops.darker(expected, matched)
        anchor_change = ImageChops.darker(comparable, decoded_change)
        return comparable, expected, witnessed, anchor_change


def _metrics(min_pixels, min_delta):
    return {"expected_transitions": 0, "observed_transitions": 0, "missed_transitions": 0,
            "non_release_transitions": 0, "moving_pixels_peak": 0, "expected_pixels_total": 0,
            "moving_pixels_total": 0, "anchor_comparable_pairs": 0, "anchor_pixels_peak": 0,
            "min_pixels": min_pixels, "min_delta": min_delta, "perceptible_transitions": 0,
            "perceptible_non_release_transitions": 0, "missed_perceptible_transitions": 0,
            "perceptible_pixels_peak": 0, "peak_delta": 0, "phase_transitions": {}, "examples": {}}


def _measure(metrics, areas, masks, a, b):
    moving, anchor = areas
    comparable, expected, witnessed, anchor_change = masks
    projected_hist = expected.crop(moving).histogram()
    actual = witnessed.crop(moving)
    actual_hist = actual.histogram()
    expected_n, moving_n = sum(projected_hist[1:]), sum(actual_hist[1:])
    minimum = metrics["min_pixels"]
    expected_strong = sum(projected_hist[metrics["min_delta"]:])
    strong = sum(actual_hist[metrics["min_delta"]:])
    peak_delta = actual.getextrema()[1]
    anchor_n = anchor_change.crop(anchor).histogram()[255]
    metrics["anchor_comparable_pairs"] += bool(comparable.crop(anchor).getbbox())
    metrics["expected_transitions"] += expected_n > 0
    metrics["observed_transitions"] += moving_n > 0
    metrics["missed_transitions"] += expected_n > 0 and not moving_n
    metrics["expected_pixels_total"] += expected_n
    metrics["moving_pixels_total"] += moving_n
    metrics["moving_pixels_peak"] = max(metrics["moving_pixels_peak"], moving_n)
    metrics["anchor_pixels_peak"] = max(metrics["anchor_pixels_peak"], anchor_n)
    metrics["peak_delta"] = max(metrics["peak_delta"], peak_delta)
    metrics["perceptible_pixels_peak"] = max(metrics["perceptible_pixels_peak"], strong)
    metrics["perceptible_transitions"] += strong >= minimum
    metrics["missed_perceptible_transitions"] += expected_strong >= minimum > strong
    if moving_n:
        phase = b.row["phase"]
        phases = metrics["phase_transitions"]
        phases[phase] = phases.get(phase, 0) + 1
        if "release" not in (a.row["phase"], phase):
            metrics["non_release_transitions"] += 1
            metrics["perceptible_non_release_transitions"] += strong >= minimum
    findings = ["anchor_changed"] if anchor_n else []
    if strong >= minimum:
        findings.append("perceptible_movement")
    elif expected_n and (not moving_n or expected_strong >= minimum):
        findings.append("missing_movement")
    elif moving_n:
        findings.append("small_movement")
    for kind in findings:
        key = (kind, b.row["phase"])
        if key in metrics["examples"]:
            continue
        example = {"from_frame": a.index+1, "to_frame": b.index+1, "from_ms": a.row["time_ms"],
                   "to_ms": b.row["time_ms"], "from_phase": a.row["phase"], "phase": b.row["phase"],
                   "direction": b.row["direction"], "moving_pixels": moving_n, "anchor_pixels": anchor_n,
                   "expected_pixels": expected_n, "perceptible_pixels": strong, "peak_delta": peak_delta,
                   "finding": kind}
        metrics["examples"][key] = example


def _finish(metrics, combat):
    metrics["examples"] = list(metrics["examples"].values())

    def first_pair(finding):
        pair = next((e for e in metrics["examples"] if e["finding"] == finding), None)
        return f" Primer caso entre los cuadros {pair['from_frame']} y {pair['to_frame']}." if pair else ""

    reasons = []
    if not metrics["expected_transitions"]:
        reasons.append("Sin movimiento visible atribuible a la pista dentro de moving.")
    elif metrics["perceptible_transitions"] < 2:
        reasons.append(f"Menos de dos transiciones con {metrics['min_pixels']} píxeles "
                       f"y una diferencia RGB de {metrics['min_delta']} o más en moving.")
    if metrics["missed_transitions"] or metrics["missed_perceptible_transitions"]:
        reasons.append("Hay transiciones visibles de la pista que faltan en el GIF." + first_pair("missing_movement"))
    if combat and metrics["perceptible_non_release_transitions"] < 2:
        reasons.append("Faltan dos transiciones perceptibles fuera de la suelta en combate.")
    if not metrics["anchor_comparable_pairs"]:
        reasons.append("Sin muestras visibles comparables del anclaje.")
    if metrics["anchor_pixels_peak"]:
        reasons.append("El anclaje cambia en píxeles libres de movimiento ajeno." + first_pair("anchor_changed"))
    metrics["reasons"] = reasons
    metrics["passed"] = not reasons


def _audit_gif(package, path, rows, combat, native_size, origin, field, enemy, observations):
    boxes = [detail[key] for detail in observations for key in ("moving", "anchor")]
    bounds = (min(b[0] for b in boxes), min(b[1] for b in boxes),
              max(b[2] for b in boxes), max(b[3] for b in boxes))
    window = _local_box(bounds, (-origin[0], -origin[1]))
    groups = {}
    for detail in observations:
        areas = tuple(_local_box(detail[key], bounds[:2]) for key in ("moving", "anchor"))
        groups.setdefault(detail["track"], []).append((areas, detail[path.stem]))
    layers = {layer["id"]: layer for layer in package.spec["ambient"]}
    with Image.open(path) as gif:
        if gif.format != "GIF" or gif.mode != "P" or not gif.getpalette():
            raise ValueError(f"GIF sin paleta de la demo en {path}")
        loop = gif.info.get("loop")
        palette = Image.new("P", (1, 1))
        palette.putpalette(gif.getpalette())
        clip = _Clip(package, field, palette, bounds, combat)
        sampled = _retained_pixels(native_size, gif.size, window)
        old = None
        for index, row in enumerate(rows):
            try:
                gif.seek(index)
            except EOFError as error:
                raise ValueError(f"Faltan cuadros en {path.name} frente al recorrido") from error
            if gif.info.get("duration") != row["gif_duration_ms"]:
                raise ValueError(f"Duración incompatible en {path.name}, cuadro {index+1}")
            if (index == 0 and row["time_ms"] != 0) or (old and row["time_ms"] <= old.row["time_ms"]):
                raise ValueError(f"Reloj inválido en {path.name}, cuadro {index+1}")
            decoded = gif.convert("RGB").resize(native_size, Image.Resampling.NEAREST).crop(window)
            visible = _unoccluded(package, row, enemy, bounds, sampled) if combat else sampled
            new = _Frame(index, row, clip.render(row), decoded, visible)
            if old:
                usable = ImageChops.darker(old.visible, new.visible)
                decoded_change = _changed(old.decoded, new.decoded)
                mismatch = ImageChops.lighter(_changed(old.predicted, old.decoded),
                                              _changed(new.predicted, new.decoded))
                matched = ImageChops.subtract(decoded_change, mismatch)
                for name, details in groups.items():
                    masks = clip.masks(layers[name], old, new, usable, decoded_change, matched)
                    for areas, metrics in details:
                        _measure(metrics, areas, masks, old, new)
            old = new
        try:
            gif.seek(len(rows))
        except EOFError:
            pass
        else:
            raise ValueError(f"Sobran cuadros en {path.name} frente al recorrido")
    for detail in observations:
        clip_metrics = detail[path.stem]
        _finish(clip_metrics, combat)
        if loop != 0:
            clip_metrics["reasons"].append(f"{path.name} requiere reproducción continua (loop=0).")
            clip_metrics["passed"] = False


def review_ambient(package, directory):
    """Return per-detail evidence; frame numbers are 1-based and boxes are native/exclusive."""
    from turret_demo import enemy_sprite

    spec = package.spec
    report = {"schema": "tower_turret_ambient_review_v1", "turret": spec["id"],
              "frame_number_base": 1, "passed": False, "reasons": [], "observations": []}
    if "ambient_review" not in spec or spec["ambient_review"] == []:
        report["reasons"].append("La receta no declara observaciones en ambient_review.")
        return report
    validate_ambient_review(spec)
    directory = Path(directory)
    trace = json.loads((directory / "recorrido.json").read_text(encoding="utf-8"))
    if trace.get("schema") != "tower_turret_demo_v1" or trace.get("turret") != spec["id"]:
        raise ValueError("El recorrido no corresponde a la demo de esta torreta")
    step, length = trace["idle_frame_ms"], trace["idle_duration_ms"]
    if not trace["frames"] or step <= 0 or length <= 0:
        raise ValueError("La demo no contiene cuadros de reposo y combate válidos")
    idle = [{"time_ms": t, "gif_duration_ms": step, "direction": spec["initial_direction"],
             "phase": "ready", "phase_ms": t} for t in range(0, length, step)]
    enemy = enemy_sprite(package)
    with Image.open(directory / "combate.gif") as gif:
        combat_size, field = _field(package, trace, gif.size, enemy)
    details = []
    for item in spec["ambient_review"]:
        min_pixels = item.get("min_pixels", DEFAULT_MIN_PIXELS)
        min_delta = item.get("min_delta", DEFAULT_MIN_DELTA)
        details.append(dict(item, min_pixels=min_pixels, min_delta=min_delta,
                            reposo=_metrics(min_pixels, min_delta), combate=_metrics(min_pixels, min_delta)))
    _audit_gif(package, directory / "reposo.gif", idle, False, tuple(spec["size"]), (0, 0),
               field, enemy, details)
    _audit_gif(package, directory / "combate.gif", trace["frames"], True, combat_size,
               trace["tower_origin_on_canvas"], field, enemy, details)
    for detail in details:
        detail["passed"] = detail["reposo"]["passed"] and detail["combate"]["passed"]
        for name in ("reposo", "combate"):
            report["reasons"].extend(f"{detail['id']} ({name}) — {r}" for r in detail[name]["reasons"])
    report["observations"] = details
    report["passed"] = all(detail["passed"] for detail in details)
    return report

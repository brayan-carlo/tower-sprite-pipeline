"""Review whether each animated scene layer survives composition and GIF encoding."""

import argparse
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PIL import Image

from background_export import _composite_atop, _FaunaVisibility, _read_png, load_scene


@dataclass(frozen=True)
class Patch:
    image: Image.Image
    box: tuple[int, int, int, int]
    blend: str


@dataclass
class LayerMotion:
    rgba_pixel_transitions: int = 0
    counterfactual_pixel_transitions: int = 0
    expected_exclusive_pixel_transitions: int = 0
    expected_shared_pixel_transitions: int = 0
    decoded_exclusive_pixel_transitions: int = 0
    decoded_shared_pixel_transitions: int = 0
    decoded_exclusive_peak_channel_delta: int = 0
    seam: dict = field(default_factory=lambda: {
        "expected_exclusive_pixels": 0, "expected_shared_pixels": 0,
        "decoded_exclusive_pixels": 0, "decoded_shared_pixels": 0,
    })

    peak: dict = field(default_factory=lambda: {"pixels": 0, "rgb_sum": 0})
    closure: dict = field(default_factory=lambda: {"pixels": 0, "rgb_sum": 0})

    def accumulate(self, mask, owners, decoded, delta, seam, transition):
        area = mask & decoded
        sample = {"pixels": int(area.sum()), "rgb_sum": int(delta[area].sum())}
        if seam:
            self.closure = sample
        else:
            for key, value in sample.items():
                if value > self.peak[key]:
                    self.peak[key] = value
                    self.peak[key + "_transition"] = transition
        exclusive = mask & (owners == 1)
        shared = mask & (owners > 1)
        decoded_exclusive = exclusive & decoded
        counts = {
            "expected_exclusive_pixels": int(exclusive.sum()),
            "expected_shared_pixels": int(shared.sum()),
            "decoded_exclusive_pixels": int(decoded_exclusive.sum()),
            "decoded_shared_pixels": int((shared & decoded).sum()),
        }
        self.expected_exclusive_pixel_transitions += counts["expected_exclusive_pixels"]
        self.expected_shared_pixel_transitions += counts["expected_shared_pixels"]
        self.decoded_exclusive_pixel_transitions += counts["decoded_exclusive_pixels"]
        self.decoded_shared_pixel_transitions += counts["decoded_shared_pixels"]
        self.decoded_exclusive_peak_channel_delta = max(
            self.decoded_exclusive_peak_channel_delta, int(delta[decoded_exclusive].max(initial=0)))
        if seam:
            self.seam = counts

    def result(self, playback, frames):
        if playback == "static":
            status = "static_timeline_changed" if self.rgba_pixel_transitions else "static"
        elif self.decoded_exclusive_pixel_transitions:
            status = "visible"
        elif self.decoded_shared_pixel_transitions:
            status = "shared_only"
        elif self.expected_exclusive_pixel_transitions or self.expected_shared_pixel_transitions:
            status = "lost_in_gif"
        elif self.counterfactual_pixel_transitions:
            status = "cancelled_in_composite"
        elif self.rgba_pixel_transitions:
            status = "not_visible_in_composite"
        else:
            status = "no_rgba_motion_in_canvas"
        result = {"status": status, **asdict(self)}
        peak, closure = result.pop("peak"), result.pop("closure")
        if playback == "loop":
            ratios = {k: closure[k] / peak[k] if peak[k] else None for k in closure}
            warning = any(closure[k] > 1.5 * peak[k] for k in closure)
            result["continuity"] = dict(
                peak_internal=peak, closure=closure, transition=[frames - 1, 0],
                ratios=ratios, advisory_threshold=1.5,
                status="review" if warning else "periodic" if peak["pixels"] else "inactive")
        return result


def _intersection(a, b):
    box = (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))
    return box if box[0] < box[2] and box[1] < box[3] else None


def _union(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _window(array, box):
    return array[box[1]:box[3], box[0]:box[2]]


def _snapshot(layers, index, canvas, previous):
    result = {}
    for layer in layers:
        placement = layer.frames[index]
        if placement is None:
            continue
        key = (placement, layer.blend)
        if key in result:
            continue
        if key in previous:
            result[key] = previous[key]
            continue
        image = _read_png(placement.image)
        extent = image.getchannel("A").getbbox()
        if extent is None:
            result[key] = None
            continue
        x, y = placement.position
        box = _intersection((extent[0] + x, extent[1] + y, extent[2] + x, extent[3] + y), canvas)
        result[key] = None if box is None else Patch(
            image.crop((box[0] - x, box[1] - y, box[2] - x, box[3] - y)), box, layer.blend)
    return result, tuple(result.get((layer.frames[index], layer.blend)) for layer in layers)


def _paint_patch(destination, patch, box, *, raw=False):
    if patch is None:
        return
    clipped = _intersection(patch.box, box)
    if clipped is None:
        return
    image = patch.image
    if clipped != patch.box:
        left, top = patch.box[:2]
        image = image.crop((clipped[0] - left, clipped[1] - top, clipped[2] - left, clipped[3] - top))
    offset = (clipped[0] - box[0], clipped[1] - box[1])
    if raw:
        destination.paste(image, offset)
    elif patch.blend == "source-atop":
        _composite_atop(destination, image, offset)
    else:
        destination.alpha_composite(image, offset)


def _render(scene, snapshot, box, replacement_index=-1, replacement=None):
    result = scene.background.crop(box)
    for index, patch in enumerate(snapshot):
        _paint_patch(result, replacement if index == replacement_index else patch, box)
    if scene.needs_matte:
        matte = Image.new("RGBA", result.size, (0, 0, 0, 255))
        matte.alpha_composite(result)
        result = matte
    return np.asarray(result.convert("RGB"))


def _raw_pixel_changes(before, after, box):
    size = (box[2] - box[0], box[3] - box[1])
    samples = []
    for patch in (before, after):
        view = Image.new("RGBA", size)
        _paint_patch(view, patch, box, raw=True)
        samples.append(np.asarray(view))
    first, last = samples
    changed = np.any(first != last, axis=-1) & ((first[..., 3] > 0) | (last[..., 3] > 0))
    return int(changed.sum())


def _step(scene, before, after, layer_evidence, unexpected_union, *, seam, transition):
    before_patches, before_source, before_gif, before_fauna = before
    after_patches, after_source, after_gif, after_fauna = after
    source_changed = np.any(before_source != after_source, axis=2)
    gif_delta = np.max(np.maximum(after_gif, before_gif) - np.minimum(after_gif, before_gif), axis=2)
    gif_changed = gif_delta > 0
    unexpected = gif_changed & ~source_changed
    unexpected_union |= unexpected
    owners = np.zeros(source_changed.shape, dtype=np.uint32)
    candidates = []
    for index, (old, new) in enumerate(zip(before_patches, after_patches, strict=True)):
        if old is new:
            continue
        box = _union(old.box if old is not None else None, new.box if new is not None else None)
        raw = _raw_pixel_changes(old, new, box)
        if not raw:
            continue
        evidence = layer_evidence[index]
        evidence.rgba_pixel_transitions += raw
        # Change only this layer, first in the old context and then in the new context.
        old_context = _render(scene, before_patches, box, index, new)
        new_context = _render(scene, after_patches, box, index, old)
        impact = (np.any(old_context != _window(before_source, box), axis=2) |
                  np.any(new_context != _window(after_source, box), axis=2))
        evidence.counterfactual_pixel_transitions += int(impact.sum())
        impact &= _window(source_changed, box)
        if impact.any():
            _window(owners, box)[:] += impact
            candidates.append((index, box, impact))

    for index, box, impact in candidates:
        decoded = _window(gif_changed, box)
        if before_fauna is not None and scene.layers[index].fauna:
            # An arrival or departure needs evidence at one endpoint. Movement
            # in the ambient control alone must never count as animal motion.
            visible = np.zeros_like(impact)
            for masks in (before_fauna, after_fauna):
                mask = masks.get(scene.layers[index].identifier)
                if mask is not None:
                    visible |= np.asarray(mask.crop(box))
            decoded = decoded & visible
        layer_evidence[index].accumulate(impact, _window(owners, box), decoded, _window(gif_delta, box), seam, transition)
    return {"expected_changed_pixels": int(source_changed.sum()),
            "decoded_changed_pixels": int(gif_changed.sum()), "unexpected_changed_pixels": int(unexpected.sum())}


def _gif_metadata(gif, scene):
    return {"size": list(gif.size), "frames": gif.n_frames, "loop": gif.info.get("loop"),
            "compatible": gif.size == scene.background.size and gif.n_frames == scene.frames}


def _file_hash(path):
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(256 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _review_variant(path, scene, specs, *, include_fauna, control=None):
    selected = [(spec, layer) for spec, layer in zip(specs, scene.layers, strict=True)
                if include_fauna or not layer.fauna]
    layers = tuple(layer for _, layer in selected)
    canvas = (0, 0, *scene.background.size)
    evidence = [LayerMotion() for _ in layers]
    unexpected_union = np.zeros(scene.background.size[::-1], dtype=bool)
    maximum = dict(expected_changed_pixels=0, decoded_changed_pixels=0, unexpected_changed_pixels=0)
    first = previous = None
    cache = {}
    total_unexpected = transparent_pixels = 0
    durations = []
    comparison = _FaunaVisibility(scene) if control else None
    with Image.open(path) as gif, (Image.open(control) if control else nullcontext()) as ambient:
        metadata = _gif_metadata(gif, scene)
        if not metadata["compatible"]:
            return {"status": "failed", "metadata": metadata, "layers": {}}, None
        for index in range(scene.frames):
            gif.seek(index)
            durations.append(gif.info.get("duration"))
            rgba = gif.convert("RGBA")
            transparent_pixels += rgba.size[0] * rgba.size[1] - rgba.getchannel("A").histogram()[255]
            cache, patches = _snapshot(layers, index, canvas, cache)
            source = _render(scene, patches, canvas)
            observed = rgba.convert("RGB")
            visible = None
            if comparison:
                ambient.seek(index)
                terrain = tuple(None if layer.fauna else patch for layer, patch in zip(layers, patches, strict=True))
                base = Image.fromarray(_render(scene, terrain, canvas))
                visible = comparison.measure(index, base, ambient.convert("RGB"), Image.fromarray(source), observed)
            current = (patches, source, np.asarray(observed), visible)
            if first is None:
                first = current
            else:
                counts = _step(scene, previous, current, evidence, unexpected_union, seam=False, transition=[index - 1, index])
                maximum = {kind: max(count, maximum[kind]) for kind, count in counts.items()}
                total_unexpected += counts["unexpected_changed_pixels"]
            previous = current

    seam = _step(scene, previous, first, evidence, unexpected_union, seam=True, transition=[scene.frames - 1, 0])
    total_unexpected += seam["unexpected_changed_pixels"]
    duration_mismatches = [{"frame": i, "duration_ms": actual} for i, actual in enumerate(durations)
                           if actual != scene.frame_ms]
    layer_reports = {spec["id"]: motion.result(spec.get("playback", "loop"), scene.frames)
                     for (spec, _), motion in zip(selected, evidence, strict=True)}
    statuses = {report["status"] for report in layer_reports.values()}
    failure = (metadata["loop"] != 0 or total_unexpected or transparent_pixels or duration_mismatches
               or statuses - {"visible", "static", "shared_only"})
    status = "failed" if failure else ("review" if "shared_only" in statuses else "passed")
    return {"status": status, "metadata": metadata,
            "duration_mismatches": duration_mismatches,
            "decoded_cycle_duration_ms": sum(durations) if None not in durations else None,
            "nonopaque_pixel_frames": transparent_pixels,
            "unexpected_changed_pixels": int(unexpected_union.sum()),
            "unexpected_changed_pixel_transitions": total_unexpected,
            "max_internal_step": maximum, "seam": seam,
            "layers": layer_reports}, comparison.result() if comparison else None


def _protected_check(path, mask):
    union = np.zeros_like(mask)
    first_hit = None
    with Image.open(path) as gif:
        first = previous = np.asarray(gif.convert("RGB"))
        for index in range(1, gif.n_frames + 1):
            if index < gif.n_frames:
                gif.seek(index)
                current = np.asarray(gif.convert("RGB"))
            else:
                current = first
            affected = mask & np.any(previous != current, axis=2)
            if first_hit is None and affected.any():
                first_hit = [index - 1, index % gif.n_frames]
            union |= affected
            previous = current
    return dict(pixels=int(union.sum()), first_transition=first_hit,
                bbox=Image.fromarray(union).getbbox(), closure_pixels=int(affected.sum()))


def review_scene(package, protected_mask=None):
    """Return attribution counts per pixel and transition, including the last-to-first step."""
    root = Path(package)
    scene = load_scene(root)
    manifest_bytes = (root / "escena.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    specs = sorted(manifest["layers"], key=lambda layer: layer["order"])
    ambient = root / "ambiente.gif"
    variants = {}
    variants[ambient.name], comparison = _review_variant(ambient, scene, specs, include_fauna=False)
    variants[ambient.name]["gif_sha256"] = _file_hash(ambient)
    if any(layer.fauna for layer in scene.layers):
        fauna = root / f"ambiente-con-{scene.fauna_variant}.gif"
        control = ambient if variants[ambient.name]["metadata"]["compatible"] else None
        variants[fauna.name], comparison = _review_variant(fauna, scene, specs, include_fauna=True, control=control)
        variants[fauna.name]["gif_sha256"] = _file_hash(fauna)
        if comparison and comparison["lost_visible_fauna"]:
            variants[fauna.name]["status"] = "failed"
            for identifier in comparison["lost_tracks"]:
                variants[fauna.name]["layers"][identifier]["status"] = "lost_in_gif"
    statuses = {result["status"] for result in variants.values()}
    if comparison and comparison["unexpected_different_pixel_frames"]:
        statuses.add("failed")
    status = "failed" if "failed" in statuses else ("review" if "review" in statuses else "passed")
    report = {"status": status, "manifest_sha256": sha256(manifest_bytes).hexdigest(),
            "size": list(scene.background.size), "frames": scene.frames,
            "frame_ms": scene.frame_ms, "expected_cycle_duration_ms": scene.frames * scene.frame_ms,
            "variants": variants, "fauna_variant_comparison": comparison}
    if scene.events:
        from background_event_review import review_encounter_gif
        life = root / "ambiente-con-vida.gif"
        report["encounters"] = review_encounter_gif(scene, ambient, life)
        if life.is_file():
            report["encounters"]["gif_sha256"] = _file_hash(life)
        if report["encounters"]["status"] == "failed":
            report["status"] = "failed"
    if protected_mask is not None:
        with Image.open(protected_mask) as source:
            if (source.format != "PNG" or source.mode != "L" or source.size != scene.background.size
                    or source.n_frames != 1 or set(np.unique(np.asarray(source))) - {0, 255}):
                raise ValueError("Expected a binary L PNG at native resolution")
            mask = np.asarray(source) == 255
        report["protected_mask_sha256"] = _file_hash(Path(protected_mask))
        targets = dict(variants)
        if scene.events and life.is_file():
            targets[life.name] = report["encounters"]
        for name, entry in targets.items():
            if entry.get("metadata", {}).get("compatible", True):
                entry["protected"] = _protected_check(root / name, mask)
                if entry["protected"]["pixels"]:
                    entry["status"] = report["status"] = "failed"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Pixel-transition counts include the last-to-first step. Shared evidence is marked for review. "
        "Confirmed motion or timing failures return exit status 1."))
    parser.add_argument("package", type=Path)
    parser.add_argument("--output", type=Path, help="write the JSON report to this file instead of stdout")
    parser.add_argument("--protected-mask", type=Path, help="Binary L PNG, protected pixels white")
    arguments = parser.parse_args()
    try:
        report = review_scene(arguments.package, arguments.protected_mask)
        rendered = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        if arguments.output:
            arguments.output.write_text(rendered, encoding="utf-8")
        else:
            print(rendered, end="")
    except (OSError, TypeError, ValueError, KeyError) as error:
        parser.exit(2, f"Motion review failed: {error}\n")
    return 1 if report["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())

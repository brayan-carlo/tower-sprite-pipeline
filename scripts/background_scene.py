"""Publish a portable, approved living background and its previews."""
import argparse
import ctypes
import hashlib
from io import BytesIO
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

from background_effects import render_layer
from background_events import pack_events
from background_environment import apply_environment_wind, wind_at_rest
from background_export import export_gifs
from background_isolation import verify_isolation, verify_recipe
from background_scenery import Scenery, read_recipe_png
from sheet_workflow_state import sha_file
from sheet_video import resolve_ffmpeg


def available_memory():
    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
                (name, ctypes.c_uint64) for name in
                ("total_phys", "free_phys", "total_page", "free_page", "total_virtual", "free_virtual", "extended")]
        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.free_phys
    elif "SC_AVPHYS_PAGES" in os.sysconf_names:
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    return None


def preflight(size, directory):
    width, height = size
    if max(size) > 65535:
        raise ValueError("Canvas exceeds GIF dimensions")
    pixels = width * height
    # Decoded checks retain RGB snapshots and masks for both variants simultaneously.
    available = available_memory()
    if available is not None and available < 64 * pixels:
        raise ValueError("Insufficient available memory for full-resolution GIF review")
    if shutil.disk_usage(directory).free < 8 * pixels:
        raise ValueError("Insufficient free space for background staging")
    resolve_ffmpeg(None)


def validate_layers(recipe, fauna_requested):
    layers = recipe.get("layers")
    if not isinstance(layers, list) or not layers:
        raise ValueError("An approved recipe must name the visible layers")
    identifiers = set()
    for layer in layers:
        identifier = layer["id"]
        if not isinstance(identifier, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", identifier):
            raise ValueError("Invalid layer id")
        if identifier in identifiers:
            raise ValueError("Duplicate layer id")
        identifiers.add(identifier)
        if layer["kind"] not in ("water", "wind", "fire", "fauna", "scenery"):
            raise ValueError("Unsupported effect")
        if layer["kind"] == "scenery":
            plane = layer.get("plane")
            if plane not in ("terrain", "foreground"):
                raise ValueError("Set the scenery plane to terrain or foreground")
            if plane == "foreground" and type(layer.get("ground_y")) is not int:
                raise ValueError("A foreground cutout needs its ground_y at the foot of the object")
            if plane == "terrain" and "ground_y" in layer:
                raise ValueError("Use the foreground plane for scenery with a ground_y")
        elif "plane" in layer or "ground_y" in layer:
            raise ValueError("Place isolated scenery on the foreground plane")
        if layer["kind"] == "fauna" and not fauna_requested:
            raise ValueError("Adding fauna requires an explicit request")
    return apply_environment_wind(recipe, layers)


def _render(base, layer, index, frames, recipe_dir, part):
    if part is not None:
        return part.frame(index, frames)
    return render_layer(base, layer, index, frames, recipe_dir)


def check_package_space(base, surface, layers, frames, recipe_dir, package, scenery=None, has_encounters=False):
    free = shutil.disk_usage(package).free
    pixels = base.width * base.height
    variants = 1 + int(any(layer["kind"] == "fauna" for layer in layers)) + int(has_encounters)
    if free > 8 * pixels * frames * (len(layers) + variants):
        return
    # Sample compressed patches only when available space could constrain the run.
    # The base is already staged. Include initial full-canvas GIF frames and changes.
    estimate = (package / "fondo.png").stat().st_size * variants
    samples = sorted({min(frames - 1, frames * i // 8) for i in (1, 3, 5, 7)})
    for layer in layers:
        sizes = []
        part = scenery.get(layer["id"]) if scenery else None
        static = wind_at_rest(layer) or (part is not None and part.is_static)
        for index in ([0] if static else samples):
            patch = _render(base if layer["kind"] == "fauna" else surface, layer, index, frames, recipe_dir, part)
            stream = BytesIO()
            if patch is not None:
                patch[0].save(stream, format="PNG", compress_level=3)
            sizes.append(stream.tell())
        estimate += (1 if static else frames) * sum(sizes) / len(sizes) * (1 + 0.35 * variants)
    if free < estimate:
        raise ValueError(f"Estimated package requires {int(estimate)} additional bytes; {free} available")


def pack_layer(base, layer, order, frames, recipe_dir, package, part=None):
    directory = package / "capas" / layer["id"]
    directory.mkdir(parents=True)
    files = {}
    timeline = []
    static = wind_at_rest(layer) or (part is not None and part.is_static)
    for index in range(1 if static else frames):
        result = _render(base, layer, index, frames, recipe_dir, part)
        if result is None:
            timeline.append(None)
            continue
        patch, x, y = result
        if patch.mode != "RGBA" or type(x) is not int or type(y) is not int:
            raise ValueError("Expected a positioned RGBA layer")
        key = (patch.size, hashlib.sha256(patch.tobytes()).digest())
        if key not in files:
            target = directory / f"{len(files):04}.png"
            patch.save(target, compress_level=3)
            files[key] = target.relative_to(package).as_posix()
        timeline.append({"file": files[key], "x": x, "y": y})
    if static:
        timeline *= frames
    elif all(entry == timeline[0] for entry in timeline):
        raise ValueError(f"Layer {layer['id']} has no motion across the requested timeline")
    return {"id": layer["id"], "kind": layer["kind"], "order": order,
            "playback": "static" if static else ("event" if layer["kind"] == "fauna" else "loop"),
            "frames": timeline}


def _plane(layer):
    return layer.get("plane", "air" if layer["kind"] == "fauna" else "terrain")


def _scene_order(layer):
    return ("terrain", "foreground", "air").index(_plane(layer)), layer.get("ground_y", 0)


def build(source, recipe_file, output, *, frames=100, frame_ms=80, approved=False,
          fauna_requested=False, require_isolation=False):
    if not approved:
        raise ValueError("An approved proposal is required")
    if type(frames) is not int or frames < 2 or type(frame_ms) is not int or not 20 <= frame_ms <= 655350 or frame_ms % 10:
        raise ValueError("Use at least two frames and GIF-compatible frame_ms in multiples of 10")
    source, recipe_file, output = (Path(p).resolve() for p in (source, recipe_file, output))
    if output.exists():
        raise FileExistsError(output)
    if output.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Choose an output directory outside the installed skill")
    recipe = json.loads(recipe_file.read_text(encoding="utf-8-sig"))
    strict = require_isolation or "isolation" in recipe
    if strict and (not recipe.get("isolation") or not recipe.get("isolation_checks")):
        raise ValueError("La entrega por capas requiere isolation e isolation_checks")
    layers = validate_layers(recipe, fauna_requested)
    variant = recipe.get("fauna_variant", "fauna")
    if not isinstance(variant, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", variant):
        raise ValueError("Invalid fauna variant")
    output.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as opened:
        if opened.format not in ("PNG", "JPEG") or getattr(opened, "is_animated", False):
            raise ValueError("Expected a still PNG or JPEG")
        preflight(opened.size, output.parent)
        base = ImageOps.exif_transpose(opened).convert("RGBA")
    scenery = {layer["id"]: Scenery.load(layer, recipe_file.parent, base.size)
               for layer in layers if layer["kind"] == "scenery"}
    for part in scenery.values():
        part.uncover(base)
    if scenery:
        layers = sorted(layers, key=_scene_order)
    with tempfile.TemporaryDirectory(prefix=".background-", dir=output.parent) as directory:
        package = Path(directory) / "package"
        package.mkdir()
        base.save(package / "fondo.png")
        translucent = base.getchannel("A").getextrema()[0] < 255
        surface = base
        if translucent:
            surface = base.copy()
            surface.putalpha(255)
        encounters = None
        if "events" in recipe:
            encounters = pack_events(recipe_file.parent, recipe["events"], package,
                                     frames, frame_ms, {layer["id"] for layer in layers})
        check_package_space(base, surface, layers, frames, recipe_file.parent, package, scenery,
                            has_encounters=encounters is not None)
        descriptor = {"schema": "tower_background_v1", "width": base.width, "height": base.height,
                      "source_sha256": sha_file(source), "base": "fondo.png", "origin": "top-left",
                      "frame_ms": frame_ms, "frames": frames, "fauna_variant": variant, "layers": []}
        if "palette" in recipe:
            palette = read_recipe_png(recipe_file.parent, recipe["palette"])
            if palette.size != (16, 16):
                raise ValueError("A reference palette must be a 16 by 16 PNG")
            palette.convert("RGBA").save(package / "paleta.png")
            descriptor["palette"] = "paleta.png"
        if scenery:
            descriptor.update(schema="tower_background_v2", actor_depth={
                "coordinate": "feet_y", "foreground_key": "ground_y",
                "direction": "ascending", "tie": "actor_in_front", "planes": ["terrain", "foreground", "air"]})
        for order, layer in enumerate(layers):
            part = scenery.get(layer["id"])
            on_surface = translucent and part is None and layer["kind"] != "fauna"
            packed = pack_layer(surface if on_surface else base, layer, order, frames, recipe_file.parent, package, part)
            if on_surface:
                packed["blend"] = "source-atop"
            if scenery:
                packed["plane"] = _plane(layer)
                if packed["plane"] == "foreground":
                    packed["ground_y"] = layer["ground_y"]
            descriptor["layers"].append(packed)
        if encounters:
            descriptor["events"] = encounters
        manifest = package / "escena.json"
        manifest.write_text(json.dumps(descriptor, indent=2), encoding="utf-8")
        if strict:
            verify_recipe(package, recipe_file.parent, recipe)
        elif "isolation_checks" in recipe:
            verify_isolation(package, recipe_file.parent, recipe["isolation_checks"])
        keep_palette = bool(scenery or encounters) and "palette" not in descriptor
        export_gifs(package, keep_generated_palette=keep_palette)
        if keep_palette:
            descriptor["palette"] = "paleta.png"
            manifest.write_text(json.dumps(descriptor, indent=2), encoding="utf-8")
        package.rename(output)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("recipe_file", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--frames", type=int, default=100)
    parser.add_argument("--frame-ms", type=int, default=80)
    parser.add_argument("--approved", action="store_true")
    parser.add_argument("--fauna-requested", action="store_true")
    parser.add_argument("--require-isolation", action="store_true",
                        help="Require clean ground, restored view and full-cycle group checks")
    print(build(**vars(parser.parse_args())))

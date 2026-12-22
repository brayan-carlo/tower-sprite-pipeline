"""Compose local scene layers and encode reproducible GIF previews with FFmpeg."""

from dataclasses import dataclass, replace
import json
from pathlib import Path
import re
import subprocess
import tempfile

from PIL import Image, ImageChops

from background_events import EventSet, load_events, preview_frames
from sheet_video import resolve_ffmpeg


@dataclass(frozen=True)
class Placement:
    image: Path
    position: tuple[int, int]


@dataclass(frozen=True)
class Layer:
    order: int
    fauna: bool
    blend: str
    frames: tuple[Placement | None, ...]
    plane: str = "terrain"
    ground_y: int | None = None
    identifier: str = ""


@dataclass(frozen=True)
class Actor:
    """A ground sprite at its draw position, independently sorted by the foot contact."""
    image: Image.Image
    position: tuple[int, int]
    feet_y: int


@dataclass(frozen=True)
class Scene:
    background: Image.Image
    needs_matte: bool
    frames: int
    frame_ms: int
    fauna_variant: str
    layers: tuple[Layer, ...]
    palette: Path | None = None
    events: EventSet | None = None


def isolated_actor_gif(frames, frame_ms, *, alpha_threshold=128):
    """Export an independent ambient layer without changing the opaque scene path."""
    from sprite_previews import transparent_gif
    return transparent_gif(frames,frame_ms,True,alpha_threshold=alpha_threshold)[0]


def _read_png(path):
    with Image.open(path) as image:
        if image.format != "PNG" or getattr(image, "n_frames", 1) != 1:
            raise ValueError(f"Expected a static PNG: {path}")
        return image.convert("RGBA")


def _read_placement(root, entry):
    if entry is None:
        return None
    position = (entry["x"], entry["y"])
    if any(type(coordinate) is not int for coordinate in position):
        raise ValueError("Layer offsets must be integer pixels")
    relative = Path(entry["file"])
    path = (root / relative).resolve()
    if (relative.anchor or ".." in relative.parts or not path.is_relative_to(root)
            or not path.is_file()):
        raise ValueError(f"Layer image must be in the scene package: {relative}")
    return Placement(path, position)


def load_scene(root, *, unity_sprites=False):
    root = Path(root).resolve()
    textures = (root / "Sprites").resolve() if unity_sprites else root
    if not textures.is_relative_to(root):
        raise ValueError("Sprites must stay inside the map")
    data = json.loads((root / "escena.json").read_text(encoding="utf-8-sig"))
    depth_scene = data.get("schema") == "tower_background_v2"
    width, height = data["width"], data["height"]
    count, frame_ms = data["frames"], data["frame_ms"]
    if any(type(size) is not int or not 1 <= size <= 65535 for size in (width, height)):
        raise ValueError("GIF dimensions must each be in the range 1–65535")
    if type(count) is not int or count < 1:
        raise ValueError("Scene must have at least one frame")
    if type(frame_ms) is not int or not 10 <= frame_ms <= 655350 or frame_ms % 10:
        raise ValueError("GIF frame_ms must be a positive multiple of 10 up to 655350")
    fauna_variant = data.get("fauna_variant", "fauna")
    if not isinstance(fauna_variant, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", fauna_variant):
        raise ValueError("Invalid fauna variant")

    path = (textures / "fondo.png").resolve()
    if not path.is_relative_to(textures):
        raise ValueError("fondo.png must stay inside the map")
    background = _read_png(path)
    if background.size != (width, height):
        raise ValueError("fondo.png must match escena.json dimensions")
    needs_matte = background.getchannel("A").getextrema() != (255, 255)

    layers = []
    ids = set()
    for layer in data["layers"]:
        identifier, kind, order = layer["id"], layer["kind"], layer["order"]
        blend = layer.get("blend", "source-over")
        if (not isinstance(identifier, str) or not identifier or identifier in ids
                or not isinstance(kind, str) or not kind or type(order) is not int):
            raise ValueError(f"Invalid or duplicate scene layer: {identifier!r}")
        if blend not in ("source-over", "source-atop"):
            raise ValueError(f"Invalid blend mode for layer {identifier!r}: {blend!r}")
        if not isinstance(layer["frames"], list) or len(layer["frames"]) != count:
            raise ValueError(f"Layer {identifier!r} must have exactly {count} timeline entries")
        ids.add(identifier)
        plane = layer.get("plane") if depth_scene else ("air" if kind == "fauna" else "terrain")
        ground_y = layer.get("ground_y")
        if depth_scene and (plane not in ("terrain", "foreground", "air")
                            or (plane == "foreground" and (type(ground_y) is not int or kind != "scenery"))
                            or (plane != "foreground" and ground_y is not None)):
            raise ValueError(f"Invalid actor depth in layer {identifier!r}")
        placements = tuple(_read_placement(textures, entry) for entry in layer["frames"])
        layers.append(Layer(order, kind == "fauna", blend, placements, plane, ground_y, identifier))

    layers.sort(key=lambda layer: layer.order)
    if depth_scene:
        depths = [(("terrain", "foreground", "air").index(layer.plane), layer.ground_y or 0)
                  for layer in layers]
        if depths != sorted(depths) or len({layer.order for layer in layers}) != len(layers):
            raise ValueError("Layer order conflicts with the actor depth contract")
    palette = None
    if "palette" in data:
        if data["palette"] != "paleta.png":
            raise ValueError("Invalid package palette reference")
        # Unity exports can omit the optional GIF palette. Never relax portable package checks.
        palette = textures / "paleta.png"
        if unity_sprites and not palette.exists() and not palette.is_symlink():
            palette = None
        elif palette.is_symlink() or _read_png(palette).size != (16, 16):
            raise ValueError("Invalid package palette")
    events = load_events(root, data["events"], count, frame_ms, ids) if "events" in data else None
    return Scene(background, needs_matte, count, frame_ms, fauna_variant, tuple(layers), palette, events)


# Older review scripts use this entry point.
_load_scene = load_scene


def _composite_atop(destination, source, position):
    x, y = position
    left, top = max(0, x), max(0, y)
    right, bottom = min(destination.width, x + source.width), min(destination.height, y + source.height)
    if left >= right or top >= bottom:
        return
    previous = destination.crop((left, top, right, bottom))
    patch = source.crop((left - x, top - y, right - x, bottom - y))
    composite = Image.composite(patch, previous, patch.getchannel("A"))
    composite.putalpha(previous.getchannel("A"))
    destination.paste(composite, (left, top))


def _place_events(scene, index, event_frames):
    ground, perched, flying = [], {}, []
    tracks = scene.events.tracks if scene.events else ()
    if event_frames.keys() - {track.id for track in tracks}:
        raise ValueError("Unknown encounter")
    for track in tracks:
        if track.id not in event_frames:
            continue
        step = event_frames[track.id]
        if type(step) is not int or not 0 <= step < len(track.frames):
            raise ValueError("Unknown encounter or event frame")
        pose = track.frames[step]
        if pose is None:
            continue
        support = scene.events.anchors[pose.anchor] if pose.anchor else None
        dx, dy = support.points[index] if support else (0, 0)
        art = _read_png(pose.image)
        position = (pose.x + dx, pose.y + dy)
        if pose.behind:
            occluder = scene.events.occluders[pose.behind]
            x = position[0] - occluder.origin[0]
            y = position[1] - occluder.origin[1]
            silhouette = occluder.mask.crop((x, y, x + art.width, y + art.height))
            art.putalpha(ImageChops.multiply(art.getchannel("A"), ImageChops.invert(silhouette)))
        if pose.plane == "ground":
            ground.append(Actor(art, position, pose.feet_y + dy))
        elif pose.plane == "perch":
            perched.setdefault(support.layer, []).append((art, position))
        else:
            flying.append((art, position))
    return ground, perched, flying


def compose_frame(scene, index, include_fauna=True, actors=(), *, event_frames=None):
    """Reconstruct RGBA from the package. Actor feet and object contacts share map coordinates."""
    if type(index) is not int or not 0 <= index < scene.frames:
        raise ValueError("Frame index outside the scene timeline")
    frame = scene.background.copy()
    ground, perched, flying = _place_events(scene, index, event_frames) if event_frames else ([], {}, [])
    ground_actors = iter(sorted([*ground, *actors], key=lambda actor: actor.feet_y))
    actor = next(ground_actors, None)
    for layer in scene.layers:
        while actor is not None and (layer.plane == "air" or
                                    (layer.plane == "foreground" and actor.feet_y < layer.ground_y)):
            frame.alpha_composite(actor.image, actor.position)
            actor = next(ground_actors, None)
        placement = layer.frames[index]
        if placement is not None and (include_fauna or not layer.fauna):
            patch = _read_png(placement.image)
            if layer.blend == "source-atop":
                _composite_atop(frame, patch, placement.position)
            else:
                frame.alpha_composite(patch, placement.position)
        for art, position in perched.get(layer.identifier, ()):
            frame.alpha_composite(art, position)
    while actor is not None:
        frame.alpha_composite(actor.image, actor.position)
        actor = next(ground_actors, None)
    for art, position in flying:
        frame.alpha_composite(art, position)
    return frame


def _compose(scene, index, include_fauna, *, encounter_preview=False, omit_track=None):
    event_frames = preview_frames(scene.events, index) if encounter_preview else None
    if encounter_preview and omit_track is not None:
        event_frames.pop(omit_track, None)
    frame = compose_frame(scene, index, include_fauna, event_frames=event_frames)
    if scene.needs_matte:
        # Only the GIF previews use an opaque black matte. The PNGs keep their alpha.
        matte = Image.new("RGBA", frame.size, (0, 0, 0, 255))
        matte.alpha_composite(frame)
        return matte
    return frame


def _stream_ffmpeg(executable, input_options, output_options, frames):
    command = [executable, "-hide_banner", "-loglevel", "error", "-y",
               "-filter_threads", "1", "-filter_complex_threads", "1", *input_options, *output_options]
    # A file-backed stderr avoids deadlocking the raw-video producer on a full pipe.
    with tempfile.TemporaryFile() as errors, subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errors,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        try:
            for frame in frames:
                process.stdin.write(frame.tobytes("raw", "BGRA"))
            process.stdin.close()
        except BrokenPipeError:
            # Read the child process error below.
            pass
        except BaseException:
            process.kill()
            raise
        result = process.wait()
        if result:
            errors.seek(0)
            detail = errors.read(8192).decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"FFmpeg scene export failed ({result}): {detail}")


def _changed_pixels(before, after):
    red, green, blue = ImageChops.difference(before, after).split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def _check_stable(before, after, observed_before, observed_after, context):
    # The locked palette must map the same source color to the same GIF color.
    source_change = _changed_pixels(before, after)
    observed_change = _changed_pixels(observed_before, observed_after)
    unchanged = source_change.point([255] + [0] * 255)
    if ImageChops.multiply(unchanged, observed_change).getbbox():
        raise RuntimeError(f"GIF changed pixels outside the visible source changes: {context}")
    return source_change.getbbox() is not None, observed_change.getbbox() is not None


def _global_palette(path):
    with path.open("rb") as stream:
        header = stream.read(13)
        if len(header) < 13 or header[:3] != b"GIF" or not header[10] & 0x80:
            raise RuntimeError(f"Missing global GIF palette: {path.name}")
        size = 3 * (2 << (header[10] & 0x07))
        palette = stream.read(size)
        if len(palette) != size:
            raise RuntimeError(f"Truncated global GIF palette: {path.name}")
        return palette


def _check_metadata(image, scene):
    if image.size != scene.background.size or image.n_frames != scene.frames or image.info.get("loop") != 0:
        raise RuntimeError(f"Unexpected GIF dimensions, frame count, or loop setting: {image.filename}")


def _decoded_frame(image, index, frame_ms):
    image.seek(index)
    if image.info.get("duration") != frame_ms:
        raise RuntimeError(f"Unexpected frame duration in {image.filename} at index {index}")
    rgba = image.convert("RGBA")
    if rgba.getchannel("A").getextrema() != (255, 255):
        raise RuntimeError(f"Unexpected transparent pixels in {image.filename} at index {index}")
    return rgba.convert("RGB")


def _checked_timeline(scene, image, include_fauna):
    _check_metadata(image, scene)
    source_first = observed_first = source_previous = observed_previous = None
    source_motion = observed_motion = False
    for index in range(scene.frames):
        observed = _decoded_frame(image, index, scene.frame_ms)
        source = _compose(scene, index, include_fauna).convert("RGB")
        if index == 0:
            source_first, observed_first = source, observed
        else:
            source_changed, observed_changed = _check_stable(
                source_previous, source, observed_previous, observed,
                f"{image.filename}, frames {index - 1} and {index}",
            )
            source_motion |= source_changed
            observed_motion |= observed_changed
        source_previous, observed_previous = source, observed
        yield source, observed
    if scene.frames > 1:
        _check_stable(source_previous, source_first, observed_previous, observed_first,
                      f"{image.filename}, loop boundary")
    if source_motion and not observed_motion:
        raise RuntimeError(f"GIF lost source motion: {image.filename}")


class _FaunaVisibility:
    """Compare the two decoded variants at the pixels and times each animal affects."""

    def __init__(self, scene):
        self.scene = scene
        self.tracks = {layer.identifier: {"source_visible_pixel_frames": 0, "decoded_visible_pixel_frames": 0}
                       for layer in scene.layers if layer.fauna}
        self.unexpected = Image.new("L", scene.background.size)
        self.outside_count = self.source_count = self.decoded_count = 0

    def measure(self, index, base, plain, full, observed):
        def mask(a, b):
            return _changed_pixels(a, b).point([0] + [255] * 255)

        expected = mask(base, full)
        decoded = mask(plain, observed)
        outside = ImageChops.subtract(decoded, expected)
        self.unexpected = ImageChops.lighter(self.unexpected, outside)
        self.outside_count += outside.histogram()[255]
        self.source_count += expected.histogram()[255]
        self.decoded_count += ImageChops.darker(expected, decoded).histogram()[255]
        active = [layer for layer in self.scene.layers if layer.fauna and layer.frames[index] is not None]
        visible = {}
        for layer in active:
            footprint = expected
            if len(active) > 1:
                # Removing just this track accounts for transparent holes and occlusion.
                others = replace(self.scene, layers=tuple(item for item in self.scene.layers if item is not layer))
                without = _compose(others, index, True).convert("RGB")
                footprint = ImageChops.darker(expected, mask(without, full))
            evidence = self.tracks[layer.identifier]
            hit = ImageChops.darker(footprint, decoded)
            evidence["source_visible_pixel_frames"] += footprint.histogram()[255]
            evidence["decoded_visible_pixel_frames"] += hit.histogram()[255]
            visible[layer.identifier] = hit.convert("1")
        return visible

    def result(self):
        lost = [name for name, row in self.tracks.items()
                if row["source_visible_pixel_frames"] and not row["decoded_visible_pixel_frames"]]
        return {"unexpected_different_pixels": self.unexpected.histogram()[255],
                "unexpected_different_pixel_frames": self.outside_count,
                "source_visible_pixel_frames": self.source_count, "decoded_visible_pixel_frames": self.decoded_count,
                "tracks": self.tracks, "lost_tracks": lost,
                "lost_visible_fauna": bool(lost or (self.source_count and not self.decoded_count))}


def _verify_gifs(scene, ambient_path, fauna_path):
    ambient_palette = _global_palette(ambient_path)
    with Image.open(ambient_path) as ambient:
        ambient_frames = _checked_timeline(scene, ambient, False)
        if fauna_path is None:
            for _ in ambient_frames:
                pass
            return
        if ambient_palette != _global_palette(fauna_path):
            raise RuntimeError("Scene GIF variants have different global palettes")
        with Image.open(fauna_path) as fauna:
            fauna_frames = _checked_timeline(scene, fauna, True)
            visibility = _FaunaVisibility(scene)
            for index, (base, full) in enumerate(zip(ambient_frames, fauna_frames, strict=True)):
                visibility.measure(index, *base, *full)
            comparison = visibility.result()
            if comparison["unexpected_different_pixel_frames"]:
                raise RuntimeError("GIF changed pixels outside the visible source changes: both variants")
            if comparison["lost_visible_fauna"]:
                raise RuntimeError(f"GIF lost visible fauna: {fauna.filename}")


def _raw_input(scene):
    width, height = scene.background.size
    return ["-f", "rawvideo", "-pixel_format", "bgra", "-video_size", f"{width}x{height}",
            "-framerate", f"1000/{scene.frame_ms}", "-i", "pipe:0"]


def encode_preview(scene, executable, palette, path, *, fauna=False, encounters=False, omit_track=None):
    frames = (_compose(scene, i, fauna, encounter_preview=encounters, omit_track=omit_track)
              for i in range(scene.frames))
    _stream_ffmpeg(executable, [*_raw_input(scene), "-i", str(palette)],
                   ["-lavfi", "paletteuse=dither=none", "-global_palette", "1", "-loop", "0",
                    "-final_delay", str(scene.frame_ms // 10), str(path)], frames)


def export_gifs(package: Path, *, ffmpeg_exe=None, keep_generated_palette=False) -> dict[str, Path]:
    """Write looped ambient and optional fauna GIFs after verifying the decoded files."""
    package = Path(package).resolve()
    scene = load_scene(package)
    executable = resolve_ffmpeg(ffmpeg_exe)
    variants = {"ambiente": ("ambiente.gif", False, False)}
    if any(layer.fauna for layer in scene.layers):
        variants["ambiente_con_fauna"] = (f"ambiente-con-{scene.fauna_variant}.gif", True, False)
    if scene.events:
        if "ambiente_con_fauna" in variants and scene.fauna_variant == "vida":
            raise ValueError("The legacy fauna variant and the encounter preview need distinct filenames")
        variants["ambiente_con_vida"] = ("ambiente-con-vida.gif", False, True)

    with tempfile.TemporaryDirectory(prefix=".gif-", dir=package) as temporary:
        staging = Path(temporary)
        palette = scene.palette
        if palette is None:
            palette = staging / "palette.png"
            palette_frames = (_compose(scene, i, fauna, encounter_preview=encounters)
                              for i in range(scene.frames) for _, fauna, encounters in variants.values())
            _stream_ffmpeg(executable, _raw_input(scene), ["-vf", "palettegen=stats_mode=full",
                                                  "-frames:v", "1", "-update", "1", str(palette)], palette_frames)

        staged = {}
        for variant, (name, with_fauna, encounters) in variants.items():
            staged[variant] = staging / name
            encode_preview(scene, executable, palette, staged[variant], fauna=with_fauna, encounters=encounters)

        _verify_gifs(scene, staged["ambiente"], staged.get("ambiente_con_fauna"))
        if scene.events:
            from background_event_review import review_encounter_gif
            review = review_encounter_gif(scene, staged["ambiente"], staged["ambiente_con_vida"],
                                          palette=palette, executable=executable)
            if review["status"] != "passed":
                raise RuntimeError("The decoded encounter preview failed its visibility or stability checks")
        if keep_generated_palette and scene.palette is None:
            palette.replace(package / "paleta.png")
        outputs = {variant: package / path.name for variant, path in staged.items()}
        for variant, path in staged.items():
            path.replace(outputs[variant])
        return outputs

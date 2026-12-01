"""Portable one-shot environmental encounters with an independent clock."""
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
from PIL import Image

from background_scenery import read_recipe_png


@dataclass(frozen=True)
class Support:
    layer: str
    points: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class Occluder:
    image: Path
    origin: tuple[int, int]
    mask: Image.Image


@dataclass(frozen=True)
class EventPose:
    image: Path
    x: int
    y: int
    plane: str
    feet_y: int | None
    anchor: str | None
    behind: str | None


@dataclass(frozen=True)
class Encounter:
    id: str
    label: str
    frames: tuple[EventPose | None, ...]
    preview_start: int
    calm_loops: tuple[int, ...]


@dataclass(frozen=True)
class EventSet:
    anchors: dict[str, Support]
    tracks: tuple[Encounter, ...]
    occluders: dict[str, Occluder]


def _relative_file(root, value):
    if not isinstance(value, str) or not value:
        raise ValueError("Expected a relative encounter asset path")
    name = Path(value)
    root = Path(root).resolve()
    path = (root / name).resolve()
    if name.anchor or ".." in name.parts or not path.is_relative_to(root):
        raise ValueError("Encounter assets must stay inside their directory")
    return path


def _coordinate(value):
    return isinstance(value, (tuple, list)) and len(value) == 2 and all(type(v) is int for v in value)


def _read_tracks(data, root, count, layers):
    anchors = {}
    for name, spec in data.get("anchors", {}).items():
        points = spec["points"]
        if spec["layer"] not in layers or len(points) != count or not all(map(_coordinate, points)):
            raise ValueError("An event anchor needs an existing layer and one native point per ambient frame")
        anchors[name] = Support(spec["layer"], tuple(map(tuple, points)))
    occluders = {}
    for name, spec in data.get("occluders", {}).items():
        path = _relative_file(root, spec["file"])
        mask = read_recipe_png(Path(root).resolve(), spec["file"])
        if not _coordinate(spec["origin"]) or mask.mode not in ("1", "L") or not mask.getbbox():
            raise ValueError("An event occluder needs a grayscale silhouette and a native origin")
        occluders[name] = Occluder(path, tuple(spec["origin"]), mask.convert("L"))
    tracks = []
    ids = set()
    inspected = set()
    for spec in data["events"]:
        identifier = spec["id"]
        if not isinstance(identifier, str) or not re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", identifier) or identifier in ids:
            raise ValueError("Expected a unique encounter id")
        ids.add(identifier)
        start = spec.get("preview_start", 0)
        wait = spec.get("calm_loops", [3, 5, 4, 6])
        if not isinstance(wait, list) or not wait or any(type(v) is not int or v < 1 for v in wait):
            raise ValueError("calm_loops must specify positive whole ambient loops")
        source_frames = spec["frames"]
        if not isinstance(source_frames, list) or type(start) is not int or start < 0 or start + len(source_frames) > count:
            raise ValueError("The preview must fit the entire encounter")
        frames = []
        for item in source_frames:
            if item is None:
                frames.append(None)
                continue
            plane, feet, anchor = item["plane"], item.get("feet_y"), item.get("anchor")
            if not _coordinate([item["x"], item["y"]]) or plane not in ("perch", "ground", "air"):
                raise ValueError("Invalid encounter placement or plane")
            if (anchor is not None and anchor not in anchors) or (plane == "perch" and anchor is None):
                raise ValueError("Unknown or missing encounter anchor")
            if (plane == "ground" and type(feet) is not int) or (plane != "ground" and feet is not None):
                raise ValueError("Ground encounters require a feet_y coordinate")
            behind = item.get("behind")
            if behind is not None and behind not in occluders:
                raise ValueError("Unknown encounter occluder")
            path = _relative_file(root, item["file"])
            if path not in inspected:
                image = read_recipe_png(Path(root).resolve(), item["file"]).convert("RGBA")
                if not image.getchannel("A").getbbox():
                    raise ValueError("Use a null frame for an empty encounter pose")
                inspected.add(path)
            frames.append(EventPose(path, item["x"], item["y"], plane, feet, anchor, behind))
        if not any(frames):
            raise ValueError("The encounter needs at least one visible pose")
        tracks.append(Encounter(identifier, spec.get("label", identifier), tuple(frames), start, tuple(wait)))
    if not tracks:
        raise ValueError("The encounter manifest needs at least one track")
    return EventSet(anchors, tuple(tracks), occluders)


def pack_events(root, reference, package, frames, frame_ms, layer_ids):
    source = _relative_file(root, reference)
    data = json.loads(source.read_text(encoding="utf-8-sig"))
    events = _read_tracks(data, source.parent, frames, layer_ids)
    packed = deepcopy(data)
    packed.update(schema="tower_background_events_v1", frame_ms=frame_ms)
    mask_dir = "_oclusores" if any(t.id == "oclusores" for t in events.tracks) else "oclusores"
    for index, (name, occluder) in enumerate(events.occluders.items()):
        target = package / "eventos" / mask_dir / f"{index:04}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(occluder.image, target)
        packed["occluders"][name]["file"] = target.relative_to(package).as_posix()
    for row, track in zip(packed["events"], events.tracks, strict=True):
        files = {}
        directory = package / "eventos" / track.id
        directory.mkdir(parents=True)
        for item, pose in zip(row["frames"], track.frames, strict=True):
            if pose is None:
                continue
            if pose.image not in files:
                target = directory / f"{len(files):04}.png"
                shutil.copyfile(pose.image, target)
                files[pose.image] = target.relative_to(package).as_posix()
            item["file"] = files[pose.image]
        row["calm_loops"] = list(track.calm_loops)
    (package / "eventos.json").write_text(json.dumps(packed, ensure_ascii=False, indent=2), encoding="utf-8")
    return "eventos.json"


def load_events(package, reference, frames, frame_ms, layers):
    data = json.loads(_relative_file(package, reference).read_text(encoding="utf-8-sig"))
    if data.get("schema") != "tower_background_events_v1" or data.get("frame_ms") != frame_ms:
        raise ValueError("Unsupported encounter manifest or frame duration")
    return _read_tracks(data, package, frames, layers)


def preview_frames(events, index):
    return {track.id: index-track.preview_start for track in events.tracks
            if track.preview_start <= index < track.preview_start + len(track.frames)}


def event_frame_at(track, elapsed_ms, ambient_frames, frame_ms):
    """A one-shot followed by complete calm loops. Elapsed time can begin at any ambient phase."""
    if type(elapsed_ms) is not int or elapsed_ms < 0 or ambient_frames < 1 or frame_ms < 1:
        raise ValueError("Expected elapsed milliseconds and a positive ambient clock")
    duration = len(track.frames)
    period = duration * len(track.calm_loops) + ambient_frames * sum(track.calm_loops)
    tick = (elapsed_ms // frame_ms) % period
    for quiet in track.calm_loops:
        span = duration + quiet * ambient_frames
        if tick < span:
            return tick if tick < duration else None
        tick -= span

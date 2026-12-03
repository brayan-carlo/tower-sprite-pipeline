"""Compare an encounter GIF with its ambient control and isolated, depth-sorted poses."""
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from background_events import preview_frames
from sheet_video import resolve_ffmpeg


def _without_each_track(scene, stack, path, palette, executable):
    from background_export import _global_palette, encode_preview

    if len(scene.events.tracks) < 2:
        return {}
    overlaps = set()
    for frame in range(scene.frames):
        active = [track.id for track in scene.events.tracks
                  if 0 <= frame-track.preview_start < len(track.frames) and track.frames[frame-track.preview_start]]
        if len(active) > 1:
            overlaps.update(active)
    if not overlaps:
        return {}
    folder = Path(stack.enter_context(TemporaryDirectory(prefix="encounter-review-")))
    if palette is None:
        colors = _global_palette(path)
        palette = folder / "palette.png"
        Image.frombytes("RGB", (16, 16), colors.ljust(768, b"\0")).save(palette)
    executable = executable or resolve_ffmpeg()
    counterfactuals = {}
    for identifier in sorted(overlaps):
        target = folder / (identifier + ".gif")
        encode_preview(scene, executable, palette, target, encounters=True, omit_track=identifier)
        counterfactuals[identifier] = stack.enter_context(Image.open(target))
    return counterfactuals


def review_encounter_gif(scene, ambient_path, path, *, palette=None, executable=None):
    try:
        with ExitStack() as stack:
            controls = _without_each_track(scene, stack, path, palette or scene.palette, executable)
            return _measure(scene, ambient_path, path, controls)
    except (OSError, EOFError, RuntimeError) as exc:
        return {"status": "failed", "error": str(exc)}


def _measure(scene, ambient_path, path, controls):
    from background_export import _check_metadata, _decoded_frame, _global_palette, compose_frame

    evidence = {track.id: {"source_visible_pixel_frames": 0, "decoded_visible_pixel_frames": 0,
                           "decoded_visible_frames": 0, "visible_intervals": [],
                           "contrast_pixels_by_frame": [0] * scene.frames} for track in scene.events.tracks}
    interior = {track.id: set() for track in scene.events.tracks}
    outside = 0
    previous_source = previous_gif = first_source = first_gif = None
    temporal_drift = 0
    palette_matches = _global_palette(ambient_path) == _global_palette(path)
    with Image.open(ambient_path) as base_gif, Image.open(path) as life_gif:
        for gif in (base_gif, life_gif):
            _check_metadata(gif, scene)
        for index in range(scene.frames):
            selected = preview_frames(scene.events, index)
            base = _rgb(compose_frame(scene, index, False), scene.needs_matte)
            all_events = _rgb(compose_frame(scene, index, False, event_frames=selected), scene.needs_matte)
            observed = np.asarray(_decoded_frame(life_gif, index, scene.frame_ms))
            plain = np.asarray(_decoded_frame(base_gif, index, scene.frame_ms))
            decoded = np.any(plain != observed, axis=2)
            expected = np.any(base != all_events, axis=2)
            outside += int((decoded & ~expected).sum())
            for identifier in selected:
                if len(selected) == 1:
                    exclusive = expected
                else:
                    others = {k: v for k, v in selected.items() if k != identifier}
                    without = _rgb(compose_frame(scene, index, False, event_frames=others), scene.needs_matte)
                    exclusive = np.any(without != all_events, axis=2)
                comparison = plain
                if identifier in controls:
                    comparison = np.asarray(_decoded_frame(controls[identifier], index, scene.frame_ms))
                hit = (np.any(observed != comparison, axis=2) if identifier in controls else decoded) & exclusive
                rows, cols = np.nonzero(hit)
                info = evidence[identifier]
                info["source_visible_pixel_frames"] += int(exclusive.sum())
                info["decoded_visible_pixel_frames"] += int(rows.size)
                if rows.size:
                    info["decoded_visible_frames"] += 1
                    intervals = info["visible_intervals"]
                    if intervals and intervals[-1][1] == index - 1:
                        intervals[-1][1] = index
                    else:
                        intervals.append([index, index])
                    delta = observed[rows, cols].astype(np.int32) - comparison[rows, cols]
                    luma = np.abs(delta @ [54, 183, 19])
                    info["contrast_pixels_by_frame"][index] = int(np.count_nonzero(luma >= 24 * 256))
                    if (rows.min() > 0 and cols.min() > 0 and rows.max() < hit.shape[0]-1
                            and cols.max() < hit.shape[1]-1):
                        interior[identifier].add(index)
            if previous_gif is None:
                first_source, first_gif = all_events, observed
            else:
                temporal_drift += _unstable(previous_source, all_events, previous_gif, observed)
            previous_source, previous_gif = all_events, observed
    temporal_drift += _unstable(previous_source, first_source, previous_gif, first_gif)
    for identifier, info in evidence.items():
        intervals = info["visible_intervals"]
        info["isolated_interior_frames"] = [start for start, end in intervals
                                            if start == end and len(intervals) > 1 and start in interior[identifier]]
    visible = all(item["decoded_visible_frames"] for item in evidence.values())
    return {"status": "passed" if visible and not outside and not temporal_drift and palette_matches else "failed",
            "tracks": evidence, "unexpected_changed_pixel_frames": outside,
            "unexpected_temporal_pixel_frames": temporal_drift, "shared_palette": palette_matches}


def _rgb(frame, matte):
    if matte:
        opaque = Image.new("RGBA", frame.size, "black")
        opaque.alpha_composite(frame)
        frame = opaque
    return np.asarray(frame.convert("RGB"))


def _unstable(s0, s1, g0, g1):
    return int((~np.any(s0 != s1, axis=2) & np.any(g0 != g1, axis=2)).sum())

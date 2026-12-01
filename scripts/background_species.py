"""Author and check bounded light for hand-inventoried background specimens."""

from PIL import Image, ImageDraw, ImageFilter
import numpy as np


def outline_mask(size, points):
    """Rasterize a traced specimen in native coordinates, including clipped tips."""
    width, height = size
    if len(points) < 3 or any(not (0 <= x < width and 0 <= y < height) for x, y in points):
        raise ValueError("A specimen outline must have at least three points inside the canvas")
    mask = Image.new("L", size)
    ImageDraw.Draw(mask).polygon([tuple(point) for point in points], fill=255)
    return mask


def glow_pose(source, mask, root, *, phase, crest, width, strength):
    """Send a light pulse from the junction out across the traced tissue."""
    if source.size != mask.size or not 0 < width < 1 or strength <= 0:
        raise ValueError("Invalid light pulse geometry or timing")

    inside = np.asarray(mask, dtype=np.float32) / 255
    contour = np.asarray(mask.filter(ImageFilter.MinFilter(3)), dtype=np.float32) / 255
    if np.count_nonzero(inside) < 70:
        edge = 0.67 * inside + 0.33 * contour
    else:
        core = np.asarray(mask.filter(ImageFilter.MinFilter(5)), dtype=np.float32) / 255
        edge = 0.23 * inside + 0.37 * contour + 0.40 * core
    rows, columns = np.indices(inside.shape, dtype=np.float32)
    distance = np.hypot(columns - root[0], rows - root[1])
    reach = max(1, float(np.max(distance * inside)))
    delay = distance / reach * 0.125
    position = np.abs((phase - crest - delay + 0.5) % 1.0 - 0.5) / (width / 2)
    pulse = (0.5 + 0.5 * np.cos(np.pi * np.minimum(position, 1))) * edge

    rgb = np.asarray(source.convert("RGB"), dtype=np.float32)
    luma = rgb @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    # Retain drawn ridges. Already bright tissue has less room for extra light.
    ridges = 0.74 + 0.28 * (luma / 255)
    lift = (pulse * strength * ridges)[:, :, None] * [1.12, 0.71, 1.18]
    lifted = np.uint8(np.clip(np.rint(rgb + lift), 0, 255))
    alpha = np.uint8(np.any(lifted != rgb, axis=2) * 255)
    return Image.fromarray(np.dstack((lifted, alpha)))


def measure_specimen(mask, control_frames, candidate_frames):
    """Measure each specimen against the matched frames of the locked GIF."""
    selection = np.asarray(mask) != 0
    if not selection.any():
        raise ValueError("Cannot measure an empty specimen")
    lift_frames = []
    different_pixels = np.zeros(np.count_nonzero(selection), dtype=bool)
    for control, candidate in zip(control_frames, candidate_frames, strict=True):
        difference = np.int16(candidate[selection, :3]) - np.int16(control[selection, :3])
        different_pixels |= np.any(difference != 0, axis=1)
        lift_frames.append(difference @ np.array([0.2126, 0.7152, 0.0722]))
    if len(lift_frames) < 2:
        raise ValueError("A pulse needs at least two matched frames")
    lift = np.asarray(lift_frames)
    signal = lift.mean(axis=1)
    return {
        "mask_pixels": int(np.count_nonzero(selection)),
        "affected_pixels": int(np.count_nonzero(different_pixels)),
        "peak_luma_lift": round(float(lift.max()), 2),
        "peak_luma_range": round(float(np.ptp(lift, axis=0).max()), 2),
        "rest_frame": int(np.argmin(signal)),
        "crest_frame": int(np.argmax(signal)),
    }

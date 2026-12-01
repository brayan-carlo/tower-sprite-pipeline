"""One-way transport of painted water texture and small, travelling foam crests."""
from functools import lru_cache
from math import isfinite, pi, sin
import numpy as np
from PIL import Image, ImageDraw


@lru_cache(maxsize=16)
def _channel(size, origin, points):
    path = np.asarray(points, dtype=float)
    if path.ndim != 2 or path.shape[1] != 2 or len(path) < 2 or not np.isfinite(path).all():
        raise ValueError('water.current.path must contain at least two finite map points')
    segments = np.diff(path, axis=0)
    lengths = np.linalg.norm(segments, axis=1)
    if np.any(lengths <= 0):
        raise ValueError('Adjacent current path points must be distinct')
    distance = np.r_[0, np.cumsum(lengths)]
    tangent = segments / lengths[:, None]
    width, height = size
    y, x = np.mgrid[:height, :width].astype(np.float32)
    tx, ty = np.zeros_like(x), np.zeros_like(x)
    closest = np.full_like(x, np.inf)
    for start, direction, length in zip(path - origin, tangent, lengths):
        dx, dy = x - start[0], y - start[1]
        reach = np.clip(dx * direction[0] + dy * direction[1], 0, length)
        squared = (dx - reach * direction[0]) ** 2 + (dy - reach * direction[1]) ** 2
        nearer = squared < closest
        np.copyto(closest, squared, where=nearer)
        tx[nearer], ty[nearer] = direction
    return path - origin, distance, tangent, x, y, tx, ty


def _wet_light(rgb, wet):
    # Normalize the local mean by wet coverage. A blurred unmasked image would
    # carry the colour of an adjacent bank into otherwise uniform water.
    values = np.dstack((rgb * wet[..., None], wet))
    integral = np.pad(values, ((6, 5), (6, 5), (0, 0))).cumsum(0, dtype=np.float64).cumsum(1)
    summed = integral[11:, 11:] - integral[:-11, 11:] - integral[11:, :-11] + integral[:-11, :-11]
    return np.divide(summed[..., :3], np.maximum(1, summed[..., 3:4])).astype(np.float32)


def _advected_texture(original, mask, grid, travel, phase):
    _, _, _, x, y, tx, ty = grid
    wet = np.asarray(mask) > 127
    rgb = np.asarray(original, dtype=np.float32)[..., :3]
    light = _wet_light(rgb, wet)
    texture = rgb - light

    def sample(offset):
        sx = np.clip(x - tx * offset, 0, original.width - 1)
        sy = np.clip(y - ty * offset, 0, original.height - 1)
        left, top = sx.astype(int), sy.astype(int)
        right = np.minimum(left + 1, original.width - 1)
        bottom = np.minimum(top + 1, original.height - 1)
        wx, wy = (sx - left)[..., None], (sy - top)[..., None]
        inside = wet[top, left] & wet[bottom, right] & wet[top, right] & wet[bottom, left]
        sampled = ((1 - wy) * ((1 - wx) * texture[top, left] + wx * texture[top, right]) +
                   wy * ((1 - wx) * texture[bottom, left] + wx * texture[bottom, right]))
        return np.where(inside[..., None], sampled, texture)

    # Both taps progress downstream with the same velocity. Each tap restarts
    # upstream only at zero weight, preserving the last-to-first velocity.
    second = (phase + .5) % 1
    weight = sin(pi * phase) ** 2
    carried = sample(travel * phase) * weight + sample(travel * second) * (1 - weight)
    rgb = np.uint8(np.clip(np.rint(light + .06 * texture + .94 * carried), 0, 255))
    water = Image.fromarray(rgb).convert('RGBA')
    water.putalpha(original.getchannel('A'))
    return water


def render_current(original, mask, box, current, phase):
    phase = round(phase % 1, 12)
    travel = float(current['travel_px'])
    if not isfinite(travel) or travel <= 0:
        raise ValueError('water.current.travel_px must be finite and positive')
    grid = _channel(original.size, tuple(box[:2]), tuple(tuple(p) for p in current['path']))
    path, distance, tangents = grid[:3]
    water = _advected_texture(original, mask, grid, travel, phase)
    crests = Image.new('RGBA', original.size)
    draw = ImageDraw.Draw(crests)
    total = distance[-1]
    for mark in current.get('foam', []):
        position = (phase * total + mark['offset_px']) % total
        i = min(np.searchsorted(distance, position, side='right') - 1, len(tangents) - 1)
        tangent = tangents[i]
        normal = np.array([-tangent[1], tangent[0]])
        center = path[i] + (position - distance[i]) * tangent + mark.get('cross_px', 0) * normal
        half = mark.get('length_px', 6) * .5
        # A narrow asymmetrical painted dash breaks up the crest silhouette.
        fade = min(1, position / max(3, half), (total - position) / max(3, half))
        alpha = round(255 * mark.get('opacity', .72) * fade)
        color = tuple(mark.get('color', [214, 224, 202])) + (alpha,)
        tail = center - tangent * half
        tip = center + tangent * half + normal * .44
        draw.line([tuple(tail), tuple(center + normal * .44), tuple(tip)],
                  fill=color, width=max(1, round(mark.get('width_px', 1))))
    water.alpha_composite(crests)
    return water

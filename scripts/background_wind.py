from functools import partial
from math import ceil, cos, hypot, isfinite, sin, tau
from typing import NamedTuple

import numpy as np
from PIL import Image

from background_environment import shared_wind, wind_pressure


def _wood_motion(axial, cross, length, amplitude, weight, angle, along, across, directed):
    # A rigid foot and a progressively more flexible crown keep the main mass planted.
    pin = min(length * 0.35, max(3, length * 0.125))
    reach = np.clip((axial - pin) / (length - pin), 0, 1)
    flex = reach ** 1.8
    spread = np.tanh(cross / max(2, length * 0.42))
    lag = reach * (0.68 + 0.64 * weight)
    crown = angle - lag - 0.62 * spread * reach
    travel = amplitude * (0.96 - 0.42 * weight) * flex
    if directed:
        pressure = wind_pressure(np.sin(crown))
        twig_response = 0.94 + 0.06 * spread * np.sin(2 * crown - reach)
        return (0.36 * along * travel * pressure,
                across * travel * pressure * twig_response, None)

    sway = 0.78 * np.sin(crown) + 0.14 * np.sin(2 * crown - 0.65 - reach)
    twig = 0.10 * spread * reach * np.sin(2 * angle - 3.25 * reach + 1.3 * spread)
    across_shift = travel * (across * sway + twig)
    # A bending stem lowers slightly at the extremes and moves by less along its length.
    axial_shift = travel * (0.36 * along * sway + 0.10 * spread * np.cos(crown))
    axial_shift -= 0.62 * across_shift ** 2 / length
    return axial_shift, across_shift, None


def _cloth_motion(axial, cross, length, amplitude, weight, angle, along, across, directed):
    # The full crossbar shares the fixed zone. The fold reaches the hem after the top.
    pin = min(3, length * 0.28)
    reach = np.clip((axial - pin) / (length - pin), 0, 1)
    flex = reach ** 1.38
    billow = np.sin(angle - reach * (0.80 + 0.45 * weight))
    fold = angle - reach * (2.25 + 0.76 * weight) + cross * (tau / max(10, length * 0.95))
    travel = amplitude * (1.03 - 0.38 * weight) * flex
    if directed:
        pressure = wind_pressure(billow)
        shade = 1 + min(0.12, 0.013 * amplitude) * flex * pressure * np.cos(fold)
        return (0.39 * along * travel * pressure,
                across * travel * pressure * (0.90 + 0.10 * np.sin(fold)), shade)

    ripples = 0.31 * np.sin(fold) + 0.075 * np.sin(2 * fold - 0.44)
    across_shift = travel * (0.69 * across * billow + ripples)
    axial_shift = travel * (0.37 * along * billow + 0.20 * np.cos(fold) - 0.10 * billow ** 2)
    shade = 1 + 0.15 * flex * (1 - 0.35 * weight) * np.cos(fold - 0.32)
    return axial_shift, across_shift, shade


class _Attachment(NamedTuple):
    axial_offset: float
    slope: float
    cross_center: float
    width: float
    fall: float


def _cloth_attachment(edge, root_x, root_y, axis_x, axis_y, length):
    try:
        (x0, y0), (x1, y1) = edge
        if not all(isfinite(v) for v in (x0, y0, x1, y1)):
            raise ValueError
    except (TypeError, ValueError) as error:
        raise ValueError("attachment_edge needs two finite points local to the cloth") from error
    x0, y0 = x0 - root_x, y0 - root_y
    x1, y1 = x1 - root_x, y1 - root_y
    a0, n0 = x0 * axis_x + y0 * axis_y, -x0 * axis_y + y0 * axis_x
    a1, n1 = x1 * axis_x + y1 * axis_y, -x1 * axis_y + y1 * axis_x
    width = abs(n1 - n0)
    if width < 1e-5:
        raise ValueError("attachment_edge must span the cloth across its root-to-tip axis")
    slope = (a1 - a0) / (n1 - n0)
    offset = a0 - slope * n0
    if length - offset <= 0:
        raise ValueError("The cloth tip must hang beyond attachment_edge")
    return _Attachment(offset, slope, (n0 + n1) / 2, width, length - offset)


def _hanging_cloth_motion(edge, axial, cross, _length, amplitude, weight, angle, along, across, directed):
    # Measure from the sewn edge at this point across the panel, including on a tilted bar.
    distance = axial - (edge.axial_offset + edge.slope * cross)
    seam = min(1.5, edge.fall * 0.08)
    reach = np.clip((distance - seam) / (edge.fall - seam), 0, 1)
    release = reach * (1.92 - 0.92 * reach)
    # A swell passes through the body before reaching the hem. A smaller oblique
    # fold changes the width and shading of the same moving piece of fabric.
    phase = angle - (2.14 + 0.65 * weight) * reach
    lateral = np.clip((cross - edge.cross_center) / edge.width, -0.85, 0.85)
    fold = phase - 0.65 * reach + 2.65 * lateral
    load = amplitude * (1 - 0.32 * weight) / max(1, abs(edge.slope))
    travel = load * release
    if directed:
        pressure = wind_pressure(np.sin(phase))
        shade = 1 + min(0.12, 0.013 * load) * release * pressure * np.cos(fold)
        return (0.32 * along * travel * pressure,
                across * travel * pressure * (0.92 + 0.08 * np.sin(fold)), shade)

    swell = 0.17 + 0.73 * np.sin(phase) + 0.11 * np.sin(2 * phase - 0.8)
    ripple = min(load * 0.22, edge.width * 0.10) * release
    across_shift = travel * across * swell + ripple * np.sin(fold)
    axial_shift = travel * (0.32 * along * swell - 0.08 * swell ** 2)
    axial_shift += ripple * 0.58 * np.cos(fold) - 0.45 * across_shift ** 2 / edge.fall
    shade = 1 + 0.16 * release * (1 - 0.30 * weight) * np.cos(fold)
    return axial_shift, across_shift, shade


def _sample_rgba(sprite, x, y, shade):
    # Interpolate premultiplied colors so hidden RGB cannot bleed into transparent edges.
    source = np.asarray(sprite, dtype=np.float32)
    source[..., :3] *= source[..., 3:4] / 255
    source = np.pad(source, ((1, 1), (1, 1), (0, 0)))
    x = np.clip(x + 1, 0, source.shape[1] - 1)
    y = np.clip(y + 1, 0, source.shape[0] - 1)
    x0 = x.astype(np.int32)
    y0 = y.astype(np.int32)
    x1 = np.minimum(x0 + 1, source.shape[1] - 1)
    y1 = np.minimum(y0 + 1, source.shape[0] - 1)
    wx = (x - x0).astype(np.float32)[..., None]
    wy = (y - y0).astype(np.float32)[..., None]
    top = source[y0, x0] * (1 - wx) + source[y0, x1] * wx
    bottom = source[y1, x0] * (1 - wx) + source[y1, x1] * wx
    pixels = top * (1 - wy) + bottom * wy
    alpha = pixels[..., 3:4] / 255
    colors = pixels[..., :3]
    visible = pixels[..., 3:4] > 0.5
    np.divide(colors, alpha, out=colors, where=visible)
    colors[~visible[..., 0]] = 0
    if shade is not None:
        colors *= shade[..., None]
    return Image.fromarray(np.clip(np.rint(pixels), 0, 255).astype(np.uint8))


def render_wind(sprite: Image.Image, wind: dict, index: int, count: int) -> tuple[Image.Image, int, int]:
    """Deform an isolated RGBA cutout, returning a padded patch and its signed origin."""
    sprite = sprite.convert("RGBA")
    bounds = sprite.getchannel("A").getbbox()
    if bounds is None:
        return Image.new("RGBA", (1, 1)), 0, 0

    root_x, root_y = wind["root"]
    tip_x, tip_y = wind["tip"]
    axis_x, axis_y = tip_x - root_x, tip_y - root_y
    length = hypot(axis_x, axis_y)
    if not isfinite(length) or length == 0:
        raise ValueError("wind.root and wind.tip must define a finite, nonzero axis")
    axis_x, axis_y = axis_x / length, axis_y / length
    cross_x, cross_y = -axis_y, axis_x
    environment = shared_wind(wind)
    dir_x, dir_y = environment.direction if environment else wind.get("direction", (1, 0))
    direction_length = hypot(dir_x, dir_y)
    if not isfinite(direction_length) or direction_length == 0:
        raise ValueError("wind.direction must be finite and nonzero")
    along = (axis_x * dir_x + axis_y * dir_y) / direction_length
    across = (cross_x * dir_x + cross_y * dir_y) / direction_length

    amplitude = float(wind["amplitude_px"])
    if not isfinite(amplitude) or amplitude <= 0:
        raise ValueError("wind.amplitude_px must be finite and positive")
    weight = float(wind.get("weight", 0.35))
    if not 0 <= weight <= 1:
        raise ValueError("wind.weight must be between 0 and 1")
    material = wind.get("material")
    if material not in ("wood", "cloth"):
        raise ValueError("wind.material must be wood or cloth")
    motion = _wood_motion if material == "wood" else _cloth_motion
    free_length = length
    if "attachment_edge" in wind:
        if material != "cloth":
            raise ValueError("attachment_edge applies to cloth")
        edge = _cloth_attachment(wind["attachment_edge"], root_x, root_y, axis_x, axis_y, length)
        free_length = edge.fall
        motion = partial(_hanging_cloth_motion, edge)
    cycles = environment.cycles if environment else wind.get("cycles", 1)
    if type(cycles) is not int or cycles < 1:
        raise ValueError("wind.cycles must be a positive integer")
    phase = float(wind.get("phase", 0))
    if not isfinite(phase):
        raise ValueError("wind.phase must be finite")
    if count <= 0:
        raise ValueError("Wind frame count must be positive")

    # Extreme amplitudes would collapse folds and make the inverse multi-valued.
    amplitude = min(amplitude, free_length * 0.28)
    frame = index % count
    if environment is None:
        clock = tau * frame / count
        angle = tau * ((cycles * frame) % count / count + phase % 1)
        angle += 0.18 * sin(clock - 0.38)
        gust = 0.86 + 0.15 * cos(clock - 0.70) + 0.07 * sin(2 * clock + 0.40)
        amplitude *= gust
    elif environment.intensity == 0:
        return sprite, 0, 0
    else:
        angle = environment.angle(frame / count, phase)
        amplitude *= environment.intensity
    directed = environment is not None

    pad = ceil(1.25 * amplitude) + 3
    left, top, right, bottom = bounds
    out_x, out_y = left - pad, top - pad
    y, x = np.ogrid[out_y:bottom + pad, out_x:right + pad]
    x = x.astype(np.float32) - root_x
    y = y.astype(np.float32) - root_y
    target_axial = x * axis_x + y * axis_y
    target_cross = x * cross_x + y * cross_y
    axial, cross = target_axial, target_cross

    # Invert the displacement on the cropped pixel grid. Rigid samples are exact
    # from the first iteration, while the delayed surfaces converge progressively.
    for _ in range(7):
        ds, dn, _ = motion(axial, cross, length, amplitude, weight, angle, along, across, directed)
        axial = target_axial - ds
        cross = target_cross - dn
    _, _, shade = motion(axial, cross, length, amplitude, weight, angle, along, across, directed)
    sample_x = (root_x - left) + axial * axis_x + cross * cross_x
    sample_y = (root_y - top) + axial * axis_y + cross * cross_y
    return _sample_rgba(sprite.crop(bounds), sample_x, sample_y, shade), out_x, out_y

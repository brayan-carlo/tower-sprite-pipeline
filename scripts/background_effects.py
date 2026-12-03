"""Deterministic, native-pixel foreground patches for painted backgrounds."""

from __future__ import annotations

from math import ceil, cos, isfinite, pi, sin, tau
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from background_scenery import read_recipe_png


def _number(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError(f'{field} requires a finite number')
    return value


def _point(value, field):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f'{field} requires a pair of pixel coordinates')
    return tuple(_number(component, field) for component in value)


def _points(value, field, minimum=3):
    if not isinstance(value, (list, tuple)) or len(value) < minimum:
        raise ValueError(f'{field} requires at least {minimum} points')
    return [_point(item, field) for item in value]


def _extent(value, field, *, floor=0):
    number = _number(value, field)
    if number < floor:
        raise ValueError(f'{field} must be at least {floor}')
    return number


def _angle(layer, time, default=1):
    cycles = _extent(layer.get('cycles', default), 'cycles', floor=1)
    if cycles != int(cycles):
        raise ValueError('cycles must be a whole number for a seamless loop')
    return tau * (cycles * time + _number(layer.get('phase', 0), 'phase'))


def _bounds(base, points, pad=0):
    xs, ys = zip(*points)
    return (max(0, int(min(xs) // 1) - pad), max(0, int(min(ys) // 1) - pad),
            min(base.width, ceil(max(xs)) + pad + 1),
            min(base.height, ceil(max(ys)) + pad + 1))


def _local(points, box):
    return [(x - box[0], y - box[1]) for x, y in points]


def _mask(size, box, polygon, holes=()):
    mask = Image.new('L', size)
    draw = ImageDraw.Draw(mask)
    draw.polygon(_local(polygon, box), fill=255)
    for hole in holes:
        draw.polygon(_local(hole, box), fill=0)
    return mask


def _feather(mask, radius):
    if radius == 0:
        return mask
    return ImageChops.multiply(mask, mask.filter(ImageFilter.GaussianBlur(radius)))


def _masked_patch(patch, box):
    occupied = patch.getchannel('A').getbbox()
    if occupied is None:
        return None
    return patch.crop(occupied), box[0] + occupied[0], box[1] + occupied[1]


def _finish_patch(result, original, box, coverage):
    different = ImageChops.difference(result.convert('RGB'), original.convert('RGB'))
    red, green, blue = different.split()
    changed = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    changed = ImageChops.lighter(changed, ImageChops.difference(result.getchannel('A'), original.getchannel('A')))
    changed = ImageChops.multiply(coverage.point(_opaque_if_visible), changed.point(_opaque_if_visible))
    result.putalpha(ImageChops.multiply(result.getchannel('A'), changed))
    return _masked_patch(result, box)


def _opaque_if_visible(value):
    return 255 if value else 0


def _prepare_clone(base, box, original, description, polygon, feather, holes=()):
    mask = _mask(original.size, box, polygon, holes)
    if feather:
        mask = _feather(mask, feather)
    dx, dy = _point(description.get('clean_offset'), 'clean_offset')
    sample = base.transform(original.size, Image.Transform.AFFINE,
                            (1, 0, box[0] + dx, 0, 1, box[1] + dy),
                            resample=Image.Resampling.BILINEAR)
    sample_mask = ImageChops.multiply(mask, sample.getchannel('A'))
    return Image.composite(sample, original, sample_mask), mask


def _water(base, layer, time, recipe_dir):
    polygon = _points(layer.get('mask'), 'water.mask')
    holes = [_points(hole, 'water.holes') for hole in layer.get('holes', [])]
    amplitude = _extent(layer.get('amplitude_px', 2.0), 'amplitude_px')
    feather = _extent(layer.get('feather_px', 4.0), 'feather_px')
    angle = _angle(layer, time, 2)
    flow_x, flow_y = _point(layer.get('flow_px', [7, 0]), 'water.flow_px')
    box = _bounds(base, polygon, ceil(amplitude + feather) + 2)
    if box[0] >= box[2] or box[1] >= box[3]:
        return None
    original = base.crop(box)
    mask = _mask(original.size, box, polygon, holes)
    if 'mask_image' in layer:
        wet = read_recipe_png(Path(recipe_dir).resolve(), layer['mask_image'])
        if wet.size != base.size or wet.mode not in ('1', 'L'):
            raise ValueError('water.mask_image must be a map-sized grayscale PNG')
        mask = ImageChops.multiply(mask, wet.crop(box).convert('L'))
    if 'current' in layer:
        from background_current import render_current
        mask = _feather(mask, feather)
        water = render_current(original, mask, box, layer['current'], angle / tau)
        return _finish_patch(Image.composite(water, original, mask), original, box, mask)
    if amplitude:
        # Keep samples from crossing a dock plank or reed exclusion, even during the swell.
        radius = max(1, ceil(amplitude))
        mask = _feather(mask.filter(ImageFilter.MinFilter(2 * radius + 1)), feather)

    width, height = original.size

    def sample(x, y):
        dx = amplitude * (0.76 * sin(y / 13 + x / 53 + angle) + 0.24 * cos(y / 7 - angle))
        dy = amplitude * 0.46 * sin(x / 26 + y / 31 - angle)
        return min(width, max(0, x + dx)), min(height, max(0, y + dy))

    mesh = []
    for top in range(0, height, 9):
        for left in range(0, width, 12):
            right, bottom = min(left + 12, width), min(top + 9, height)
            quad = (*sample(left, top), *sample(left, bottom),
                    *sample(right, bottom), *sample(right, top))
            mesh.append(((left, top, right, bottom), quad))
    water = original.transform(original.size, Image.Transform.MESH, mesh, Image.Resampling.BICUBIC)

    ripples = Image.new('RGBA', original.size)
    draw = ImageDraw.Draw(ripples)
    for mark in layer.get('ripples', []):
        x, y = _point(mark.get('center'), 'ripples.center')
        length = _extent(mark.get('length', 12), 'ripples.length', floor=1)
        age = (angle / tau + _number(mark.get('phase', 0), 'ripples.phase')) % 1
        fade = sin(pi * age) ** 2
        opacity = round(20 * fade)
        x = x - box[0] + flow_x * age
        y = y - box[1] + flow_y * age
        end = x + length * (0.70 + 0.30 * fade)
        draw.line(((round(x), round(y)), (round(end), round(y))), fill=(117, 123, 118, opacity))
    water.alpha_composite(ripples)
    blended = Image.composite(water, original, mask)
    return _finish_patch(blended, original, box, mask)


def _wind(base, layer, time, _recipe_dir):
    from background_environment import shared_wind, wind_pressure

    points = _points(layer.get('mask'), 'wind.mask')
    holes = [_points(hole, 'wind.holes') for hole in layer.get('holes', [])]
    anchor = _point(layer.get('anchor'), 'wind.anchor')
    tip = _point(layer.get('bend_from', min(points, key=lambda point: point[1])), 'wind.bend_from')
    sway = _extent(layer.get('sway_px', 4.0), 'sway_px')
    feather = _extent(layer.get('feather_px', 0.8), 'feather_px')
    environment = shared_wind(layer)
    if environment is None:
        wave = _angle(layer, time)
        displacement = sway * sin(wave) * (0.93 + 0.07 * sin(wave + 0.4))
        if abs(displacement) < 0.0001:
            return None
    else:
        wave = environment.angle(time, _number(layer.get('phase', 0), 'phase'))
        sway *= environment.intensity
        displacement = sway * wind_pressure(sin(wave))

    dx, dy = tip[0] - anchor[0], tip[1] - anchor[1]
    squared_length = dx * dx + dy * dy
    if squared_length <= sway * sway:
        raise ValueError('wind.bend_from must be farther from the anchor than sway_px')
    if environment is not None and environment.intensity == 0:
        # The painted material is already visible at rest on the base.
        return Image.new('RGBA', (1, 1)), 0, 0
    box = _bounds(base, points, 2 + ceil(sway + feather))
    if box[0] >= box[2] or box[1] >= box[3]:
        return None
    original = base.crop(box)
    clean, source = _prepare_clone(base, box, original, layer, points, feather, holes)
    branch = original.copy()
    branch.putalpha(ImageChops.multiply(source, original.getchannel('A')))

    anchor_x, anchor_y = _local([anchor], box)[0]
    anchor_x, anchor_y = anchor_x + 0.5, anchor_y + 0.5
    mx, my = displacement * dx / squared_length, displacement * dy / squared_length
    if environment is None:
        inverse = (1 / (1 + mx), -my / (1 + mx), (mx * anchor_x + my * anchor_y) / (1 + mx), 0, 1, 0)
    else:
        x, y = environment.direction
        # Invert the rank-one shear along the screen direction, keeping the anchor fixed.
        determinant = 1 + x * mx + y * my
        rx, ry = mx / determinant, my / determinant
        offset = rx * anchor_x + ry * anchor_y
        inverse = (1 - x * rx, -x * ry, x * offset, -y * rx, 1 - y * ry, y * offset)
    moved = branch.transform(original.size, Image.Transform.AFFINE, inverse, Image.Resampling.BICUBIC)
    if holes:
        allowed = Image.new('L', original.size, 255)
        draw = ImageDraw.Draw(allowed)
        for hole in holes:
            draw.polygon(_local(hole, box), fill=0)
        moved.putalpha(ImageChops.multiply(moved.getchannel('A'), allowed))
    clean.alpha_composite(moved)
    return _finish_patch(clean, original, box, ImageChops.lighter(source, moved.getchannel('A')))


def _cubic(start, handle1, handle2, end, positions=10):
    for i in range(positions + 1):
        t = i / positions
        s = 1 - t
        yield tuple(s ** 3 * start[axis] + 3 * s * s * t * handle1[axis] +
                    3 * s * t * t * handle2[axis] + t ** 3 * end[axis] for axis in range(2))


def _flame(draw, x, y, width, height, lean, flame_color):
    left = (x - width * 0.50, y - height * 0.12)
    tip = (x + lean, y - height)
    right = (x + width * 0.49, y - height * 0.10)
    flame = [*list(_cubic(left, (x - width * 0.45, y - height * 0.56),
                          (tip[0] - width * 0.02, y - height * 0.61), tip)),
             *list(_cubic(tip, (tip[0] + width * 0.16, y - height * 0.61),
                          (x + width * 0.35, y - height * 0.62), right)),
             *list(_cubic(right, (x + width * 0.36, y + height * 0.12),
                          (x - width * 0.36, y + height * 0.12), left))]
    draw.polygon(flame, fill=flame_color)


_FIRE_COLORS = ((143, 69, 26, 178), (223, 131, 47, 225), (253, 193, 103, 245))


def _fire(base, layer, time, _recipe_dir):
    x, y = _point(layer.get('anchor'), 'fire.anchor')
    width = _extent(layer.get('width'), 'fire.width', floor=1)
    height = _extent(layer.get('height'), 'fire.height', floor=1)
    glow = _extent(layer.get('glow_radius', width * 0.8), 'glow_radius')
    embers = _extent(layer.get('embers', 0), 'embers')
    wave = _angle(layer, time, 3)
    source_mask = _points(layer['source_mask'], 'fire.source_mask') if 'source_mask' in layer else []
    radius = 4 + ceil(max(width * 2, height * 1.9, glow * 2))
    box = _bounds(base, [(x, y), *source_mask], radius)
    if box[0] >= box[2] or box[1] >= box[3]:
        return None
    original = base.crop(box)
    result = original.copy()
    source = Image.new('L', original.size)
    if source_mask:
        feather = _extent(layer.get('feather_px', 0.55), 'feather_px')
        result, source = _prepare_clone(base, box, original, layer, source_mask, feather)

    scale = 4
    local_x, local_y = _local([(x, y)], box)[0]
    x, y = local_x * scale, local_y * scale
    width, height, glow = width * scale, height * scale, glow * scale
    large_size = original.width * scale, original.height * scale
    glow_image = Image.new('RGBA', large_size)
    if glow:
        glow_alpha = round(18 + 7 * sin(wave))
        ImageDraw.Draw(glow_image).ellipse((x - glow, y - glow * 0.68, x + glow, y + glow * 0.26),
                                          fill=(186, 107, 36, glow_alpha))
        glow_image = glow_image.filter(ImageFilter.GaussianBlur(glow * 0.42))

    flame = Image.new('RGBA', large_size)
    palette = layer.get('palette', _FIRE_COLORS)
    if len(palette) != 3 or any(len(color) != 4 for color in palette):
        raise ValueError('fire.palette requires three RGBA colors')
    flicker = 0.93 + 0.18 * sin(wave) + 0.10 * cos(2 * wave + pi / 3)
    lean = width * (0.25 * sin(wave + 0.9) + 0.15 * cos(wave * 2))
    offsets = ((0, 1.08, 1), (0.03, 0.68, 0.86), (-0.035, 0.36, 0.57))
    for index, (offset, breadth, rise) in enumerate(offsets):
        color = tuple(palette[index])
        stroke = Image.new('RGBA', large_size)
        _flame(ImageDraw.Draw(stroke), x + width * offset, y, width * breadth,
               height * flicker * rise, lean * rise, color)
        flame.alpha_composite(stroke)

    draw = ImageDraw.Draw(flame)
    for index in range(min(int(embers), 12)):
        age = (time * 2 + index * 0.618) % 1
        ember_y = y - height * (0.56 + 1.25 * age)
        ember_x = x + width * (0.24 * sin(wave + index * 3) + 0.5 * age)
        alpha = round(75 * sin(pi * age) ** 2)
        draw.ellipse((ember_x, ember_y, ember_x + scale, ember_y + scale), fill=(226, 145, 55, alpha))
    glow_image.alpha_composite(flame)
    glow_image = glow_image.resize(original.size, Image.Resampling.LANCZOS)
    result.alpha_composite(glow_image)
    return _finish_patch(result, original, box, ImageChops.lighter(source, glow_image.getchannel('A')))


def _spline(points, position):
    where = position * (len(points) - 1)
    index = min(len(points) - 2, int(where))
    if len(points) == 2:
        return tuple(a + (b - a) * position for a, b in zip(*points))
    t = where - index
    a, b = points[max(0, index - 1)], points[index]
    c, d = points[index + 1], points[min(len(points) - 1, index + 2)]
    return tuple(0.5 * ((2 * p1) + (-p0 + p2) * t +
                         (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t +
                         (-p0 + 3 * p1 - 3 * p2 + p3) * t * t * t)
                 for p0, p1, p2, p3 in zip(a, b, c, d))


def _fauna(base, layer, time, recipe_dir):
    sprites = layer.get('sprites')
    if not isinstance(sprites, list) or not sprites or any(not isinstance(name, str) for name in sprites):
        raise ValueError('fauna.sprites requires at least one PNG path')
    points = _points(layer.get('path'), 'fauna.path', minimum=2)
    start, end = _point(layer.get('active', [0, 1]), 'fauna.active')
    if not 0 <= start < end <= 1:
        raise ValueError('fauna.active requires 0 <= start < end <= 1')
    if not start <= time < end:
        return None

    position = (time - start) / (end - start)
    flaps = _extent(layer.get('flap_cycles', 4), 'flap_cycles')
    phase = _number(layer.get('phase', 0), 'phase')
    index = int(((position * flaps + phase) % 1) * len(sprites))
    glide_pose = layer.get('glide_pose', 0)
    for interval in layer.get('glides', []):
        glide_start, glide_end = _point(interval, 'fauna.glides')
        if not 0 <= glide_start < glide_end <= 1 or not isinstance(glide_pose, int) or not 0 <= glide_pose < len(sprites):
            raise ValueError('fauna.glides requires valid intervals and a glide_pose sprite index')
        if glide_start <= position < glide_end:
            index = glide_pose
            break
    with Image.open(recipe_dir / sprites[index]) as source:
        sprite = source.convert('RGBA')
    if layer.get('flip_x', False):
        sprite = ImageOps.mirror(sprite)
    scale = _extent(layer.get('scale', 1.0), 'scale', floor=0.001)
    if scale != 1:
        size = max(1, round(sprite.width * scale)), max(1, round(sprite.height * scale))
        sprite = sprite.resize(size, Image.Resampling.LANCZOS)

    x, y = _spline(points, position)
    bob = _extent(layer.get('bob_px', 0), 'bob_px')
    y += bob * sin(tau * (position * flaps + phase + 0.1))
    x, y = round(x - sprite.width / 2), round(y - sprite.height / 2)
    left, top = max(0, x), max(0, y)
    right, bottom = min(base.width, x + sprite.width), min(base.height, y + sprite.height)
    if left >= right or top >= bottom:
        return None
    clipped = sprite.crop((left - x, top - y, right - x, bottom - y))
    return _masked_patch(clipped, (left, top, right, bottom))


_RENDERERS = {'water': _water, 'wind': _wind, 'fire': _fire, 'fauna': _fauna}


def render_layer(base: Image.Image, layer: dict, index: int, count: int, recipe_dir: Path):
    """Return a compositable RGBA patch at native coordinates, or None when invisible."""
    if count < 1:
        raise ValueError('frame count must be positive')
    kind = layer.get('kind')
    if not isinstance(kind, str) or kind not in _RENDERERS:
        raise ValueError(f'unsupported background layer kind: {kind!r}')
    return _RENDERERS[kind](base, layer, (index % count) / count, recipe_dir)

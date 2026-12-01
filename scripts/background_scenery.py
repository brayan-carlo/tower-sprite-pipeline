"""Isolated scenery, its restored ground and native pixel placement."""
from dataclasses import dataclass
from pathlib import Path

from PIL import Image


def _recipe_path(root, value):
    if not isinstance(value, str):
        raise ValueError("Expected a PNG path relative to the recipe")
    relative = Path(value)
    resource = (root / relative).resolve()
    if relative.anchor or ".." in relative.parts or not resource.is_relative_to(root):
        raise ValueError("Scenery art must stay under the recipe directory")
    return resource


def _open_png(resource):
    with Image.open(resource) as image:
        if image.format != "PNG" or getattr(image, "is_animated", False):
            raise ValueError(f"Expected a single PNG: {resource.name}")
        return image.copy()


def read_recipe_png(root, value):
    return _open_png(_recipe_path(root, value))


def _intersects_canvas(bounds, origin, canvas):
    if not bounds:
        return False
    x, y = origin
    return (x + bounds[0] < canvas[0] and y + bounds[1] < canvas[1]
            and x + bounds[2] > 0 and y + bounds[3] > 0)


def _pose_art(layer, root, origin, canvas):
    names = layer["poses"]
    if (not isinstance(names, list) or len(names) < 2
            or "image" in layer or "wind" in layer):
        raise ValueError("Scenery poses need at least two PNGs, in place of image or wind")
    cycles = layer.get("pose_cycles", 1)
    if type(cycles) is not int or cycles < 1:
        raise ValueError("pose_cycles must be a positive integer")
    paths = []
    first = None
    visible = False
    for name in names:
        path = _recipe_path(root, name)
        pose = _open_png(path).convert("RGBA")
        if first is None:
            first = pose
        elif pose.size != first.size:
            raise ValueError("All scenery poses must share a canvas and origin")
        bounds = pose.getchannel("A").getbbox()
        visible |= _intersects_canvas(bounds, origin, canvas)
        paths.append(path if bounds else None)
    if not visible:
        raise ValueError(f"Empty or off-map scenery: {layer['id']}")
    return first, tuple(paths), cycles


@dataclass
class Scenery:
    sprite: Image.Image
    origin: tuple[int, int]
    underlay: Image.Image | None
    underlay_mask: Image.Image | None
    wind: dict | None
    poses: tuple[Path | None, ...] = ()
    pose_cycles: int = 1

    @property
    def is_static(self):
        return self.wind is None and not self.poses

    @classmethod
    def load(cls, layer, directory, canvas):
        root = directory.resolve()
        origin = layer.get("origin")
        if not isinstance(origin, list) or len(origin) != 2 or any(type(v) is not int for v in origin):
            raise ValueError("A scenery origin must contain two pixel coordinates")
        x, y = origin
        poses, cycles = (), 1
        if "poses" in layer:
            sprite, poses, cycles = _pose_art(layer, root, origin, canvas)
        else:
            if "pose_cycles" in layer:
                raise ValueError("pose_cycles requires scenery poses")
            sprite = read_recipe_png(root, layer.get("image")).convert("RGBA")
            if not _intersects_canvas(sprite.getchannel("A").getbbox(), origin, canvas):
                raise ValueError(f"Empty or off-map scenery: {layer['id']}")
        underlay = mask = None
        if "underlay" in layer:
            underlay = read_recipe_png(root, layer["underlay"]).convert("RGBA")
            if underlay.size != sprite.size:
                raise ValueError("Scenery and underlay must occupy the same rectangle")
        if "underlay_mask" in layer:
            mask = read_recipe_png(root, layer["underlay_mask"])
            if underlay is None or mask.size != sprite.size or mask.mode not in ("1", "L"):
                raise ValueError("underlay_mask requires a matching single-channel PNG and underlay")
        wind = layer.get("wind")
        if "wind" in layer and (not isinstance(wind, dict) or not wind):
            raise ValueError("Scenery wind requires a material and its attachment")
        return cls(sprite, (x, y), underlay, mask, wind, poses, cycles)

    def uncover(self, ground):
        if self.underlay is None:
            return
        if self.underlay_mask is None:
            ground.alpha_composite(self.underlay, self.origin)
        else:
            ground.paste(self.underlay, self.origin, self.underlay_mask)

    def frame(self, index, count):
        x, y = self.origin
        if self.poses:
            steps = len(self.poses) * self.pose_cycles
            if count < steps:
                raise ValueError(f"The scene needs at least {steps} steps to show every scenery pose")
            path = self.poses[(index * steps // count) % len(self.poses)]
            return None if path is None else (_open_png(path).convert("RGBA"), x, y)
        if self.wind is None:
            return self.sprite, x, y
        from background_wind import render_wind
        patch, dx, dy = render_wind(self.sprite, self.wind, index, count)
        return patch, x + dx, y + dy

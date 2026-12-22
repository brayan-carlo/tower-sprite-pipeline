"""Render a sample walk in eight directions using only NumPy and Pillow.

Each solid is a 3D ellipsoid attached to a bone or spanning two joints.
The example uses the public motion tracks. No character mesh is needed.
"""
import argparse
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from humanoid_sheets import HEADINGS, export_sheet


def camera(azimuth, elevation):
    a, b = np.radians([azimuth, elevation])
    c, s, h, v = np.cos(a), np.sin(a), np.cos(b), np.sin(b)
    return np.array([[c, s, 0], [s*v, -c*v, -h], [s*h, -c*h, v]])


class View:
    """Orthographic depth buffer with a key light above the left shoulder."""

    def __init__(self, azimuth, elevation, size, scale, pivot):
        self.rotation = camera(azimuth, elevation)
        self.scale = scale
        self.pivot = np.array(pivot)
        self.rgba = np.zeros((size, size, 4), dtype=np.uint8)
        self.depth = np.full((size, size), -np.inf)

    def solid(self, center, axes, radii, color):
        # Solve the front intersection of each camera ray with the transformed sphere.
        pos = self.rotation @ center * self.scale
        pos[:2] += self.pivot
        basis = self.rotation @ axes * np.asarray(radii) * self.scale
        shape = np.linalg.inv(basis @ basis.T)
        extent = np.linalg.norm(basis[:2], axis=1)
        x0, y0 = np.maximum(0, np.floor(pos[:2] - extent)).astype(int)
        x1, y1 = np.minimum(len(self.depth), np.ceil(pos[:2] + extent)).astype(int)
        if x1 <= x0 or y1 <= y0:
            return
        y, x = np.mgrid[y0:y1, x0:x1]
        xy = np.stack((x + .5 - pos[0], y + .5 - pos[1]), axis=-1)
        a = shape[2, 2]
        b = xy @ shape[:2, 2]
        disc = b*b - a*((xy @ shape[:2, :2] * xy).sum(-1) - 1)
        dz = (np.sqrt(np.maximum(0, disc)) - b)/a
        depth = self.depth[y0:y1, x0:x1]
        hit = (disc >= 0) & (pos[2] + dz > depth)
        if not hit.any():
            return
        depth[hit] = pos[2] + dz[hit]
        normals = np.column_stack((xy[hit], dz[hit])) @ shape
        normals /= np.linalg.norm(normals, axis=1)[:, None]
        light = np.maximum(0, normals @ np.array([-.48, -.72, .5]))
        glow = np.maximum(0, normals @ np.array([-.28, -.43, .858]))**26
        rim = np.clip(normals[:, 0], 0, 1)**4
        rgb = (np.array(color) * (.48 + .65*light[:, None])
               + 63*glow[:, None] + rim[:, None]*[23, 53, 64])
        self.rgba[y0:y1, x0:x1][hit] = np.column_stack((np.clip(rgb, 0, 255),
                                                        np.full(len(rgb), 255)))


def renderer(motion):
    ink, joint = (26, 42, 60), (57, 76, 92)
    jade, gold, ivory = (27, 146, 140), (239, 146, 55), (236, 226, 193)

    def draw(tick, azimuth, elevation, size, pixels_per_cm, pivot):
        view = View(azimuth, elevation, size*2, pixels_per_cm*2, np.array(pivot)*2)

        def part(bone, offset, radii, color):
            frame = motion[bone][tick]
            view.solid((frame @ [*offset, 1])[:3], frame[:3, :3], radii, color)

        def link(start, end, radius, color, lo=0., hi=1.):
            a, b = (motion[key][tick, :3, 3] for key in (start, end))
            axis = b - a
            length = np.linalg.norm(axis)
            unit = axis/length
            ref = np.eye(3)[np.argmin(abs(unit))]
            side = np.cross(unit, ref)
            side /= np.linalg.norm(side)
            basis = np.column_stack((side, np.cross(unit, side), unit))
            view.solid(a + (lo+hi)*axis/2, basis,
                       [radius, radius, (hi-lo)*length/2 + 2.5], color)

        part("pelvis", (0, 0, 2), (17, 12, 13), ink)
        part("lumbar", (0, 0, 8), (14, 11, 15), joint)
        part("pelvis", (0, 0, 8), (16, 12.5, 5), gold)
        part("chest", (0, 0, 20), (21, 15, 23), jade)
        part("chest", (0, -13, 23), (9, 4, 10), ivory)
        part("chest", (0, -16, 23), (5, 2, 5), gold)
        part("neck", (0, 0, 1), (12, 11, 7), ink)
        part("head", (0, 1, 8), (14, 14, 15), ivory)
        part("head", (0, -7, 8), (13, 10, 9), ink)
        part("head", (0, 0, 23), (3, 10, 4), gold)
        for side, sign in (("L", 1), ("R", -1)):
            arm, forearm, hand, thigh, shin, foot, toes = [
                name+"."+side for name in ("arm", "forearm", "hand", "thigh", "shin", "foot", "toes")]
            part("head", (sign*13, 0, 8), (3, 6, 6), jade)
            part("head", (sign*5, -16, 9), (2.3, 1.5, 3.5), (247, 201, 99))
            link(arm, forearm, 6.5, joint)
            part(arm, (0, 0, -2), (10, 11, 10), gold if side == "R" else ivory)
            part(forearm, (0, 0, 0), (6, 6, 6), ink)
            link(forearm, hand, 7, jade, .12, .96)
            part(hand, (0, 0, -3), (6, 8, 8), ink)
            link(thigh, shin, 9, joint)
            link(thigh, shin, 9.8, ivory, .08, .77)
            part(shin, (0, 0, 0), (8, 8, 8), ink)
            link(shin, foot, 7, ink)
            link(shin, foot, 9, jade, .14, .81)
            part(foot, (0, -2, -3), (7, 10, 7), ink)
            part(toes, (0, 0, -2), (7.5, 10, 5), joint)
        return Image.fromarray(view.rgba).resize((size, size), Image.Resampling.LANCZOS)
    return draw


def build(track, output):
    with np.load(track, allow_pickle=False) as src:
        motion = dict(src)
    if str(motion["action"]) != "walk" or len(motion["pelvis"]) != 62:
        raise ValueError("Use the included 62-sample walk profile")
    output.mkdir(parents=True, exist_ok=False)
    draw = renderer(motion)
    size = 192
    poses = []
    for j, direction in enumerate(HEADINGS):
        sheet = export_sheet(motion, draw, output, direction, elevation=22,
                             size=size, pixels_per_cm=.83, pivot=(96, 162))
        with Image.open(output/sheet["meta"]["image"]) as page:
            for i, pose in enumerate(sheet["frames"]):
                if not j:
                    poses.append(Image.new("RGB", (size*4, size*2), "#e8f0ed"))
                frame, bounds = poses[i], pose["frame"]
                left, top = j%4*size, j//4*size
                x, y = bounds["x"], bounds["y"]
                sprite = page.crop((x, y, x+size, y+size))
                ground = ImageDraw.Draw(frame)
                ground.ellipse((left+43, top+144, left+149, top+180), fill="#d5e3df")
                ground.ellipse((left+63, top+151, left+129, top+173), fill="#becfce")
                frame.paste(sprite, (left, top), sprite)
    ticks = np.array([f["tick"] for f in sheet["frames"]] + [len(motion["pelvis"])])
    times = np.rint(100*ticks/float(motion["fps"])).astype(int)
    poses[0].save(output/"walk.gif", save_all=True, append_images=poses[1:],
                  duration=(np.diff(times)*10).tolist(), loop=0, optimize=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("track", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.track, args.output)

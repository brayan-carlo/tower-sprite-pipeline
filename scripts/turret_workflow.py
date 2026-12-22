"""Load, validate and play a tower_turret_v1 sprite package using Pillow."""
import argparse
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath

from PIL import Image

from turret_combat import CombatClock, DIRECTIONS, PHASES


@dataclass
class Package:
    spec: dict
    images: dict
    directory: Path | None = None


def _check(condition, field):
    if not condition:
        raise ValueError(f"Valor inválido en {field}")


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _point(value, size, field):
    _check(isinstance(value, list) and len(value) == 2 and
           all(_number(v) and 0 <= v < limit for v, limit in zip(value, size)),
           f"{field} ({value}, lienzo {list(size)})")


def load_package(directory):
    return load_recipe(Path(directory) / "torreta.json")


def load_recipe(recipe):
    """Load loose authoring files or a published manifest under the same contract."""
    return _load_recipe(recipe, with_views=True)


def load_articulation_inputs(directory):
    """Validate the retained art for a bake; generated views may be missing or out of date."""
    return _load_recipe(Path(directory) / "torreta.json", with_views=False).spec


def _load_recipe(recipe, *, with_views):
    recipe = Path(recipe).resolve()
    root = recipe.parent
    images = {}

    def local_file(name):
        _check(isinstance(name, str) and name, "ruta de archivo")
        portable = PureWindowsPath(name)
        _check(not portable.anchor and ".." not in portable.parts and "\\" not in name, "ruta relativa")
        path = (root / name).resolve()
        _check(path.is_relative_to(root), name)
        return path

    def png(name, size=None):
        path = local_file(name)
        _check(path.suffix.lower() == ".png", name)
        if name not in images:
            with Image.open(path) as opened:
                _check(opened.format == "PNG" and not opened.is_animated, name)
                images[name] = opened.convert("RGBA")
        if size:
            _check(images[name].size == tuple(size), f"{name} size")
        return images[name]

    try:
        spec = json.loads(recipe.read_text(encoding="utf-8-sig"))
        _check(spec["schema"] == "tower_turret_v1", "schema")
        if "source" in spec:
            source = spec["source"]
            with local_file(source["file"]).open("rb") as original:
                digest = hashlib.file_digest(original, "sha256").hexdigest()
            _check(isinstance(source["sha256"], str) and digest == source["sha256"].lower(), "source.sha256")
        _check(isinstance(spec["id"], str) and spec["id"].strip(), "id")
        size = spec["size"]
        _check(isinstance(size, list) and len(size) == 2 and
               all(type(v) is int and v > 0 for v in size), "size")
        for anchor in ("ground", "pivot"):
            _point(spec[anchor], size, anchor)
        png(spec["base"], size)
        if spec.get("front") is not None:
            png(spec["front"], size)
        _check(spec["initial_direction"] in DIRECTIONS, "initial_direction")
        _check(set(spec["timing_ms"]) == set(PHASES), "timing_ms")
        _check(all(type(t) is int and t > 0 for t in spec["timing_ms"].values()), "timing_ms")
        _check(isinstance(spec["ambient"], list), "ambient")
        seen = set()
        for layer in spec["ambient"]:
            _check(isinstance(layer["id"], str) and layer["id"] and layer["id"] not in seen, "ambient.id")
            seen.add(layer["id"])
            _check(layer["plane"] in ("front", "back"), "ambient.plane")
            if "direction" in layer:
                _check(isinstance(layer["direction"], str) and layer["direction"] in DIRECTIONS,
                       "ambient.direction")
            _check(type(layer["frame_ms"]) is int and layer["frame_ms"] > 0, "ambient.frame_ms")
            _check(isinstance(layer["frames"], list) and layer["frames"], "ambient.frames")
            for file in layer["frames"]:
                png(file, size)
        if "ambient_review" in spec:
            from turret_ambient_review import validate_ambient_review
            validate_ambient_review(spec)
        if with_views:
            _check(set(spec["views"]) == set(DIRECTIONS), "views")
            for direction, view in spec["views"].items():
                _check(set(view) == set(PHASES), direction)
                for phase, poses in view.items():
                    _check(isinstance(poses, list) and poses, f"{direction}.{phase}")
                    for index, pose in enumerate(poses):
                        png(pose["file"], size)
                        _point(pose["socket"], size, f"{direction}.{phase}[{index}].socket")
                        _check(type(pose["loaded"]) is bool, "loaded")
                        if phase == "release":
                            _check(not pose["loaded"], f"{direction}.release[{index}].loaded")
                        _check(_number(pose.get("ammo_angle", 0)), "ammo_angle")
                        scale = pose.get("ammo_scale", 1)
                        _check(_number(scale) and scale > 0, "ammo_scale")
        projectile = spec["projectile"]
        art = png(projectile["file"])
        _check(art.getchannel("A").getbbox() is not None, "projectile.file sin píxeles visibles")
        _point(projectile["pivot"], art.size, "projectile.pivot")
        _check(type(projectile["rotates"]) is bool, "projectile.rotates")
        arc = projectile.get("arc_px", 0)
        _check(_number(arc) and arc >= 0, "projectile.arc_px")
        if spec.get("demo_enemy"):
            png(spec["demo_enemy"])
        if spec.get("demo_ground"):
            png(spec["demo_ground"])
        if with_views and "articulation_recipe" in spec:
            from turret_articulation_build import validate_baked_ammo
            validate_baked_ammo(root, spec)
    except (OSError, KeyError, TypeError, AttributeError, IndexError) as error:
        raise ValueError(f"Paquete inválido en {root} ({error})") from error
    return Package(spec, images, root)


def pose_at(spec, direction, phase, elapsed):
    poses = spec["views"][direction][phase]
    duration = spec["timing_ms"][phase]
    time = elapsed % duration if phase == "ready" else min(elapsed, duration - 1)
    return poses[int(time * len(poses) // duration)]


def paint_ammo(image, package, position, angle, scale=1):
    """Rotate the projectile art around its authored pivot; +degrees is clockwise."""
    projectile = package.spec["projectile"]
    art = package.images[projectile["file"]]
    px, py = projectile["pivot"]
    if scale != 1:
        art = art.resize((max(1, round(art.width * scale)), art.height), Image.Resampling.NEAREST)
        px *= scale
    if projectile["rotates"] and angle % 360:
        # Center on an odd canvas so the pivot pixel survives all eight directions.
        radius = math.ceil(math.hypot(max(px, art.width-px), max(py, art.height-py)))
        centered = Image.new("RGBA", (2*radius + 1, 2*radius + 1))
        centered.alpha_composite(art, (round(radius-px), round(radius-py)))
        art = centered.rotate(-angle, resample=Image.Resampling.NEAREST)
        px = py = radius
    image.alpha_composite(art, (round(position[0]-px), round(position[1]-py)))


def _ambient(image, package, plane, time_ms, direction, origin=(0,0)):
    for layer in package.spec["ambient"]:
        if layer["plane"] == plane and layer.get("direction", direction) == direction:
            frames = layer["frames"]
            frame = frames[time_ms // layer["frame_ms"] % len(frames)]
            image.alpha_composite(package.images[frame], origin)


def paint_front(image, package, time_ms, origin=(0,0), *, direction=None):
    front = package.spec.get("front")
    if front:
        image.alpha_composite(package.images[front], origin)
    _ambient(image, package, "front", time_ms,
             package.spec["initial_direction"] if direction is None else direction, origin)


def compose_tower(package, direction, phase, elapsed, time_ms, include_front=True):
    pose = pose_at(package.spec, direction, phase, elapsed)
    return compose_pose(package, direction, pose, time_ms, include_front)


def compose_pose(package, direction, pose, time_ms, include_front=True):
    """Draw an exact authored pose independently of the combat clock's millisecond resolution."""
    spec, images = package.spec, package.images
    image = images[spec["base"]].copy()
    _ambient(image, package, "back", time_ms, direction)
    image.alpha_composite(images[pose["file"]])
    if pose["loaded"]:
        paint_ammo(image, package, pose["socket"], pose.get("ammo_angle", DIRECTIONS.index(direction)*45),
                   pose.get("ammo_scale", 1))
    if include_front:
        paint_front(image, package, time_ms, direction=direction)
    return image


def compose_actors(canvas, tower, tower_xy, ground_y, enemy=None, feet=None, after_tower=None):
    def paint_enemy():
        canvas.alpha_composite(enemy, (round(feet[0] - enemy.width/2), round(feet[1] - enemy.height + 1)))

    if enemy is not None and feet[1] < ground_y:
        paint_enemy()
    canvas.alpha_composite(tower, tower_xy)
    if after_tower is not None:
        after_tower()
    if enemy is not None and feet[1] >= ground_y:
        paint_enemy()


def demo(package, directory):
    from turret_demo import export_demo
    return export_demo(package, Path(directory))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build")
    build.add_argument("source", type=Path)
    build.add_argument("recipe", type=Path)
    build.add_argument("destination", type=Path)
    articulate = commands.add_parser("articulate", help="Hornear piezas articuladas de una torreta en sus ocho vistas")
    articulate.add_argument("package", type=Path)
    articulate.add_argument("rig", type=Path)
    articulate.add_argument("destination", type=Path)
    commands.add_parser("validate").add_argument("package", type=Path)
    preview = commands.add_parser("demo")
    preview.add_argument("package", type=Path)
    preview.add_argument("destination", type=Path)
    review = commands.add_parser("review-ambient", help="Revisar los detalles ambientales en los dos GIF exportados")
    review.add_argument("package", type=Path)
    review.add_argument("demo", type=Path)
    depth = commands.add_parser("review-occlusion", help="Comprobar cruces de piezas detrás de un primer plano")
    depth.add_argument("package", type=Path)
    joints = commands.add_parser("review-articulation", help="Medir las piezas articuladas a escala de juego")
    joints.add_argument("package", type=Path)
    joints.add_argument("--art-scale", type=float, required=True)
    joints.add_argument("--details", type=Path)
    joints.add_argument("--crops", type=Path)
    unity = commands.add_parser("unity", help="Generar un .unitypackage con prefabs y una escena jugable")
    unity.add_argument("destination", type=Path)
    unity.add_argument("--layout", required=True, type=Path)
    unity.add_argument("--torretas", required=True, type=Path, nargs="+")
    args = parser.parse_args()
    try:
        if args.command == "articulate":
            from turret_articulation_build import bake_articulation
            print(bake_articulation(args.package,args.rig,args.destination))
            return
        if args.command == "unity":
            from turret_unity import export_unity
            print(export_unity(args.destination,args.layout,args.torretas))
            return
        if args.command == "build":
            from turret_build import build_package
            build_package(args.source, args.recipe, args.destination)
            print(args.destination)
            return
        if args.command == "review-articulation":
            from turret_articulation_review import review_articulation
            result = review_articulation(args.package, args.art_scale, details=args.details, crops=args.crops)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if not result["passed"]:
                parser.exit(1)
            return
        package = load_package(args.package)
        if args.command == "review-occlusion":
            from turret_depth_review import review_occlusion
            result=review_occlusion(package)
            print(json.dumps(result,ensure_ascii=False,indent=2))
            if not result["passed"]:
                parser.exit(1)
            return
        if args.command == "demo":
            demo(package, args.destination)
            print(args.destination)
        elif args.command == "review-ambient":
            from turret_ambient_review import review_ambient
            report = review_ambient(package, args.demo)
            print(json.dumps(report, indent=2))
            if not report["passed"]:
                parser.exit(1)
        else:
            print(f"{package.spec['id']}: 8 vistas, {len(package.images)} PNG verificados")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()

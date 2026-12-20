"""Inspect an exported map with each removable group hidden and verify reviewed controls."""
import argparse
from collections import defaultdict
from dataclasses import replace
from fnmatch import fnmatchcase
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import tempfile

from PIL import ImageChops

from background_export import compose_frame, load_scene
from background_scenery import read_recipe_png
from sheet_workflow_state import sha_file


def map_root(path):
    root = Path(path).resolve()
    if not (root / "escena.json").is_file():
        matches = list(root.glob("*/escena.json"))
        if len(matches) != 1:
            raise ValueError("Elegí la carpeta de un solo mapa con escena.json")
        root = matches[0].parent.resolve()
    return root


def open_map(root):
    root = map_root(root)
    unity = (root / "Sprites" / "fondo.png").is_file()
    if unity and (root / "fondo.png").exists():
        raise ValueError("Hay dos fondos posibles. Separá el paquete portable de la copia de Unity")
    return load_scene(root, unity_sprites=unity)


def fingerprint(root, scene):
    """Bind a repair to the exact manifest and source pixels, independent of the install path."""
    root = map_root(root)
    paths = {p.image for layer in scene.layers for p in layer.frames if p is not None}
    paths.add(root / "escena.json")
    paths.add(root / "fondo.png" if (root / "fondo.png").exists() else root / "Sprites" / "fondo.png")
    stamp = hashlib.sha256()
    for path in sorted(paths, key=lambda p: p.relative_to(root).as_posix()):
        stamp.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
        stamp.update(bytes.fromhex(sha_file(path)))
    return stamp.hexdigest()


def _ambient(scene):
    return {layer.identifier for layer in scene.layers if not layer.fauna}


def _groups(scene, groups):
    if not isinstance(groups, dict) or not groups:
        raise ValueError("isolation.groups requiere grupos de capas")
    ids = _ambient(scene)
    used = set()
    for name, members in groups.items():
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name):
            raise ValueError("Usá nombres de grupo en minúsculas, sin rutas")
        if (not isinstance(members, list) or not members or
                any(not isinstance(i, str) or i not in ids for i in members) or
                len(set(members)) != len(members) or used.intersection(members)):
            raise ValueError(f"Grupo {name} vacío, repetido o con capas desconocidas")
        used.update(members)
    return frozenset(used)


def _view(scene, hidden):
    return replace(scene, layers=tuple(layer for layer in scene.layers
                                       if not layer.fauna and layer.identifier not in hidden))


def _control(root, directory, name):
    if isinstance(name, str) and (directory / name).resolve().is_relative_to(root):
        raise ValueError("La referencia debe ser independiente del paquete que se revisa")
    return read_recipe_png(directory, name).convert("RGBA")


def _checks(scene, root, directory, checks, groups=None, evidence=None):
    """Match independent PNGs against exported bytes, keeping all unhidden siblings in the frame."""
    if not isinstance(checks, list) or not checks:
        raise ValueError("isolation_checks must be a nonempty list")
    ambient = _ambient(scene)
    required = set()
    plans = defaultdict(lambda: defaultdict(list))
    errors = []
    if groups is not None:
        union = _groups(scene, groups)
        for ids in [*groups.values(), union]:
            required.add(frozenset(ids))
    # Several regions often refer to one rendering. Keep references and working frames bounded.
    @lru_cache(maxsize=8)
    def reference(name):
        return _control(root, directory, name)

    restored = False
    for number, check in enumerate(checks, 1):
        label = f"isolation_checks #{number}"
        if not isinstance(check, dict) or check.keys() - {"hide", "expected", "origin", "frame"}:
            raise ValueError(f"{label}: invalid check fields")
        hide = check.get("hide")
        if (not isinstance(hide, list) or any(not isinstance(i, str) or i not in ambient for i in hide)
                or len(set(hide)) != len(hide)):
            raise ValueError(f"{label}: hide must list distinct ambient layer IDs")
        origin = check.get("origin", [0, 0])
        if not isinstance(origin, list) or len(origin) != 2 or any(type(v) is not int or v < 0 for v in origin):
            raise ValueError(f"{label}: invalid origin")
        x, y = origin
        name = check.get("expected")
        if not isinstance(name, str):
            raise ValueError(f"{label}: expected must be a PNG path")
        expected = reference(name)
        box = (x, y, x + expected.width, y + expected.height)
        if box[2] > scene.background.width or box[3] > scene.background.height:
            raise ValueError(f"{label}: expected PNG exceeds the map")
        indices = range(scene.frames)
        if "frame" in check:
            index = check["frame"]
            if type(index) is not int or index not in indices:
                raise ValueError(f"{label}: frame outside the scene timeline")
            indices = (index,)
        if not hide and expected.size == scene.background.size:
            restored = True
        key = frozenset(hide)
        for index in indices:
            plans[key][index].append((number, name, box))
    for hidden in sorted(required, key=sorted):
        missing = set(range(scene.frames)) - plans[hidden].keys()
        if missing:
            errors.append(f"Falta control de {sorted(hidden)} en {len(missing)} cuadros desde {min(missing)}")
    if groups and not restored:
        errors.append("Falta la referencia visible completa de reposo con hide: []")
    if errors:
        return errors

    failed = set()
    changed = set()
    for hidden, by_frame in plans.items():
        isolated = _view(scene, hidden)
        unseen = set(hidden) if hidden in required else set()
        for index, regions in by_frame.items():
            if all(n in failed for n, _, _ in regions):
                continue
            result = compose_frame(isolated, index, include_fauna=False)
            visible = None
            for number, name, box in regions:
                if number in failed:
                    continue
                actual = result.crop(box)
                expected = reference(name)
                mismatch = ImageChops.difference(actual, expected).getbbox(alpha_only=False)
                if mismatch:
                    area = tuple(a + b for a, b in zip(box[:2] * 2, mismatch))
                    errors.append(f"isolation_checks #{number}: hide {sorted(hidden)}, frame {index}, RGBA mismatch at {area}")
                    if not evidence:
                        return errors
                    actual.save(evidence / f"error-{number}-obtenido.png")
                    expected.save(evidence / f"error-{number}-esperado.png")
                    failed.add(number)
                elif hidden and number not in changed:
                    if visible is None:
                        visible = compose_frame(scene, index, include_fauna=False)
                    if visible.crop(box).tobytes() != actual.tobytes():
                        changed.add(number)
            # A crop on a single wisp must not count as evidence for an entire fog bank.
            if unseen and not failed:
                for member in sorted(unseen):
                    single = compose_frame(_view(scene, hidden - {member}), index, False)
                    if any(single.crop(box).tobytes() != result.crop(box).tobytes() for _, _, box in regions):
                        unseen.remove(member)
        if unseen and not failed:
            errors.append(f"Los controles de {sorted(hidden)} no cubren las capas {sorted(unseen)}")
    for number, check in enumerate(checks, 1):
        if check["hide"] and number not in changed and number not in failed:
            errors.append(f"isolation_checks #{number}: hiding {check['hide']} has no visible effect in the control area")
    return errors


def verify_isolation(package, recipe_dir, checks):
    """Compatible entry point for recipes with independent checks and no group contract."""
    root = map_root(package)
    errors = _checks(open_map(root), root, Path(recipe_dir).resolve(), checks)
    if errors:
        raise ValueError(errors[0])


def _verify(scene, root, directory, recipe, evidence=None):
    config = recipe.get("isolation")
    if not isinstance(config, dict) or set(config) != {"ground", "groups"}:
        raise ValueError("isolation requiere ground y groups")
    _groups(scene, config["groups"])
    ground = _control(root, directory, config["ground"])
    if ground.size != scene.background.size:
        raise ValueError("El terreno de referencia debe cubrir todo el mapa")
    errors = []
    diff = ImageChops.difference(scene.background, ground).getbbox(alpha_only=False)
    if diff:
        errors.append(f"fondo.png difiere del terreno revisado en {diff}")
        if evidence:
            ground.save(evidence / "terreno-esperado.png")
    if not errors or evidence:
        errors.extend(_checks(scene, root, directory, recipe.get("isolation_checks"),
                              config["groups"], evidence))
    return errors


def verify_recipe(package, recipe_dir, recipe):
    root = map_root(package)
    errors = _verify(open_map(root), root, Path(recipe_dir).resolve(), recipe)
    if errors:
        raise ValueError("\n".join(errors))


def destination(root, output):
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError(output)
    if output.is_relative_to(root) or output.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Elegí una salida nueva fuera del mapa y de la instalación")
    output.parent.mkdir(parents=True, exist_ok=True)
    return output


def review(package, output, controls=None, *, groups=None, frame=0):
    root = map_root(package)
    output = destination(root, output)
    scene = open_map(root)
    ids = sorted(_ambient(scene))
    if controls:
        if groups is not None:
            raise ValueError("Con controles usá los grupos de la receta")
        controls = Path(controls).resolve()
        recipe = json.loads(controls.read_text(encoding="utf-8-sig"))
        groups = recipe.get("isolation", {}).get("groups")
    elif groups is None:
        groups = {f"capa-{i:02}": [name] for i, name in enumerate(ids)}
    else:
        groups = {name: [i for i in ids if any(fnmatchcase(i, pattern) for pattern in patterns)]
                  for name, patterns in groups.items()}
    union = _groups(scene, groups)
    with tempfile.TemporaryDirectory(prefix=".revision-", dir=output.parent) as tmp:
        work = Path(tmp) / "pruebas"
        work.mkdir()
        scene.background.save(work / "fondo.png")
        compose_frame(scene, frame, False).save(work / "visible.png")
        compose_frame(_view(scene, union), frame, False).save(work / "sin-grupos.png")
        for name, members in groups.items():
            compose_frame(_view(scene, members), frame, False).save(work / f"sin_{name}.png")
            alone = _view(scene, set(ids) - set(members))
            compose_frame(alone, frame, False).save(work / f"solo_{name}.png")
        errors = _verify(scene, root, controls.parent, recipe, work) if controls else []
        report = {"status": "failed" if errors else ("passed" if controls else "review"),
                  "source_sha256": fingerprint(root, scene), "groups": groups, "layers": ids,
                  "frames": scene.frames, "frame_ms": scene.frame_ms, "preview_frame": frame,
                  "errors": errors, "checks": recipe["isolation_checks"] if controls else []}
        (work / "revision.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        work.rename(output)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--controls", type=Path)
    parser.add_argument("--frame", type=int, default=0, help="Frame for evidence PNGs only")
    parser.add_argument("--group", action="append", metavar="NAME=ID,ID", help="Preview only. Accepts * wildcards")
    args = parser.parse_args()
    try:
        groups = {}
        for spec in args.group or []:
            name, ids = spec.split("=", 1)
            if name in groups:
                raise ValueError(f"Grupo duplicado: {name}")
            groups[name] = ids.split(",")
        result = review(args.package, args.output, args.controls, groups=groups or None, frame=args.frame)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Error de revisión: {exc}\n")
    print(result["status"], args.output / "revision.json")
    for error in result["errors"]:
        print(error)
    if result["status"] == "review":
        print("Faltan referencias independientes. Revisá los PNG y prepará los controles antes de publicar.")
        return 2
    return int(result["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())

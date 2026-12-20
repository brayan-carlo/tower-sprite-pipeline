"""Rebuild a new map copy from an independently reviewed plate and authored RGBA art."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import tarfile
import tempfile

import numpy as np
from PIL import Image

from background_export import export_gifs
from background_isolation import destination, fingerprint, map_root, open_map, verify_recipe
from background_scenery import read_recipe_png


def _linear_over(front, back):
    """Straight-alpha sRGB PNGs with source-over blending in linear light."""
    fore = np.asarray(front)
    out = np.array(back)
    active = fore[:, :, 3] != 0
    common = active & (out[:, :, 3] != 0)
    out[active & ~common] = fore[active & ~common]
    if common.any():
        src, dst = fore[common], out[common]
        values = np.arange(256, dtype=np.float32) / 255
        lut = np.where(values <= .04045, values / 12.92, ((values + .055) / 1.055) ** 2.4)
        a = src[:, 3:] / np.float32(255)
        b = dst[:, 3:] / np.float32(255) * (1 - a)
        alpha = a + b
        rgb = (lut[src[:, :3]] * a + lut[dst[:, :3]] * b) / alpha
        rgb = np.where(rgb <= .0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - .055)
        out[common] = np.clip(np.rint(np.hstack([rgb, alpha]) * 255), 0, 255).astype(np.uint8)
    return Image.fromarray(out)


def _artwork(spec, entries):
    if not isinstance(spec, dict):
        raise ValueError("Cada corrección necesita image, poses o behind")
    if set(spec) == {"image"}:
        if len({f["file"] for f in entries}) > 1:
            raise ValueError("Usá poses o behind para conservar la animación")
        return [spec["image"]] * len(entries)
    if set(spec) == {"poses"}:
        poses = spec["poses"]
        if not isinstance(poses, list) or len(poses) != len(entries):
            raise ValueError("Indicá una imagen por cuadro en poses")
        return poses
    if set(spec) in ({"behind"}, {"behind", "space"}) and spec.get("space", "srgb") in ("srgb", "linear"):
        return [spec["behind"]] * len(entries)
    raise ValueError("Usá image, poses o behind con space srgb o linear")


def _check_pivot(path):
    meta = Path(str(path) + ".meta")
    text = meta.read_text(encoding="utf-8-sig") if meta.is_file() else ""
    if not (re.search(r"(?m)^  spriteMode: 1$", text) and re.search(r"(?m)^  alignment: 0$", text)):
        raise ValueError(f"Para ampliar {path.name} se requiere un sprite Single centrado")


def _correct_layer(directory, spec, entries, textures, unity):
    if not entries or any(f is None for f in entries):
        raise ValueError("Para cambiar cuadros ausentes reconstruí desde los editables")
    names = _artwork(spec, entries)
    written = {}
    before, after = set(), set()
    for entry, name in zip(entries, names, strict=True):
        path = (textures / entry["file"]).resolve()
        if path in written:
            previous, offset = written[path]
            if previous != name:
                raise ValueError("Un PNG compartido debe conservar la misma corrección")
        else:
            with Image.open(path) as opened:
                source = opened.convert("RGBA")
            before.add((source.size, hashlib.sha256(source.tobytes()).digest()))
            target = read_recipe_png(directory, name)
            if target.mode != "RGBA":
                raise ValueError(f"Se necesita arte RGBA: {name}")
            dx, dy = target.width - source.width, target.height - source.height
            if min(dx, dy) < 0 or dx % 2 or dy % 2:
                raise ValueError("Conservá el centro ampliando márgenes iguales a ambos lados")
            if unity and (dx or dy):
                _check_pivot(path)
            offset = (dx // 2, dy // 2)
            if "behind" in spec:
                if spec.get("space") == "linear":
                    front = Image.new("RGBA", target.size)
                    front.paste(source, offset)
                    target = _linear_over(front, target)
                else:
                    target.alpha_composite(source, offset)
            after.add((target.size, hashlib.sha256(target.tobytes()).digest()))
            target.save(path, compress_level=5)
            written[path] = (name, offset)
        entry["x"] -= offset[0]
        entry["y"] -= offset[1]
    if len(before) > 1 and len(after) == 1:
        raise ValueError("La corrección congela todas las poses de una capa animada")


def _copy_files(source, work):
    # Never follow a link into someone else's project while copying a map.
    for path in source.rglob("*"):
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError(f"Enlace en la carpeta del mapa: {path.name}")
    shutil.copytree(source, work)


def _unity_patch(target, prefix, root, work, files):
    """Patch existing assets using their source GUIDs. Do not generate folder or prefab GUIDs."""
    parts = prefix.split("/")
    if (len(parts) < 2 or parts[0] != "Assets" or parts[-1] != root.name
            or any(not part or part in (".", "..") or re.search(r'[\\:\x00-\x1f]', part) for part in parts)):
        raise ValueError("--unity-path debe indicar la ruta original Assets/.../nombre-del-mapa")
    entries = {}
    for path in sorted(files, key=lambda f: f.relative_to(work).as_posix()):
        relative = path.relative_to(work)
        if path.read_bytes() == (root / relative).read_bytes():
            continue
        meta = Path(str(path) + ".meta")
        keys = re.findall(rb"(?m)^guid: ([0-9a-f]{32})\r?$", meta.read_bytes())
        if len(keys) != 1 or keys[0] in entries:
            raise ValueError(f"GUID original ausente o repetido en {relative}")
        name = prefix + "/" + relative.as_posix()
        entries[keys[0]] = {"asset": path, "asset.meta": meta, "pathname": name.encode("utf-8")}
    if not entries:
        raise ValueError("El mapa ya coincide con la corrección")
    with target.open("xb") as out, gzip.GzipFile(fileobj=out, filename="", mode="wb", mtime=0, compresslevel=5) as stream:
        with tarfile.open(fileobj=stream, mode="w|", format=tarfile.USTAR_FORMAT) as archive:
            for key, roles in entries.items():
                directory = tarfile.TarInfo(key.decode())
                directory.type, directory.mode = tarfile.DIRTYPE, 0o755
                archive.addfile(directory)
                for role, value in roles.items():
                    data = value.read_bytes() if isinstance(value, Path) else value
                    info = tarfile.TarInfo(directory.name + "/" + role)
                    info.size = len(data)
                    archive.addfile(info, io.BytesIO(data))
    with tarfile.open(target, "r:gz") as archive:
        for item in archive:
            if item.isdir():
                continue
            key, role = item.name.split("/")
            expected = entries[key.encode()].pop(role)
            if archive.extractfile(item).read() != (expected.read_bytes() if isinstance(expected, Path) else expected):
                raise ValueError(f"Contenido alterado en {item.name}")
    if any(entries.values()):
        raise ValueError("El paquete de actualización quedó incompleto")


def repair_map(package, controls, output, *, unity_path=None):
    root = map_root(package)
    output = destination(root, output)
    controls = Path(controls).resolve()
    if controls.is_relative_to(root):
        raise ValueError("Guardá los controles fuera del mapa")
    directory = controls.parent
    recipe = json.loads(controls.read_text(encoding="utf-8-sig"))
    repair = recipe["repair"]
    edits = repair["layers"]
    scene = open_map(root)
    if not isinstance(edits, dict) or set(edits) - {layer.identifier for layer in scene.layers if not layer.fauna}:
        raise ValueError("Las correcciones deben nombrar capas ambientales existentes")
    if repair.get("source_sha256") != fingerprint(root, scene):
        raise ValueError("source_sha256 no coincide. Revisá la versión antes de aplicar la reparación")
    for name in [recipe["isolation"]["ground"], *(c["expected"] for c in recipe["isolation_checks"])]:
        if (directory / name).resolve().is_relative_to(root):
            raise ValueError("Las referencias de control deben ser independientes del mapa original")
    clean = read_recipe_png(directory, recipe["isolation"]["ground"]).convert("RGBA")
    if clean.size != scene.background.size:
        raise ValueError("El terreno debe tener las dimensiones originales")
    with tempfile.TemporaryDirectory(prefix=".reparacion-", dir=output.parent) as tmp:
        bundle = Path(tmp) / "resultado"
        work = bundle / root.name if unity_path is not None else bundle
        _copy_files(root, work)
        manifest = work / "escena.json"
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
        unity = (work / "Sprites" / "fondo.png").is_file()
        if unity_path is not None and not unity:
            raise ValueError("El parche requiere el mapa exportado por Unity con sus .meta")
        textures = work / "Sprites" if unity else work
        owners = {}
        for layer in data["layers"]:
            for entry in layer["frames"]:
                if entry is None:
                    continue
                path = (textures / entry["file"]).resolve()
                if not path.is_relative_to(textures / "capas") or path.suffix.lower() != ".png":
                    raise ValueError("La reparación sólo admite texturas dentro de capas/")
                owner = owners.setdefault(path, layer["id"])
                if owner != layer["id"] and (owner in edits or layer["id"] in edits):
                    raise ValueError("Una textura corregida pertenece a más de una capa")
        clean.save(textures / "fondo.png")
        for layer in data["layers"]:
            if layer["id"] in edits:
                _correct_layer(directory, edits[layer["id"]], layer["frames"], textures, unity)
        if unity and "palette" in data and not (textures / "paleta.png").exists():
            data.pop("palette")
        manifest.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        verify_recipe(work, directory, recipe)
        if not unity:
            export_gifs(work)
        if unity_path is not None:
            files = {path for path, owner in owners.items() if owner in edits}
            files.update({textures / "fondo.png", manifest})
            _unity_patch(bundle / (root.name + ".unitypackage"), unity_path, root, work, files)
        bundle.rename(output)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--controls", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--unity-path", help="Original Assets/.../map path. Include a verified .unitypackage patch")
    args = parser.parse_args()
    try:
        print(repair_map(args.package, args.controls, args.output, unity_path=args.unity_path))
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.exit(1, f"Error de reparación: {exc}\n")

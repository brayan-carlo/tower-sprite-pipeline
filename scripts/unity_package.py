"""Write a local Unity asset package with stable asset GUIDs and editor import metadata."""
import gzip
import io
import os
from pathlib import Path, PurePosixPath
import re
import tarfile
from tempfile import TemporaryDirectory

from unity_turret_assets import guid


def asset_meta(path, *, sprite_ppu=None, max_size=2048, point=True, folder=False):
    header = f"fileFormatVersion: 2\nguid: {guid(path)}\n"
    tail = "  userData: \n  assetBundleName: \n  assetBundleVariant: \n"
    if folder:
        return (header + "folderAsset: yes\nDefaultImporter:\n  externalObjects: {}\n" + tail).encode()
    if sprite_ppu is not None:
        return (header + f"""TextureImporter:
  internalIDToNameTable: []
  externalObjects: {{}}
  serializedVersion: 12
  mipmaps:
    mipMapMode: 0
    enableMipMap: 0
    sRGBTexture: 1
  isReadable: 0
  streamingMipmaps: 0
  textureFormat: 1
  maxTextureSize: {max_size}
  textureSettings:
    serializedVersion: 2
    filterMode: {0 if point else 1}
    aniso: 1
    mipBias: 0
    wrapU: 1
    wrapV: 1
    wrapW: 1
  nPOTScale: 0
  spriteMode: 1
  spriteExtrude: 0
  spriteMeshType: 0
  alignment: 0
  spritePivot: {{x: 0.5, y: 0.5}}
  spritePixelsToUnits: {sprite_ppu:.9g}
  spriteBorder: {{x: 0, y: 0, z: 0, w: 0}}
  spriteGenerateFallbackPhysicsShape: 0
  alphaSource: 1
  alphaIsTransparency: 1
  textureType: 8
  textureShape: 1
  platformSettings:
  - serializedVersion: 3
    buildTarget: DefaultTexturePlatform
    maxTextureSize: {max_size}
    resizeAlgorithm: 0
    textureFormat: -1
    textureCompression: 0
    compressionQuality: 100
    crunchedCompression: 0
    allowsAlphaSplitting: 0
    overridden: 0
  spriteSheet:
    serializedVersion: 2
    sprites: []
    outline: []
    physicsShape: []
    bones: []
    spriteID: 5e97eb03825dee720800000000000000
    internalID: 0
    vertices: []
    indices:\x20
    edges: []
    weights: []
    secondaryTextures: []
    nameFileIdTable: {{}}
""" + tail).encode()
    ext = PurePosixPath(path).suffix
    importer, options = {
        ".cs": ("MonoImporter", "  serializedVersion: 2\n  defaultReferences: []\n"
                 "  executionOrder: 0\n  icon: {fileID: 0}\n"),
        ".prefab": ("PrefabImporter", ""), ".unity": ("DefaultImporter", ""),
        ".asset": ("NativeFormatImporter", "  mainObjectFileID: 11400000\n"),
        ".json": ("TextScriptImporter", ""), ".txt": ("TextScriptImporter", ""),
    }[ext]
    return (header + importer + ":\n  externalObjects: {}\n" + options + tail).encode()


def _path_valid(path):
    parts = path.split("/")
    return (len(parts) >= 2 and parts[0] == "Assets" and "\\" not in path
            and all(part not in ("", ".", "..") and ":" not in part for part in parts))


def inspect_package(filename):
    """Verify the archived pathnames, importers and external Unity references without extracting."""
    records = {}
    with tarfile.open(filename, "r:gz") as archive:
        for item in archive.getmembers():
            if item.isdir() and re.fullmatch(r"[0-9a-f]{32}/?", item.name):
                continue
            match = re.fullmatch(r"([0-9a-f]{32})/(pathname|asset\.meta|asset)", item.name)
            if not match or not item.isfile():
                raise ValueError(f"Entrada de paquete inválida: {item.name}")
            key, role = match.groups()
            parts = records.setdefault(key, {})
            if role in parts:
                raise ValueError(f"Entrada duplicada: {item.name}")
            parts[role] = item
        paths = {}
        casefolded = set()
        references = []
        objects = {}
        for key, parts in records.items():
            if not {"pathname", "asset.meta"} <= parts.keys():
                raise ValueError(f"Entrada incompleta: {key}")
            path = archive.extractfile(parts["pathname"]).read().decode("utf-8")
            meta = archive.extractfile(parts["asset.meta"]).read().decode("utf-8")
            if not _path_valid(path) or path.casefold() in casefolded:
                raise ValueError(f"Ruta Unity inválida o duplicada: {path}")
            if key != guid(path) or not re.search(rf"^guid: {key}$", meta, re.M):
                raise ValueError(f"GUID inconsistente en {path}")
            is_folder = "folderAsset: yes" in meta
            if is_folder == ("asset" in parts):
                raise ValueError(f"Contenido o metadatos incompletos: {path}")
            local_ids = set()
            if not is_folder and path.endswith((".asset", ".prefab", ".unity")):
                body = archive.extractfile(parts["asset"]).read()
                ids = re.findall(rb"^--- !u!\d+ &(-?\d+)\b", body, re.M)
                local_ids = set(map(int,ids))
                if len(local_ids) != len(ids):
                    raise ValueError(f"fileID duplicado en {path}")
                for match in re.finditer(rb"\{fileID:\s*(-?\d+)(?:,\s*guid:\s*([0-9a-f]{32}),\s*type:\s*\d+)?\}",body):
                    number, target = match.groups()
                    if int(number):
                        references.append((path,target.decode() if target else key,int(number)))
                if path.endswith(".prefab"):
                    # Unity provides this virtual main asset ID for external prefab links.
                    local_ids.add(100100000)
            elif path.endswith(".png"):
                local_ids.add(21300000)  # Single imported Sprite.
            elif path.endswith(".cs"):
                local_ids.add(11500000)  # MonoScript.
            objects[key] = local_ids
            paths[path] = key
            casefolded.add(path.casefold())
    builtins = {"0000000000000000f000000000000000", "0000000000000000e000000000000000"}
    for path, origin, number in references:
        if origin in builtins:
            continue
        if origin not in objects:
            raise ValueError(f"GUID sin destino en {path}: {origin}")
        if number not in objects[origin]:
            raise ValueError(f"fileID {number} sin destino en {path} ({origin})")
    for path in paths:
        parent = str(PurePosixPath(path).parent)
        if parent != "Assets" and parent not in paths:
            raise ValueError(f"Falta la carpeta importable {parent}")
    return paths


def write_package(destination, assets):
    destination = Path(destination).resolve()
    if destination.suffix.lower() != ".unitypackage":
        raise ValueError("El destino debe terminar en .unitypackage")
    if destination.exists():
        raise FileExistsError(f"Ya existe {destination}")
    entries = dict(assets)
    for name in assets:
        if not _path_valid(name):
            raise ValueError(f"Ruta Unity inválida: {name}")
        for folder in PurePosixPath(name).parents:
            path = str(folder)
            if path == "Assets":
                break
            if path not in entries:
                entries[path] = (None, asset_meta(path, folder=True))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as working:
        temporary = Path(working)/"export.unitypackage"
        with temporary.open("xb") as output, gzip.GzipFile(fileobj=output, mode="wb", filename="",
                                                           compresslevel=6, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w|", format=tarfile.USTAR_FORMAT) as archive:
                for name, (content, meta) in sorted(entries.items()):
                    folder = guid(name)
                    header = tarfile.TarInfo(folder)
                    header.type, header.mode = tarfile.DIRTYPE, 0o755
                    archive.addfile(header)
                    for role, value in (("pathname", name.encode("utf-8")), ("asset.meta", meta),
                                        ("asset", content)):
                        if value is not None:
                            item = tarfile.TarInfo(folder+"/"+role)
                            item.size = len(value)
                            archive.addfile(item, io.BytesIO(value))
        inspect_package(temporary)
        # Atomic no-overwrite publication even when two exports target the same name.
        if os.name == "nt":
            temporary.rename(destination)  # Windows rename fails if the destination already exists.
        else:
            os.link(temporary,destination)
    return destination

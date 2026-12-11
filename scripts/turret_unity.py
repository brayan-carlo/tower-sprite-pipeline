"""Build native Unity sprites, connected prefabs and a playable scene from the layered packages."""
import hashlib
import io
import json
import math
from pathlib import Path, PurePosixPath
import re
import unicodedata

from PIL import Image

from turret_demo import enemy_sprite
from turret_workflow import Package, load_package
from unity_package import asset_meta, write_package
from unity_turret_assets import scene_asset, turret_assets


TEMPLATES = Path(__file__).resolve().parent.parent/"assets"/"unity-turrets"
UNITY_ROOT = "Assets/TowerSpritePipeline"


def _identifier(value):
    """Keep ordinary asset names readable; prevent ambiguous or special Unity/Windows paths."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Identificador de asset vacío")
    safe = re.sub(r"[^a-zA-Z0-9_-]+", "-", unicodedata.normalize("NFKD", value)
                  .encode("ascii", "ignore").decode()).strip("-_")[:70]
    blocked = {"runtime", "editor", "resources", "plugins", "gizmos", "streamingassets",
               "con", "prn", "aux", "nul", *(f"com{n}" for n in range(1,10)),
               *(f"lpt{n}" for n in range(1,10))}
    if safe != value or safe.casefold() in blocked:
        suffix = hashlib.sha256(value.encode("utf-8")).hexdigest()[:10]
        safe = (safe or "asset")+"-"+suffix
    return safe


def _number(value, field):
    if type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{field} debe ser un número finito positivo")
    return float(value)


def _point(value, field, size):
    if (not isinstance(value,list) or len(value)!=2 or
            not all(type(a) in (float,int) and math.isfinite(a) and 0 <= a < limit
                    for a,limit in zip(value,size))):
        raise ValueError(f"{field} debe ser un punto dentro de {list(size)}")
    return list(value)


def _picture(root, field):
    if not isinstance(field,str) or not field:
        raise ValueError("Se necesita una ruta de imagen válida")
    path = (root/field).resolve()
    with Image.open(path) as opened:
        if opened.format not in ("JPEG","PNG") or getattr(opened,"n_frames",1)!=1:
            raise ValueError(f"Se espera un PNG o JPG estático en {path}")
        return opened.convert("RGBA")


def _map(layout_dir, location):
    if not isinstance(location,str) or not location:
        raise ValueError("map debe indicar el PNG o la escena del mapa")
    path = (layout_dir/location).resolve()
    if path.is_dir() or path.name=="escena.json":
        from background_export import compose_frame, load_scene
        scene = load_scene(path if path.is_dir() else path.parent)
        return compose_frame(scene,0,include_fauna=False)
    return _picture(layout_dir,location)


def _geometry(raw, map_size, enemy_size, ids):
    result = {key:_number(raw.get(key), key) for key in ("pixels_per_unit", "art_scale", "enemy_speed_px_s")}
    placements = raw.get("placements")
    if not isinstance(placements,list) or not all(isinstance(p,dict) for p in placements):
        raise ValueError("placements debe identificar cada torreta y su apoyo")
    placed = [p.get("turret") for p in placements]
    if not all(isinstance(n,str) for n in placed) or sorted(placed)!=sorted(ids):
        raise ValueError("placements debe situar exactamente una vez cada torreta suministrada")
    result["placements"] = [{"turret":p["turret"],"ground":_point(p.get("ground"),"placements.ground",map_size)}
                            for p in placements]
    route = raw.get("enemy_path")
    if not isinstance(route,list) or len(route)<2:
        raise ValueError("enemy_path necesita al menos dos posiciones diferentes")
    route = [_point(p,"enemy_path",map_size) for p in route]
    if any(a==b for a,b in zip(route, route[1:]+route[:1])):
        raise ValueError("enemy_path contiene un segmento de longitud cero, incluido el cierre")
    result["enemy_path"] = route
    result["enemy_size"] = list(enemy_size)
    result["enemy_ground"] = _point(raw.get("enemy_ground", [enemy_size[0]/2,enemy_size[1]-1]),
                                    "enemy_ground",enemy_size)
    return result


def _png(image):
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _texture(path, size, content, ppu, point=True):
    limit = max(size)
    if limit>16384:
        raise ValueError(f"El sprite {path} excede el límite de importación de 16384 px")
    max_size = max(32, 1<<(limit-1).bit_length())
    return content, asset_meta(path,sprite_ppu=ppu,max_size=max_size,point=point)


def _layer_names(spec):
    names = {spec["base"], spec["projectile"]["file"]}
    if spec.get("front"):
        names.add(spec["front"])
    for layer in spec["ambient"]:
        names.update(layer["frames"])
    for view in spec["views"].values():
        names.update(pose["file"] for poses in view.values() for pose in poses)
    return sorted(names)


def _art_path(name):
    parts = PurePosixPath(name)
    return "/".join([*(_identifier(p) for p in parts.parts[:-1]), _identifier(parts.stem)+".png"])


def _add_turret_assets(assets, root, slug, directory, art, sprite_ppu):
    paths = {}
    for filename in _layer_names(art.spec):
        path = f"{root}/Sprites/{slug}/{_art_path(filename)}"
        if path in assets:
            raise ValueError(f"Dos capas producen la misma ruta Unity: {path}")
        paths[filename] = path
        assets[path] = _texture(path, art.images[filename].size, (directory/filename).read_bytes(), sprite_ppu)
    authored = Package(dict(art.spec, unity_file_id=slug), art.images)
    for path, yaml in turret_assets(authored, root, paths, sprite_ppu).items():
        assets[path] = yaml.encode("utf-8"), asset_meta(path)


def export_unity(destination, layout_file, directories):
    destination, layout_file = Path(destination), Path(layout_file).resolve()
    if destination.exists():
        raise FileExistsError(f"Ya existe {destination}")
    raw = json.loads(layout_file.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict):
        raise ValueError("La disposición debe ser un objeto JSON")
    pack = _identifier(raw.get("pack_id",destination.stem))
    root = f"{UNITY_ROOT}/{pack}"
    directories = list(map(Path, directories))
    if not directories:
        raise ValueError("Se necesita al menos una torreta")
    pixels = _number(raw.get("pixels_per_unit"), "pixels_per_unit")
    art_scale = _number(raw.get("art_scale"), "art_scale")
    sprite_ppu = pixels / art_scale
    map_art = _map(layout_file.parent, raw.get("map"))
    enemy = _picture(layout_file.parent, raw["enemy"]) if "enemy" in raw else None
    map_path, enemy_path = root+"/Art/Mapa.png", root+"/Art/Enemigo.png"
    assets = {map_path: _texture(map_path, map_art.size, _png(map_art), pixels, point=False)}
    prefabs, file_ids = {}, {}
    for directory in directories:
        art = load_package(directory)
        if art.spec.get("articulation_recipe"):
            from turret_articulation_review import require_authored_articulation
            require_authored_articulation(art, art_scale)
        if "occlusion_review" in art.spec:
            from turret_depth_review import require_authored_occlusion
            require_authored_occlusion(art)
        name = art.spec["id"]
        if name in file_ids:
            raise ValueError(f"Se repite la torreta {name}")
        if enemy is None:
            enemy = art.images[art.spec["demo_enemy"]] if art.spec.get("demo_enemy") else enemy_sprite(art)
        slug = _identifier(name)
        if slug.casefold() in {s.casefold() for s in file_ids.values()}:
            raise ValueError(f"Nombres de prefab equivalentes en Unity: {name}")
        file_ids[name] = slug
        _add_turret_assets(assets, root, slug, directory, art, sprite_ppu)
        prefabs[slug] = root+"/Prefabs/"+slug+".prefab"
        del art  # Keep the compressed assets and release this tower's decoded RGBA before the next load.
    if not enemy.getchannel("A").getbbox():
        raise ValueError("La imagen enemy está vacía")
    assets[enemy_path] = _texture(enemy_path, enemy.size, _png(enemy), sprite_ppu)
    layout = _geometry(raw, map_art.size, enemy.size, file_ids.keys())
    scene_layout = dict(layout, placements=[dict(p,turret=file_ids[p["turret"]]) for p in layout["placements"]])
    scene_path = root+"/Scenes/DemoTorretas.unity"
    scene = scene_asset(root,scene_layout,map_art.size,map_path,enemy_path,prefabs)
    assets[scene_path] = scene.encode("utf-8"),asset_meta(scene_path)
    portable = dict(layout,pack_id=pack,map="../Art/Mapa.png",enemy="../Art/Enemigo.png")
    portable.pop("enemy_size")
    layout_path = root+"/Scenes/Disposicion.json"
    assets[layout_path] = (json.dumps(portable,indent=2,ensure_ascii=False)+"\n").encode(), asset_meta(layout_path)
    for source in sorted(TEMPLATES.glob("*/*.cs")):
        path = UNITY_ROOT+"/"+source.relative_to(TEMPLATES).as_posix()
        assets[path] = source.read_bytes(),asset_meta(path)
    if not all(UNITY_ROOT+"/"+name in assets for name in
               ("Runtime/TurretActor.cs","Runtime/TurretDefinition.cs","Runtime/TurretPatrol.cs",
                "Runtime/TurretMapCamera.cs","Editor/TurretSceneCheck.cs")):
        raise ValueError("Faltan scripts de Unity en la instalación de la skill")
    readme = f"""Torretas 2D · {pack}

1. Abrí {scene_path} y pulsá Play. Seleccioná Game para ver el mapa completo.
2. La carpeta Prefabs reúne una torreta por receta. Arrastrá una a tu escena y asigná el
   Transform de los pies del enemigo al campo Target del componente TurretActor.
3. Las Definitions contienen las vistas, tiempos, puntos de salida y pistas ambientales.
   Los puntos se miden en el lienzo de origen, desde la esquina superior izquierda.

Mapa de {map_art.width} × {map_art.height} px. Cada unidad del mapa representa {pixels:g} píxeles.
Cada píxel de torre o enemigo ocupa {layout['art_scale']:g} píxeles de mapa. La calibración es
común a los {len(prefabs)} prefabs. Disposicion.json guarda los apoyos y la ruta del enemigo en
píxeles del mapa. Al regenerar la entrega usá ese archivo con las recetas originales.

En la escena de demostración, el menú Tools > Tower Sprite Pipeline > Verificar demo de torretas
ejecuta la comprobación de reproducción. El movimiento del blanco se controla con TurretPatrol.
"""
    readme_path = root+"/LEEME.txt"
    assets[readme_path] = readme.encode("utf8"),asset_meta(readme_path)
    return write_package(destination, assets)

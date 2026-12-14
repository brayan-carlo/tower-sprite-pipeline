"""Serialize native Unity turret definitions, editable prefabs and a 2D patrol scene."""
from bisect import bisect_left, bisect_right
import hashlib
import json
import math
import struct

from turret_combat import DIRECTIONS, PHASES


_HEADER = "%YAML 1.1\n%TAG !u! tag:unity3d.com,2011:\n"
_RUNTIME = "Assets/TowerSpritePipeline/Runtime/"
_CLASS_ID = {
    "GameObject": 1, "Transform": 4, "Camera": 20, "OcclusionCullingSettings": 29,
    "AudioListener": 81, "RenderSettings": 104, "MonoBehaviour": 114, "LightmapSettings": 157,
    "NavMeshSettings": 196, "SortingGroup": 210, "SpriteRenderer": 212, "PrefabInstance": 1001,
}

# Local IDs are scoped to one serialized file. Keep these prefab members stable so
# repeated placements and scene overrides survive a rebuild of the same asset.
_TURRET = 1000
_TURRET_TRANSFORM, _ACTOR, _GROUP = 1001, 1002, 1003
_BASE, _BODY, _AMMO, _FRONT, _FIRST_TRACK = 1010, 1020, 1030, 1040, 1050


def guid(path):
    """A persistent Unity GUID for a logical Assets/... path, independent of checkout."""
    logical_path = str(path).replace("\\", "/")
    return hashlib.sha256(("tower-sprite-pipeline/unity/v1\0" + logical_path).encode("utf-8")).hexdigest()[:32]


class _Literal(str):
    """A Unity flow mapping or compact numeric array; ordinary text is always quoted."""


def _scalar(value):
    if isinstance(value, _Literal):
        return value
    if isinstance(value, str):
        # UnityYAMLMerge 2022.3 loses the following document after a raw
        # multibyte name. YAML's ASCII escapes also keep non-BMP code points
        # intact, unlike JSON's pair of UTF-16 surrogate escapes.
        quoted = json.dumps(value, ensure_ascii=False)
        return quoted.encode("ascii", "backslashreplace").decode("ascii").replace("\x7f", "\\x7f")
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    if not math.isfinite(value):
        raise ValueError("Una coordenada o escala Unity no es finita")
    if value == 0:
        return "0"
    # Unity serializes these fields as float32. Nine significant digits round-trip.
    result = format(value, ".9g")
    base, exponent, power = result.partition("e")
    if exponent and "." not in base:
        result = base + ".0e" + power
    return result


def _lines(fields, indent):
    """Unity uses block maps and indentless sequences, including maps in sequences."""
    out = []
    for key, value in fields.items():
        prefix = " " * indent + key + ":"
        if isinstance(value, dict):
            out.append(prefix)
            out.extend(_lines(value, indent + 2))
        elif isinstance(value, list) and value:
            out.append(prefix)
            for entry in value:
                if isinstance(entry, dict):
                    head, *tail = _lines(entry, indent + 2)
                    out.append(" " * indent + "- " + head[indent + 2:])
                    out.extend(tail)
                else:
                    out.append(" " * indent + "- " + _scalar(entry))
        elif isinstance(value, list):
            out.append(prefix + " []")
        elif value is None:
            out.append(prefix)
        else:
            out.append(prefix + " " + _scalar(value))
    return out


def _doc(kind, local_id, fields):
    header = f"--- !u!{_CLASS_ID[kind]} &{local_id}\n{kind}:\n"
    return header + "\n".join(_lines(fields, 2)) + "\n"


def _ref(local_id, path=None, asset_type=3):
    if path is None:
        return _Literal(f"{{fileID: {local_id}}}")
    return _Literal(f"{{fileID: {local_id}, guid: {guid(path)}, type: {asset_type}}}")


def _vec(*coords):
    fields = (name + ": " + _scalar(value) for name, value in zip("xyzw", coords, strict=False))
    return _Literal("{" + ", ".join(fields) + "}")


_NULL = _ref(0)
_OBJECT = {"m_ObjectHideFlags": 0, "m_CorrespondingSourceObject": _NULL,
           "m_PrefabInstance": _NULL, "m_PrefabAsset": _NULL}
_SPRITES_DEFAULT = _Literal("{fileID: 10754, guid: 0000000000000000f000000000000000, type: 0}")


def _script(go, script_name, name, fields):
    return {**_OBJECT, "m_GameObject": _ref(go), "m_Enabled": 1, "m_EditorHideFlags": 0,
            "m_Script": _ref(11500000, _RUNTIME + script_name + ".cs"), "m_Name": name,
            "m_EditorClassIdentifier": None, **fields}


def _node(go, name, components, *, parent=0, children=(), position=(0, 0, 0), angle=0,
          scale_x=1, order=0, tag="Untagged"):
    game_object = _doc("GameObject", go, {
        **_OBJECT, "serializedVersion": 6,
        "m_Component": [{"component": _ref(key)} for key in [go + 1, *components]],
        "m_Layer": 0, "m_Name": name, "m_TagString": tag, "m_Icon": _NULL,
        "m_NavMeshLayer": 0, "m_StaticEditorFlags": 0, "m_IsActive": 1,
    })
    half = math.radians(angle) / 2
    transform = _doc("Transform", go + 1, {
        **_OBJECT, "m_GameObject": _ref(go),
        "m_LocalRotation": _vec(0, 0, math.sin(half), math.cos(half)),
        "m_LocalPosition": _vec(*position), "m_LocalScale": _vec(scale_x, 1, 1),
        "m_ConstrainProportionsScale": 0, "m_Children": [_ref(key) for key in children],
        "m_Father": _ref(parent), "m_RootOrder": order, "m_LocalEulerAnglesHint": _vec(0, 0, angle),
    })
    return game_object + transform


def _sprite_node(go, name, sprite, sorting, size, *, enabled=True, **transform):
    game_object = _node(go, name, [go + 2], **transform)
    renderer = _doc("SpriteRenderer", go + 2, {
        **_OBJECT, "m_GameObject": _ref(go), "m_Enabled": enabled, "m_CastShadows": 0,
        "m_ReceiveShadows": 0, "m_DynamicOccludee": 1, "m_MotionVectors": 1,
        "m_LightProbeUsage": 0, "m_ReflectionProbeUsage": 0, "m_RenderingLayerMask": 1,
        "m_Materials": [_SPRITES_DEFAULT], "m_StaticBatchInfo": {"firstSubMesh": 0, "subMeshCount": 0},
        "m_StaticBatchRoot": _NULL, "m_ProbeAnchor": _NULL, "m_LightProbeVolumeOverride": _NULL,
        "m_ScaleInLightmap": 1, "m_ReceiveGI": 1, "m_SelectedEditorRenderState": 0,
        "m_MinimumChartSize": 4, "m_AutoUVMaxDistance": 0.5, "m_AutoUVMaxAngle": 89,
        "m_LightmapParameters": _NULL, "m_SortingLayerID": 0, "m_SortingLayer": 0,
        "m_SortingOrder": sorting, "m_Sprite": sprite, "m_Color": _Literal("{r: 1, g: 1, b: 1, a: 1}"),
        "m_FlipX": 0, "m_FlipY": 0, "m_DrawMode": 0, "m_Size": _vec(*size),
        "m_AdaptiveModeThreshold": 0.5, "m_SpriteTileMode": 0, "m_WasSpriteAssigned": sprite != _NULL,
        "m_MaskInteraction": 0, "m_SpriteSortPoint": 0,
    })
    return game_object + renderer


def _duration(value, field):
    if not 0 < value <= 2**31 - 1:
        raise ValueError(f"{field} fuera del rango de milisegundos de Int32")
    return value


def _definition(spec, sprites, ppu, asset_name):
    def pose(frame):
        return {"sprite": sprites[frame["file"]], "socket": _vec(*frame["socket"]),
                "loaded": frame["loaded"], "hasAngle": "ammo_angle" in frame,
                "ammoAngle": frame.get("ammo_angle", 0), "ammoScale": frame.get("ammo_scale", 1)}

    views = [{phase: [pose(frame) for frame in spec["views"][direction][phase]]
              for phase in PHASES} for direction in DIRECTIONS]
    ambient = [{"id": layer["id"], "front": layer["plane"] == "front",
                "frameMs": _duration(layer["frame_ms"], "ambient.frame_ms"),
                "frames": [sprites[key] for key in layer["frames"]]} for layer in spec["ambient"]]
    for track, layer in zip(ambient, spec["ambient"], strict=True):
        if "direction" in layer:
            track["directional"] = True
            track["direction"] = DIRECTIONS.index(layer["direction"])
    # int[] is stored as little-endian hex by Unity 2022 LTS (without a type suffix).
    times = [_duration(spec["timing_ms"][phase], "timing_ms." + phase) for phase in PHASES]
    projectile = spec["projectile"]
    fields = {
        "turretId": spec["id"], "canvasSize": _vec(*spec["size"]), "ground": _vec(*spec["ground"]),
        "pixelsPerUnit": ppu, "baseSprite": sprites[spec["base"]], "frontSprite": sprites.get(spec.get("front"), _NULL),
        "initialDirection": DIRECTIONS.index(spec["initial_direction"]), "timingMs": _Literal(struct.pack("<4i", *times).hex()),
        "views": views, "ambient": ambient, "projectileSprite": sprites[projectile["file"]],
        "projectilePivot": _vec(*projectile["pivot"]), "projectileRotates": projectile["rotates"],
        "projectileArc": projectile.get("arc_px", 0),
    }
    return _HEADER + _doc("MonoBehaviour", 11400000, _script(0, "TurretDefinition", asset_name, fields))


def _projectile_transform(spec, pose, art_size, ppu):
    """Offset the center-pivot imported sprite around the authored projectile pivot."""
    projectile = spec["projectile"]
    angle = -pose.get("ammo_angle", DIRECTIONS.index(spec["initial_direction"]) * 45) if projectile["rotates"] else 0
    scale = pose.get("ammo_scale", 1)
    px, py = projectile["pivot"]
    dx = (art_size[0] / 2 - px) * scale
    dy = py - art_size[1] / 2
    radians = math.radians(angle)
    cos, sin = math.cos(radians), math.sin(radians)
    gx, gy = spec["ground"]
    sx, sy = pose["socket"]
    center = ((sx - gx + dx * cos - dy * sin) / ppu, (gy - sy + dx * sin + dy * cos) / ppu, 0)
    return {"position": center, "angle": angle, "scale_x": scale}


def turret_assets(package, root, tex_paths, ppu):
    """Return the definition and prefab text, indexed by their full Unity asset paths."""
    spec = package.spec
    slug = spec.get("unity_file_id", spec["id"])
    definition_path = f"{root}/Definitions/{slug}.asset"
    prefab_path = f"{root}/Prefabs/{slug}.prefab"
    sprites = {key: _ref(21300000, path) for key, path in tex_paths.items()}
    definition = _definition(spec, sprites, ppu, slug)
    view = spec["views"][spec["initial_direction"]]["ready"][0]
    layers = spec["ambient"]
    tracks = [_FIRST_TRACK + 10 * i for i in range(len(layers))]
    hidden = {go for go, layer in zip(tracks, layers, strict=True)
              if layer.get("direction", spec["initial_direction"]) != spec["initial_direction"]}
    child_ids = [_BASE, _BODY, _AMMO, _FRONT, *tracks]
    prefab = [_HEADER, _node(_TURRET, slug, [_ACTOR, _GROUP], children=[g + 1 for g in child_ids])]
    prefab.append(_doc("MonoBehaviour", _ACTOR, _script(_TURRET, "TurretActor", None, {
        "definition": _ref(11400000, definition_path, 2), "target": _NULL, "depthReference": _NULL,
        "baseRenderer": _ref(_BASE + 2), "bodyRenderer": _ref(_BODY + 2),
        "ammoRenderer": _ref(_AMMO + 2), "frontRenderer": _ref(_FRONT + 2),
        "ambientRenderers": [_ref(go + 2) for go in tracks],
    })))
    prefab.append(_doc("SortingGroup", _GROUP, {
        **_OBJECT, "m_GameObject": _ref(_TURRET), "m_Enabled": 1,
        "m_SortingLayerID": 0, "m_SortingLayer": 0, "m_SortingOrder": 0, "m_SortAtRoot": 1,
    }))
    width, height = spec["size"]
    gx, gy = spec["ground"]
    center = ((width / 2 - gx) / ppu, (gy - height / 2) / ppu, 0)
    canvas_size = (width / ppu, height / ppu)
    projectile = spec["projectile"]["file"]
    ammo_size = package.images[projectile].size
    n = len(layers)
    children = [
        (_BASE, "Base", sprites[spec["base"]], 0),
        (_BODY, "Pose", sprites[view["file"]], n + 1),
        (_AMMO, "Munición", sprites[projectile], n + 2),
        (_FRONT, "Primer plano", sprites.get(spec.get("front"), _NULL), n + 4),
    ]
    for index, (go, layer) in enumerate(zip(tracks, layers, strict=True)):
        # n + 3 is reserved for flight underneath the parapet.
        sorting = n + 5 + index if layer["plane"] == "front" else 1 + index
        children.append((go, layer["id"], sprites[layer["frames"][0]], sorting))
    for index, (go, name, sprite, sorting) in enumerate(children):
        transform = {"position": center}
        size = canvas_size
        if go == _AMMO:
            transform = _projectile_transform(spec, view, ammo_size, ppu)
            size = (ammo_size[0] / ppu, ammo_size[1] / ppu)
        prefab.append(_sprite_node(go, name, sprite, sorting, size, parent=_TURRET_TRANSFORM,
                                   order=index, enabled=go not in hidden and (go != _AMMO or view["loaded"]),
                                   **transform))
    return {definition_path: definition, prefab_path: "".join(prefab)}


def _scene_settings():
    return "".join((
        _doc("OcclusionCullingSettings", 1, {
            "m_ObjectHideFlags": 0, "serializedVersion": 2,
            "m_OcclusionBakeSettings": {"smallestOccluder": 5, "smallestHole": 0.25, "backfaceThreshold": 100},
            "m_SceneGUID": _Literal("0" * 32), "m_OcclusionCullingData": _NULL}),
        _doc("RenderSettings", 2, {
            "m_ObjectHideFlags": 0, "serializedVersion": 9, "m_Fog": 0, "m_AmbientMode": 3,
            "m_AmbientIntensity": 1, "m_SkyboxMaterial": _NULL, "m_Sun": _NULL,
            "m_SubtractiveShadowColor": _Literal("{r: 0.42, g: 0.48, b: 0.63, a: 1}")}),
        _doc("LightmapSettings", 3, {
            "m_ObjectHideFlags": 0, "serializedVersion": 12,
            "m_GISettings": {"serializedVersion": 2, "m_BounceScale": 1, "m_IndirectOutputScale": 1,
                             "m_AlbedoBoost": 1, "m_EnableBakedLightmaps": 0, "m_EnableRealtimeLightmaps": 0},
            "m_LightingDataAsset": _NULL, "m_LightingSettings": _NULL}),
        _doc("NavMeshSettings", 4, {
            "serializedVersion": 2, "m_ObjectHideFlags": 0,
            "m_BuildSettings": {"serializedVersion": 3, "agentTypeID": 0, "agentRadius": 0.5, "agentHeight": 2,
                                "agentSlope": 45, "agentClimb": 0.4, "minRegionArea": 2,
                                "manualCellSize": 0, "cellSize": 0.16666667, "manualTileSize": 0, "tileSize": 256},
            "m_NavMeshData": _NULL}),
    ))


def _map_camera(go, map_size):
    cam, script, audio = go + 2, go + 3, go + 4
    width, height = map_size
    objects = _node(go, "Main Camera", [cam, script, audio], position=(0, 0, -10), tag="MainCamera", order=0)
    objects += _doc("Camera", cam, {
        **_OBJECT, "m_GameObject": _ref(go), "m_Enabled": 1, "serializedVersion": 2, "m_ClearFlags": 2,
        "m_BackGroundColor": _Literal("{r: 0.045, g: 0.058, b: 0.068, a: 1}"),
        "m_projectionMatrixMode": 1, "m_GateFitMode": 2, "m_FOVAxisMode": 0,
        "m_SensorSize": _vec(36, 24), "m_LensShift": _vec(0, 0), "m_FocalLength": 50,
        "m_NormalizedViewPortRect": {"serializedVersion": 2, "x": 0, "y": 0, "width": 1, "height": 1},
        "near clip plane": 0.1, "far clip plane": 1000, "field of view": 60, "orthographic": 1,
        "orthographic size": max(height / 2, width * 9 / 32), "m_Depth": -1,
        "m_CullingMask": {"serializedVersion": 2, "m_Bits": 4294967295},
        "m_RenderingPath": -1, "m_TargetTexture": _NULL, "m_TargetDisplay": 0, "m_TargetEye": 3,
        "m_HDR": 1, "m_AllowMSAA": 0, "m_AllowDynamicResolution": 0,
        "m_ForceIntoRT": 0, "m_OcclusionCulling": 0, "m_StereoConvergence": 10, "m_StereoSeparation": 0.022,
    })
    objects += _doc("MonoBehaviour", script, _script(go, "TurretMapCamera", None, {"mapSize": _vec(width, height)}))
    return objects + _doc("AudioListener", audio, {**_OBJECT, "m_GameObject": _ref(go), "m_Enabled": 1})


def _map_depth(levels, pixel_y, *, actor):
    # In map coordinates a larger Y is closer. Leave one slot on each side
    # of the actor for a projectile in the same interval between supports.
    index = bisect_right(levels, pixel_y) if actor else bisect_left(levels, pixel_y)
    return 4 * index - 2 * len(levels) + (0 if actor else 2)


def _instance(local_id, prefab_path, order, xy, target, patrol, depth):
    properties = [(_TURRET_TRANSFORM, "m_RootOrder", order), (_TURRET_TRANSFORM, "m_LocalPosition.x", xy[0]),
                  (_TURRET_TRANSFORM, "m_LocalPosition.y", xy[1]), (_TURRET_TRANSFORM, "m_LocalPosition.z", 0),
                  (_GROUP, "m_SortingOrder", depth)]
    mods = [{"target": _ref(component, prefab_path), "propertyPath": key, "value": value, "objectReference": _NULL}
            for component, key, value in properties]
    mods.append({"target": _ref(_ACTOR, prefab_path), "propertyPath": "target",
                 "value": None, "objectReference": _ref(target)})
    mods.append({"target": _ref(_ACTOR, prefab_path), "propertyPath": "depthReference",
                 "value": None, "objectReference": _ref(patrol)})
    return _doc("PrefabInstance", local_id, {
        "m_ObjectHideFlags": 0, "serializedVersion": 2,
        "m_Modification": {"serializedVersion": 3, "m_TransformParent": _NULL, "m_Modifications": mods,
                           "m_RemovedComponents": [], "m_RemovedGameObjects": [], "m_AddedGameObjects": [],
                           "m_AddedComponents": []},
        "m_SourcePrefab": _ref(100100000, prefab_path),
    })


def scene_asset(root, layout, map_size, map_path, enemy_path, prefab_paths):
    """Build the 2022.3 root-order scene format, which newer editors can upgrade."""
    ppu = layout["pixels_per_unit"]
    width, height = map_size
    world_size = width / ppu, height / ppu

    def world_y(pixel_y):
        try:
            y = struct.unpack("<f", struct.pack("<f", (height / 2 - pixel_y) / ppu))[0]
        except OverflowError as error:
            raise ValueError("Altura fuera del rango float32 de Unity") from error
        if not math.isfinite(y):
            raise ValueError("Altura fuera del rango float32 de Unity")
        return y

    def world(pixel):
        return (pixel[0] - width / 2) / ppu, world_y(pixel[1])

    camera_go, map_go, enemy_go, body_go = 100, 200, 300, 310
    levels = sorted({p["ground"][1] for p in layout["placements"]})
    if len(levels) > 16000:
        raise ValueError("Unity admite hasta 16000 alturas de apoyo distintas en esta escena")
    # Emit the exact same float32 as in each Transform. Reject a loss of
    # ordering rather than turning a different support height into a tie.
    supports = {world_y(level): level for level in levels}
    if len(supports) != len(levels) or any(supports.get(world_y(py), py) != py for _, py in layout["enemy_path"]):
        raise ValueError("Dos alturas de apoyo distintas coinciden en float32 en Unity")
    waypoints = [world(point) for point in layout["enemy_path"]]
    x, y = waypoints[0]
    scene = [_HEADER, _scene_settings(), _map_camera(camera_go, world_size),
             _sprite_node(map_go, "Mapa", _ref(21300000, map_path), -32760, world_size, order=1)]
    scene.append(_node(enemy_go, "Enemigo", [enemy_go + 2], children=[body_go + 1], position=(x, y, 0), order=2))
    scene.append(_doc("MonoBehaviour", enemy_go + 2, _script(enemy_go, "TurretPatrol", None, {
        "waypoints": [_vec(*p) for p in waypoints], "speed": layout["enemy_speed_px_s"] / ppu,
        "body": _ref(body_go + 2), "towerWorldY": list(supports),
    })))
    enemy_w, enemy_h = layout["enemy_size"]
    ground_x, ground_y = layout.get("enemy_ground", (enemy_w / 2, enemy_h - 1))
    unit = layout["art_scale"] / ppu
    center = ((enemy_w / 2 - ground_x) * unit, (ground_y - enemy_h / 2) * unit, 0)
    actor_order = _map_depth(levels, layout["enemy_path"][0][1], actor=True)
    scene.append(_sprite_node(body_go, "Sprite", _ref(21300000, enemy_path), actor_order,
                              (enemy_w * unit, enemy_h * unit), parent=enemy_go + 1, position=center))
    for index, placement in enumerate(layout["placements"]):
        path = prefab_paths[placement["turret"]]
        ground = placement["ground"]
        scene.append(_instance(10000 + index, path, index + 3, world(ground), enemy_go + 1, enemy_go + 2,
                               _map_depth(levels, ground[1], actor=False)))
    return "".join(scene)

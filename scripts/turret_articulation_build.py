"""Bake an authored joint rig into a new, complete tower_turret_v1 sprite package."""
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from PIL import Image

from turret_articulation import ArticulatedHead
from turret_combat import DIRECTIONS, PHASES
from turret_workflow import load_articulation_inputs, load_package


def _child(root, name):
    path=(root/name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"El recurso no está dentro de la carpeta de autoría: {name}")
    return path


def _json(path, value):
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")


def open_rig(spec, folder, rig, rig_dir):
    config=rig["registration"]
    with Image.open(_child(Path(folder).resolve(),config["head"])) as original:
        return ArticulatedHead(original,rig,rig_dir,config["width"],config["pivot"],spec["pivot"],
                               spec["size"],config["depth"],config.get("thickness",1),config.get("spherical",False))


def _copy_art(spec, original, stage, head_path):
    files={spec["base"],spec["projectile"]["file"],head_path}
    files.update(f for f in (spec.get("front"),spec.get("demo_enemy"),spec.get("demo_ground")) if f)
    if "source" in spec:
        files.add(spec["source"]["file"])
    for layer in spec["ambient"]:
        files.update(layer["frames"])
    for path in (original/"arte").glob("*.png"):
        if path.name!="torreta.png":
            files.add(path.relative_to(original).as_posix())
    for name in files:
        source=_child(original,name)
        destination=stage/source.relative_to(original)
        destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source,destination)


def _copy_rig(rig, parent, stage):
    stage.mkdir(parents=True)
    names={rig["core_underpaint"]} if "core_underpaint" in rig else set()
    names.update(p[k] for p in rig["parts"] for k in ("mask","texture") if k in p)
    for name in names:
        source=_child(parent,name)
        dest=stage/source.relative_to(parent)
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source,dest)
    _json(stage/"rig.json",rig)


def authored_inputs(folder,spec):
    """Editable files referenced by a baked package, including the full-resolution master."""
    folder=Path(folder).resolve()
    path=_child(folder,spec["articulation_recipe"])
    rig=json.loads(path.read_text(encoding="utf-8-sig"))
    files={path,_child(folder,rig["registration"]["head"])}
    names=[rig["core_underpaint"]] if "core_underpaint" in rig else []
    names.extend(p[k] for p in rig["parts"] for k in ("mask","texture") if k in p)
    files.update(_child(path.parent,n) for n in names)
    return [file.relative_to(folder).as_posix() for file in sorted(files)]


def validate_baked_ammo(folder, spec):
    """Check the displayed ammo and launch against their own joint at the same pose."""
    path = _child(folder, spec["articulation_recipe"])
    rig = json.loads(path.read_text(encoding="utf-8-sig"))
    model = open_rig(spec, folder, rig, path.parent)
    rotates = spec["projectile"]["rotates"]
    for phase in PHASES:
        states = [model.state(phase, i) for i in range(rig["phases"][phase]["frames"])]
        for sector, direction in enumerate(DIRECTIONS):
            poses = spec["views"][direction][phase]
            location = f"{spec['id']}/{direction}/{phase}"
            if len(poses) != len(states):
                raise ValueError(f"{location}: cantidad de poses distinta a la del rig")
            for i, (pose, state) in enumerate(zip(poses, states)):
                frame = f"{location}[{i}]"
                if pose["loaded"] != state.loaded:
                    raise ValueError(f"{frame}.loaded no coincide con la carga del rig")
                release = phase == "release" and i == 0
                if not state.loaded and not release:
                    continue
                expected = model.ammo(state, sector * 45)
                # Allow authoring tools to round a baked position to a whole pixel.
                if any(abs(a-b) > .500001 for a, b in zip(pose["socket"], expected["socket"])):
                    raise ValueError(f"{frame}.socket {pose['socket']} difiere del rig {expected['socket']}")
                if abs(pose.get("ammo_scale", 1) - expected["ammo_scale"]) > .005001:
                    raise ValueError(f"{frame}.ammo_scale difiere de la escala del rig")
                if rotates:
                    angle = pose.get("ammo_angle", sector * 45)
                    delta = (angle - expected["ammo_angle"] + 180) % 360 - 180
                    # An omitted release angle makes the flight point directly at the target.
                    if abs(delta) > .500001 or (release and "ammo_angle" not in pose):
                        raise ValueError(f"{frame}.ammo_angle difiere de la salida del rig")


def bake_articulation(base, rig_file, destination):
    base,rig_file,destination=(Path(x).resolve() for x in (base,rig_file,destination))
    if destination.exists() or destination.is_relative_to(base):
        raise ValueError("Elegí una carpeta nueva fuera del paquete de entrada")
    spec=load_articulation_inputs(base)
    rig=json.loads(rig_file.read_text(encoding="utf-8-sig"))
    model=open_rig(spec,base,rig,rig_file.parent)
    states={phase:[model.state(phase,i) for i in range(rig["phases"][phase]["frames"])] for phase in PHASES}
    marks=rig.get("witnesses",[])
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=destination.parent,prefix=".articulacion-") as temp:
        stage=Path(temp)/"torreta"
        stage.mkdir()
        _copy_art(spec,base,stage,rig["registration"]["head"])
        _copy_rig(rig,rig_file.parent,stage/"articulacion")
        spec["articulation_recipe"]="articulacion/rig.json"
        views,observations={},{}
        for index,direction in enumerate(DIRECTIONS):
            angle=index*45
            views[direction],observations[direction]={},{}
            cache={}
            path=stage/"capas"/"mecanismo"/direction
            path.mkdir(parents=True)
            for phase,sequence in states.items():
                poses,points=[],[]
                for j,state in enumerate(sequence):
                    if state.signature not in cache:
                        name=path/f"{phase}-{j:02}.png"
                        try:
                            model.paint(state,angle).save(name,compress_level=6)
                        except ValueError as error:
                            raise ValueError(f"{spec['id']}/{direction}/{phase}/{j}: {error}") from error
                        cache[state.signature]=name.relative_to(stage).as_posix()
                    poses.append(dict(file=cache[state.signature],**model.ammo(state,angle)))
                    points.append([[round(float(v),3) for v in model.screen_point(state,m["part"],m["xy"],angle)]
                                   for m in marks])
                views[direction][phase],observations[direction][phase]=poses,points
        spec["views"]=views
        _json(stage/"torreta.json",spec)
        _json(stage/"articulacion/testigos.json",dict(descripcion=rig.get("description",""),
              bordes=marks,coordenadas_de_lienzo=observations))
        built=load_package(stage)
        from turret_workflow import compose_tower
        still=compose_tower(built,spec["initial_direction"],"ready",0,0)
        (stage/"arte").mkdir(exist_ok=True)
        still.save(stage/"arte/torreta.png")
        stage.rename(destination)
    return destination

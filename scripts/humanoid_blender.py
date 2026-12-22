"""Create an editable Blender humanoid armature from a local humanoid_3d output.

Run in Blender background mode. The CLI always creates a new file. Use bake()
in an adapter to add a separate action to an existing rig.
"""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from humanoid_3d import Body, SIDES


def metres(m):
    t = Matrix(m)
    t.translation *= .01
    return t


def bake(rig, name, tracks, *, loop=True, events=None):
    """Bake global skin matrices in cm on unconstrained, parented bones with unit scale."""
    if name in bpy.data.actions:
        raise ValueError("action exists")
    if len({len(t) for t in tracks.values()}) != 1 or set(tracks) != set(rig.data.bones.keys()):
        raise ValueError("expected one track per bone at the same frame rate")
    if rig.animation_data and rig.animation_data.action:
        rig.animation_data.action.use_fake_user = True
        rig.animation_data.action = None
    rest = {b.name:b.matrix_local.copy() for b in rig.data.bones}
    last = {}
    n = len(next(iter(tracks.values())))
    for i in range(n + int(loop)):
        m = {k:metres(t[i%n]) for k,t in tracks.items()}
        for key, deform in m.items():
            b = rig.pose.bones[key]
            if b.parent:
                deform = m[b.parent.name].inverted() @ deform
            local = rest[key].inverted() @ deform @ rest[key]
            loc,q,sc = local.decompose()
            assert max(abs(x-1) for x in sc) < .0001
            if key in last and last[key].dot(q) < 0:
                q.negate()
            b.rotation_mode="QUATERNION"
            b.location=loc
            b.rotation_quaternion=q
            b.scale=(1,1,1)
            for channel in ("location","rotation_quaternion"):
                b.keyframe_insert(data_path=channel,frame=i+1,group=key)
            last[key]=q
    a = rig.animation_data.action
    a.name=name
    a.use_fake_user=True
    a["periodo"]=n
    a["loop"]=loop
    for label, tick in (events or {}).items():
        if not 0 <= tick < n:
            raise ValueError("event outside action: " + label)
        a.pose_markers.new(label).frame = tick + 1
    for fc in a.fcurves:
        for key in fc.keyframe_points:
            key.interpolation="LINEAR"
        if loop:
            fc.modifiers.new("CYCLES")
        else:
            fc.extrapolation = "CONSTANT"
    return a


def pin_toe_midpoints(rig, action, data, names):
    """Refine foot translation between keys on a planted kneel, with a fixed toe origin.

    names maps L/R to the corresponding foot and toe bones on the fitted rig.
    Call after bake() with the one-shot action active. Bone heads are in metres.
    """
    if (str(data['action']) != 'death' or action['loop']
            or rig.animation_data.action != action):
        raise ValueError('expected an active one-shot kneel')
    scene = bpy.context.scene
    for side in names:
        positions = data['toes.'+side][:,:3,3]
        if np.max(abs(positions-positions[0])) > .001:
            raise ValueError('this correction requires a fixed toe')
    for i in range(len(data['pelvis'])-1):
        scene.frame_set(i+1, subframe=.5)
        for side, (foot_key, toe_key) in names.items():
            foot = rig.pose.bones[foot_key]
            toe = rig.pose.bones[toe_key]
            drift = data['toes.'+side][i,:3,3]*.01 - np.array(toe.head)
            if np.linalg.norm(drift) > .000003:
                matrix = foot.matrix.copy()
                matrix.translation += Vector(drift.tolist())
                orientation = foot.rotation_quaternion.copy()
                foot.matrix = matrix
                foot.scale = (1,1,1)
                foot.rotation_quaternion = orientation
                foot.keyframe_insert(data_path='location',frame=i+1.5,group=foot_key)
    for curve in action.fcurves:
        for point in curve.keyframe_points:
            point.interpolation = 'LINEAR'
    scene.frame_set(1)


def layout(body):
    """Neutral anatomical axes are parallel to world axes. Endpoints are in cm."""
    b = body
    bones = {}

    def add(key, parent, base, offset, guide=False):
        bones[key] = (parent, np.asarray(base), np.asarray(base) + offset, guide)
        return bones[key][2]

    hip = np.array([0., 0., b.leg + b.ankle])
    base = add("pelvis", None, hip, [0, 0, b.sacrum])
    waist = add("lumbar", "pelvis", base, [0, 0, b.waist])
    neck = add("chest", "lumbar", waist, [0, -b.neck_forward, b.chest])
    skull = add("neck", "chest", neck, [0, -b.head_forward, b.neck])
    add("head", "neck", skull, [0, 0, .45 * b.chest])
    for side, sign in SIDES:
        def limb(name, parent, p, d, guide=False):
            anchor = parent if parent in ("pelvis", "chest") else f"{parent}.{side}"
            return add(f"{name}.{side}", anchor, p, d, guide)

        joint = hip + [sign*b.hip, 0, 0]
        knee = limb("thigh", "pelvis", joint, [0, 0, -b.thigh])
        ankle = limb("shin", "thigh", knee, [0, 0, -b.shin])
        heel, ball, tip = b.sole()
        toes = limb("foot", "shin", ankle, ball)
        front = limb("toes", "foot", toes, tip)
        marker = [0, 0, b.shin * .065]
        limb("heel", "foot", ankle + heel, marker, True)
        limb("tip", "toes", front, marker, True)
        limb("knee", "shin", knee, [0, -b.shin * .103, 0], True)
        limb("patella", "knee", knee + [0, -b.shin * .103, 0], marker, True)
        collar = waist + [sign*b.sternum, 0, b.shoulder_height]
        shoulder = limb("clavicle", "chest", collar, [sign*b.clavicle, 0, 0])
        blade = shoulder + np.array([-sign*.46, .36, -.18]) * b.clavicle
        limb("scapula", "chest", blade, [0, 0, -.45*b.clavicle], True)
        elbow = limb("arm", "clavicle", shoulder, [0, 0, -b.arm])
        wrist = limb("forearm", "arm", elbow, [0, 0, -b.forearm])
        limb("radius", "forearm", .45*elbow + .55*wrist, [0, 0, -.3*b.forearm], True)
        limb("hand", "forearm", wrist, [0, 0, -.35*b.forearm])
    return bones


def create(data):
    scene = bpy.context.scene
    body = Body(**json.loads(str(data["target"])))
    bones = layout(body)
    arm = bpy.data.armatures.new("Humanoid")
    rig = bpy.data.objects.new("Humanoid", arm)
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    tracks = {}
    for key, (parent, base, end, guide) in bones.items():
        bone = arm.edit_bones.new(key)
        bone.head, bone.tail = base*.01, end*.01
        if parent:
            bone.parent = arm.edit_bones[parent]
        bone.use_deform = not guide
        inverse = np.eye(4)
        inverse[:3, 3] = -base
        tracks[key] = data[key] @ inverse
    bpy.ops.object.mode_set(mode="OBJECT")
    name = str(data.get("action", "walk")).capitalize()
    loop = bool(data.get("loop", name == "Walk"))
    if loop and name in ("Attack", "Death"):
        raise ValueError("attack and death clips must play once")
    a = bake(rig, name, tracks, loop=loop, events=json.loads(str(data.get("events", "{}"))))
    if name == "Death":
        pin_toe_midpoints(rig, a, data, {s:("foot."+s,"toes."+s) for s,_ in SIDES})
    if "travel_cm" in data:
        a["travel_cm"] = np.asarray(data["travel_cm"], dtype=float).tolist()
    if "trigger" in data:
        a["trigger"] = str(data["trigger"])
    scene.frame_start, scene.frame_end = 1, a["periodo"]
    fps = float(data["fps"])
    scene.render.fps = round(fps)
    scene.render.fps_base = round(fps) / fps
    rig["advance_m_s"] = float(data.get("stride", 0)) * .01 * fps / scene.frame_end
    rig["profile"] = str(data["target"])
    scene.frame_set(1)
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            view = area.spaces.active.region_3d
            view.view_location = Vector((0, 0, body.leg / 100))
            view.view_distance = .036 * body.leg
            view.view_perspective = "ORTHO"
            view.view_rotation = Vector((-.7, 1, -.17)).to_track_quat("-Z", "Y")
    return rig


def main():
    if not bpy.app.background:
        raise RuntimeError("run in a dedicated background Blender process")
    source, output = (Path(s).resolve() for s in sys.argv[sys.argv.index("--")+1:])
    if output.exists() or output.suffix.lower() != ".blend":
        raise ValueError("expected a new .blend path")
    with np.load(source, allow_pickle=False) as motion:
        data = dict(motion)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    create(data)
    bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(output))
    rig = bpy.data.objects["Humanoid"]
    n = len(data["pelvis"])
    action = rig.animation_data.action
    loop = bool(action["loop"])
    if {m.name:m.frame-1 for m in action.pose_markers} != json.loads(str(data.get("events", "{}"))):
        raise RuntimeError("event marker mismatch")
    if any(any(m.type == "CYCLES" for m in fc.modifiers) != loop for fc in action.fcurves):
        raise RuntimeError("unexpected cycle modifier")
    for i in range(n + 1):
        bpy.context.scene.frame_set(i + 1)
        for bone in rig.pose.bones:
            k = i%n if loop else min(i, n-1)
            error = np.linalg.norm(np.array(bone.head)*100 - data[bone.name][k, :3, 3])
            if error > .002:
                raise RuntimeError((bone.name, i+1, error))
    print("Verified", action.name, len(rig.data.bones), "bones over", n, "frames",
          "and closure" if loop else "and final hold")


if __name__ == "__main__":
    main()

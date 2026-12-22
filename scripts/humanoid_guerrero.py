"""Adapter for Guerrero V3.3. Supply its original pose() mapping and a calibrated motion.
The wearer, cape and contact offsets are specific to this rig. No mesh is bundled.
"""
import json
import numpy as np

from humanoid_3d import Body, smooth, turn

BONES = dict(Cadera='pelvis', Lumbar='lumbar', Pecho='chest', Cuello='neck', Craneo='head')
for part, name in dict(thigh='Muslo', shin='Pierna', knee='Rodillera', foot='Pie', toes='Puntera',
                       clavicle='Clavicula', arm='Brazo', forearm='Antebrazo', hand='Mano').items():
    for side, suffix in (('L','I'),('R','D')):
        BONES[name+'.'+suffix] = part+'.'+side


def death_skin(data, rig):
    """Return in-place skin transforms in the same order as the V3.3 rest pose."""
    if (str(data['action']) != 'death' or len(data['pelvis']) != 97
            or Body(**json.loads(str(data['target']))) != Body()
            or not np.isclose(float(data['knee_radius_cm']), 11.6)):
        raise ValueError('expected a Guerrero kneel with 11.6 cm knee clearance')
    world, rest = {}, {}
    for key, (parent, origin, orientation, _) in rig.items():
        rest[key] = np.eye(4)
        rest[key][:3,:3] = orientation
        rest[key][:3,3] = origin
        if key in BONES:
            world[key] = data[BONES[key]].copy()
        else:
            world[key] = world[parent] @ np.linalg.inv(rest[parent]) @ rest[key]
    t = np.arange(len(data['pelvis']))
    def ease(a,b):
        return smooth(t,a,b)
    events = json.loads(str(data['events']))
    for suffix, side in [('D','R'),('I','L')]:
        reach = events['knee_'+side]
        cap = world['Rodillera.'+suffix]
        pitch = np.degrees(np.arctan2(cap[:,2,1],cap[:,2,2]))
        cap[:,:3,:3] = turn(0, pitch+(30.-pitch)*ease(reach-11,reach))
    settle = ease(37,70)
    world['Faldon'][:,:3,:3] = turn(0, -9-30*ease(23,35)-8*settle)
    jaw = turn(0, -3-6*ease(9,29)+4*ease(40,83))
    world['Mandibula'][:,:3,:3] = world['Craneo'][:,:3,:3] @ jaw
    # Fold the hem after the knee impact. Segments remain connected at 18 cm.
    for j, hang in enumerate((19,24,31,40,50,61,72)):
        panel = world['Capa.'+str(j+1)]
        if j:
            prev = world['Capa.'+str(j)]
            panel[:,:3,3] = prev[:,:3,3] - prev[:,:3,2]*18
        flutter = ease(28+j,39+j)-ease(39+j,59+j)
        tilt = 9+1.25*j+(18+4.3*j)*ease(8+j*.45,33+j*.38)+(5+j*.9)*settle+6*flutter
        tilt += (hang-tilt)*ease(43+j*1.25,69+3*j)
        panel[:,:3,:3] = turn(0,tilt)
    return np.stack([world[k] @ np.linalg.inv(rest[k]) for k in rig], axis=1)


def tracks(matrices, rig):
    """Add the ten inspection bones of the 49-bone Guerrero armature."""
    if matrices.shape[1:] != (len(rig),4,4):
        raise ValueError('expected one matrix per Guerrero bone')
    result = {key:matrices[:,i] for i,key in enumerate(rig)}
    for suffix in ('.I','.D'):
        for mark, parent in [('Radio','Antebrazo'), ('Escapula','Clavicula'), ('Rotula','Rodillera'),
                             ('Talon','Pie'), ('Extremo','Puntera')]:
            result[mark+suffix] = result[parent+suffix]
    return result

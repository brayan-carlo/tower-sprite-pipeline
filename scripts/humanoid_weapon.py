"""Describe the active surface of a rigid prop and measure it in world space.
Input transforms use columns, right-handed coordinates and centimetres.
Profiles are explicit. A mesh name alone does not define a striking surface.
"""
from dataclasses import dataclass
from pathlib import Path
import json
import numpy as np

def axis(v):
    a=np.asarray(v,dtype=float)
    if a.shape!=(3,) or not np.isfinite(a).all() or abs(np.linalg.norm(a)-1)>1e-5:
        raise ValueError('Expected a unit 3D axis')
    return a

@dataclass(frozen=True)
class Weapon:
    bone: str
    label: str
    parent: str
    mode: str
    longitudinal: tuple=()
    active: tuple=()
    station: float=0.
    tip: float=0.
    stationWidth: float=0.
    stationThickness: float=0.
    window: tuple=()

    @classmethod
    def from_json(cls,path,bone):
        data=json.loads(Path(path).read_text(encoding='utf8'))
        matches=[x for x in data['items'] if x['bone']==bone]
        if data['unit']!='cm' or len(matches)!=1:
            raise ValueError('Supply one profile for '+bone+' in centimetres')
        return cls(**matches[0])

    def __post_init__(self):
        if self.mode not in {'guard','edge','tip','face'} or not all((self.bone,self.label,self.parent)):
            raise ValueError('Unknown prop or action')
        if self.mode=='guard':return
        stem=axis(self.longitudinal)
        contact=axis(self.active)
        if not (0<self.station<=self.tip):
            raise ValueError('Invalid contact location')
        if self.mode=='edge' and (abs(stem@contact)>1e-5 or not 0<self.stationThickness<self.stationWidth):
            raise ValueError('The edge must span the wider axis of the cross section')
        if self.mode=='tip' and (stem@contact<.99999 or self.tip!=self.station):
            raise ValueError('A thrust uses the end of the weapon')

def verify_mesh(local_vertices,gear,tolerance=.08):
    """Probe a known section through vertex rings in the rigid bone frame."""
    p=np.asarray(local_vertices,dtype=float)
    if p.ndim!=2 or p.shape[1]!=3 or not len(p) or not np.isfinite(p).all():
        raise ValueError('Invalid mesh')
    if gear.mode=='guard':return {'role':'guard'}
    l=axis(gear.longitudinal)
    z=p@l
    if abs(z.max()-gear.tip)>tolerance:
        raise ValueError('Profile tip does not match mesh')
    result={'tipCm':float(z.max())}
    if gear.mode!='edge':return result
    e=axis(gear.active)
    ring=p[np.abs(z-gear.station)<=tolerance]
    if len(ring)<4:raise ValueError('Use a station with a measured cross section')
    a=ring@e
    b=ring@np.cross(e,l)
    if (abs(np.ptp(a)-gear.stationWidth)>tolerance or
        abs(np.ptp(b)-gear.stationThickness)>tolerance or
        abs(a.max()-.5*gear.stationWidth)>tolerance or
        abs(b[a.argmax()])>tolerance):
        raise ValueError('Wrong edge, scale or cross section')
    result.update(widthCm=float(np.ptp(a)),thicknessCm=float(np.ptp(b)))
    return result

def measure(world,gear,hz):
    """Return signed edge error in degrees, sampled at the actual contact point.
    A draw along the blade length is allowed. Only the transverse velocity
    determines edge alignment. No force, damage or physical collision is inferred.
    """
    if gear.mode=='guard':raise ValueError('A guard has no active strike')
    p=np.asarray(world,dtype=float)
    if p.ndim!=3 or p.shape[1:]!=(4,4) or len(p)<3 or not np.isfinite(p).all() or not 0<hz<np.inf:
        raise ValueError('Expected sampled world matrices and sample rate')
    r=p[:,:3,:3]
    if np.max(abs(r.transpose(0,2,1)@r-np.eye(3)))>.001 or np.min(np.linalg.det(r))<.999:
        raise ValueError('Weapon transforms must be rigid')
    e=r@axis(gear.active)
    l=r@axis(gear.longitudinal)
    point=p[:,:3,3]+gear.station*l
    if gear.mode=='edge':point+=e*(gear.stationWidth*.5)
    v=np.gradient(point,axis=0)*hz
    dot=lambda a,b: np.einsum('ij,ij->i',a,b)
    forward=dot(v,e)
    if gear.mode=='edge':
        across=dot(v,np.cross(e,l))
    else:
        across=np.linalg.norm(v-forward[:,None]*e,axis=1)
    error=np.degrees(np.arctan2(across,forward))
    error[np.hypot(forward,across)<1.e-5]=np.nan
    return dict(signedError=error,pointCm=point,alongActiveCmS=forward,
                acrossCmS=across,speedCmS=np.linalg.norm(v,axis=1),velocityCmS=v)

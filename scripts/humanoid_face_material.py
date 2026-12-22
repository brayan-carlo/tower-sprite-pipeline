"""Local face charts. The existing body islands keep their exact texels and UVs."""
import numpy as np
from PIL import Image
from humanoid_model import rings, project, axes, smooth
from humanoid_surfaces import chart, noise


def pigment(key,style,p,n,u,v,seed):
    x,y,z=p.transpose(2,0,1)
    nx,ny,nz=n.transpose(2,0,1)
    fleck=noise(p,.61,seed+.5)
    rough=noise(p,.25,seed+2)
    detail=noise(p,1.38,seed+1)
    light=np.clip(.93*nz-.38*ny-.13*nx,-1.,1.)
    mineral=(rough-.5)*.55+(fleck-.5)*.92+(detail-.5)*.5
    k=.78+light*.55+mineral
    k+=.49*((fleck*.64+rough*.36)>.685)
    k-=.28*(np.abs(rough-.55)<.05)
    edge=np.abs(nx)
    def tint(rgb,amount):
        return np.array(rgb)*np.asarray(amount)[...,None]
    if style=='iris':
        k=np.clip(1.04+.19*nz+.12*nx,.53,1.24)
        c=tint([239,174,85],k)+tint([32,57,118],((nz>.25)&(nx<-.12))*.55)
    elif style in ('dark','socket'):
        c=tint([21,16,14],.8+.39*light+.17*mineral)
    elif style=='ivory':
        k=.68+.22*light+.16*mineral
        c=tint([228,216,188],k*(1.-.3*edge))
    elif style in ('beard','hair','chin'):
        line=.5+.5*np.sin(29.*u+z*.24+rough*2.)
        k=.73+.26*light+.59*mineral+.42*line
        c=tint([31,27,24],k)+tint([44,39,35],np.maximum(0.,k-1.05)*1.7)
    elif style in ('lid_dark','lip','muzzle','fold'):
        c=tint([52,46,40],k*(.53 if style=='lid_dark' else .78))
    elif style=='ear':
        rim=(np.abs(nz)+np.abs(ny)*.7)
        helix=np.exp(-((rim-.85)/.2)**2)*smooth(nz,-1.,.4)
        fold=np.exp(-((ny+.25*nz-.12)/.17)**2)*smooth(nz,-.8,.2)
        c=tint([82,79,74],k*(.3+.34*rim+.88*helix+.41*fold))
    else:
        value={'ridge':1.18,'skull':1.,'bone':1.1,'wing':.96,'cheek':1.14,
               'lid':1.2,'jaw':.85,'temple':1.,'jowl':.82}.get(style,1.)
        if style in ('cheek','jowl','jaw','temple'):
            value=value*(.7+.38*smooth(nz,-.34,.52))
        k=value*k
        c=tint([79,76,71],k)+tint([25,20,14],np.maximum(k-1.14,0.))
    return np.clip(np.rint(c/3)*3,6,248).astype('u1')


def face_atlas(model,styles,base_atlas,source,camera,depth,avoid_shoulder,samples=3):
    """Project original pixels only onto the visible surface, with depth-aware rejection."""
    pad=3
    width=base_atlas.width
    ox=0
    oy=base_atlas.height
    line=0
    tiles=[]
    boxes={}
    pixel=np.asarray(source)
    uv=project(model['v'],camera)
    rot=axes(camera['azimuth'],camera['elevation'])
    depth_uv=np.floor((uv-camera['origin']+camera['pivot'])*samples).astype(int)
    if tuple(np.multiply(camera['size'],samples)[::-1])!=depth.shape:
        raise ValueError('Depth and illustration camera differ')
    # Only the newly fitted groups update the UV, blend, shading or texels.
    corners=np.empty((*model['tri'].shape,2),dtype='f4')
    corners[:len(model['corner_uv'])]=model['corner_uv']
    for i,(label,grid,faces) in enumerate(rings(model)):
        if label not in styles:
            continue
        key,style=styles[label]
        pos=model['v'][grid]
        normal=model['vn'][grid]
        local,p,n,u,v=chart(pos,normal,2.25)
        tile=pigment(key,style,p,n,u,v,i+1)
        h,w=tile.shape[:2]
        if w+2*pad>width:
            raise ValueError('Face chart exceeds available width')
        if ox+w+2*pad>width:
            ox=0
            oy+=line
            line=0
        x,y=ox+pad,oy+pad
        boxes[label]=dict(rect=[x,y,w,h],material=style)
        coords=uv[grid]
        sample=np.clip(coords.astype(int),0,np.array(source.size)-1)
        px=depth_uv[grid]
        if (px<0).any() or (px>=depth.shape[::-1]).any():
            raise ValueError('Face outside calibrated camera')
        delta=depth[px[...,1],px[...,0]]-pos@rot[2]
        dot=normal@rot[2]
        visible=(1.-smooth(delta,1.35,3.2))*smooth(dot,-.16,.11)
        visible*=smooth(pixel[sample[:,:,1],sample[:,:,0],3].astype(float),64,182)
        # Protect the eye and mouth construction from double exposures.
        if style in ('skin','ridge','skull','bone','cheek','temple','lid'):
            # Reject oblique texels at the far temple before they stretch in profile.
            visible*=1.-(1.-smooth(dot,.01,.27))*smooth(pos[:,:,0],3.,10.)
        if style=='ear':
            visible*=smooth(dot,.18,.55)
        if style=='iris':
            visible*=.74*smooth(dot,-.08,.44)
        elif style in ('socket','ivory','dark'):
            visible*=.97
        if style in ('hair','beard','chin','jaw','jowl'):
            visible*=1.-smooth(coords[:,:,0],*avoid_shoulder)
        model['tex'][grid]=coords
        model['aux'][grid,:2]=local+[x,y]
        model['aux'][grid,2]=1.-visible
        model['aux'][grid,3]=1.
        model['shade'][grid]=0.
        tc=model['aux'][model['tri'][faces],:2].copy()
        crosses=np.ptp(tc[:,:,0],axis=1)>w*.5
        tc[:,:,0]+=w*(crosses[:,None]&(tc[:,:,0]<x+w*.5))
        tc[:,:,0]=np.clip(tc[:,:,0],x,x+w)
        corners[faces]=tc
        tile=np.pad(tile,((0,0),(pad,pad),(0,0)),mode='wrap')
        tiles.append((ox,oy,np.pad(tile,((pad,pad),(0,0),(0,0)),mode='edge')))
        ox+=w+pad*2
        line=max(line,h+pad*2)
    model['corner_uv']=corners
    atlas=np.zeros((((oy+line+31)//32)*32,width,3),dtype='u1')
    atlas[:base_atlas.height]=np.asarray(base_atlas)
    for x,y,tile in tiles:
        h,w=tile.shape[:2]
        atlas[y:y+h,x:x+w]=tile
    return Image.fromarray(atlas),boxes

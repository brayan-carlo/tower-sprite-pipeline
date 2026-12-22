"""Diagnostics on decoded renders, fitted geometry and unchanged motion.
Visibility and silhouette statistics deliberately remain separate from artistic approval.
"""
import numpy as np
from scipy.ndimage import label
from humanoid_model import axes, skin_batches


def inspect_frame(picture):
    if picture.mode!='RGBA':
        raise ValueError('Review needs decoded RGBA')
    a = np.asarray(picture)
    mask = a[:,:,3]>=128
    if not mask.any():
        raise ValueError('Empty frame')
    row,col = np.nonzero(mask)
    w,h = picture.size
    group,n = label(mask,structure=np.ones((3,3),dtype=int))
    parts = sorted(np.bincount(group.ravel())[1:].tolist(),reverse=True)
    lum = a[mask,:3] @ np.array([.2126,.7152,.0722])
    return dict(area=len(row),margin=int(min(col.min(),row.min(),w-1-col.max(),h-1-row.max())),
                islands=parts[1:],components=int(n),center=[float(col.mean()),float(row.mean())],
                luminance=float(lum.mean()),contrast=float(lum.std()))


def iou(a,b):
    count = int(np.count_nonzero(a|b))
    if not count:
        raise ValueError('Empty comparison region')
    return float(np.count_nonzero(a&b)/count)


def compare_png(source,frame,profile):
    cam = profile['camera']
    w,h = source.size
    x,y = np.subtract(cam['pivot'],cam['origin'])
    if not np.array_equal([x,y],np.rint([x,y])) or min(x,y)<0 or x+w>frame.width or y+h>frame.height:
        raise ValueError('Reference pixels must fit the calibrated frame at native scale')
    x,y = int(x),int(y)
    a = np.zeros((frame.height,frame.width,4),dtype='u1')
    a[y:y+h,x:x+w] = np.array(source)
    b = np.array(frame)
    results = {}
    boxes = {'global':[-x,-y,frame.width-x,frame.height-y],**profile['regions']}
    for key,(l,t,r,d) in boxes.items():
        if not (0<=l+x<r+x<=frame.width and 0<=t+y<d+y<=frame.height):
            raise ValueError('Invalid region '+key)
        sl = np.s_[t+y:d+y,l+x:r+x]
        u,v = a[sl],b[sl]
        p,q = u[:,:,3]>=128,v[:,:,3]>=128
        common = p&q
        if not common.any():
            raise ValueError('Missing foreground in '+key)
        results[key] = dict(iou=iou(p,q),different=int(np.count_nonzero(p^q)),
            color_mae=float(np.abs(u[common,:3].astype(float)-v[common,:3]).mean()),
            at_alpha_64=iou(u[:,:,3]>=64,v[:,:,3]>=64),
            at_alpha_192=iou(u[:,:,3]>=192,v[:,:,3]>=192))
    return results


def compare_region_controls(values,profile):
    errors=[]
    for key,baseline in values['actual'].items():
        now=values['v2'][key]
        if now['iou']+1.e-6 < max(baseline['iou'],profile.get('minimum_iou',{}).get(key,0.)):
            errors.append('silhouette/'+key)
        if now['color_mae'] > baseline['color_mae']+profile.get('color_tolerance',.25):
            errors.append('color/'+key)
    return errors


def prove_rigid(model, clip, labels):
    # A whole rigid accessory needs one common rigid transform for every vertex.
    for name in labels:
        sel = model['group']==list(model['labels']).index(name)
        w = model['weights'][sel]
        bones = np.unique(np.r_[w[w[:,2]<1,0],w[w[:,2]>0,1]]).astype(int)
        if len(bones)!=1:
            raise ValueError('Non-rigid binding '+name)
        linear = clip['skin'][:,bones[0],:3,:3]
        if (not np.allclose(linear.transpose(0,2,1)@linear,np.eye(3),atol=1.e-5)
                or not np.allclose(np.linalg.det(linear),1,atol=1.e-5)):
            raise ValueError('Non-rigid track '+name)


def recommend_pivot(extents, size, pivot, border):
    """One stable origin per heading across all poses. Return None if it cannot fit."""
    x0,y0,x1,y1=np.asarray(extents)
    lo = np.ceil(border-np.array([x0,y0]))
    hi = np.floor(size-border-np.array([x1,y1]))
    if np.any(lo>hi):
        return None
    safe = np.minimum(np.floor((hi-lo)/2),5.)
    chosen = np.where((lo<=pivot)&(pivot<=hi),pivot,np.clip(pivot,lo+safe,hi-safe))
    return chosen.astype(int).tolist()


def preflight(model,clips,profile):
    """Project all vertices at gameplay scale. Never change an existing sprite pivot."""
    conf = profile['game']
    size = conf['size']
    pivot = conf['pivot']
    angles = np.arange(16)*22.5
    rot = np.array([axes(t,conf['elevation'])[:2] for t in angles])
    rot[:,1] *= -1.
    rot *= conf['density']
    extents = {}
    result = dict(actions={},directions={})
    for key,clip in clips.items():
        prove_rigid(model,clip,profile['rigid'])
        heights = []
        bounds = []
        for xyz in skin_batches(model,clip['skin']):
            heights.append(xyz[:,2].min())
            q = (rot.reshape(-1,3)@xyz.T).reshape(len(rot),2,-1)
            bounds.append(np.concatenate([q.min(2),q.max(2)],axis=1))
        extents[key] = np.array(bounds)
        result['actions'][key] = dict(samples=len(bounds),min_z_cm=float(min(heights)),
            max_lowest_z_cm=float(max(heights)),rigid=profile['rigid'],fps=float(clip['fps']))
    for i,az in enumerate(angles):
        q = np.vstack([v[:,i] for v in extents.values()])
        box = np.r_[q[:,:2].min(axis=0),q[:,2:].max(axis=0)]
        suggested = recommend_pivot(box,size,pivot,conf['border'])
        def margin(t):
            edges = np.concatenate((q[:,:2]+t,size-q[:,2:]-t),axis=1)
            return float(edges.min())
        result['directions'][str(float(az))] = dict(original_margin=margin(pivot),
            suggested=suggested,margin=margin(suggested) if suggested is not None else None,
            bounds=box.tolist())
    return result


def check_atlas(model,boxes,atlas):
    uv=model['corner_uv']
    if uv.shape!=(*model['tri'].shape,2) or not np.isfinite(uv).all():
        raise ValueError('Invalid corner UV')
    occupied=np.zeros((atlas.height,atlas.width),dtype=bool)
    groups=model['group'][model['tri'][:,0]]
    for k,name in enumerate(model['labels']):
        x,y,w,h=boxes[name]['rect']
        if not (0<=x<x+w<=atlas.width and 0<=y<y+h<=atlas.height) or occupied[y:y+h,x:x+w].any():
            raise ValueError('Overlapping or invalid UV island '+name)
        occupied[y:y+h,x:x+w]=True
        a=uv[groups==k]
        if (a<[x,y]).any() or (a>[x+w,y+h]).any():
            raise ValueError('UV outside chart '+name)
    return int(occupied.sum())


def check_sculpt(before,after):
    """Detect folded corrections and changes to existing vertices on the floor."""
    n=len(before['v'])
    f=before['tri']
    if not np.array_equal(f,after['tri'][:len(f)]):
        raise ValueError('Missing original face correspondence')
    def normals(model):
        a,b,c=model['v'][f].transpose(1,0,2)
        v=np.cross(b-a,c-a)
        return v/np.maximum(1.e-12,np.linalg.norm(v,axis=1)[:,None])
    dot=np.sum(normals(before)*normals(after),axis=1)
    if np.any(dot<=0):
        raise ValueError('Reversed or degenerate original triangle after sculpt')
    contact=np.flatnonzero(np.abs(before['v'][:,2])<1.e-6)
    if not np.allclose(after['v'][contact],before['v'][contact],atol=1.e-7,rtol=0):
        raise ValueError('Rest contact moved')
    if not np.array_equal(before['weights'][contact],after['weights'][contact]):
        raise ValueError('Changed binding on ground')
    return dict(min_normal_dot=float(dot.min()),ground_vertices=len(contact),
                retained_faces=len(f),additional_vertices=len(after['v'])-n)


def angular_checks(rows):
    """Check the 337.5 to 0 degree boundary as well as the other pairs."""
    if len(rows)!=16 or [r['angle'] for r in rows]!=list(np.arange(16)*22.5):
        raise ValueError('Expected a complete 16-view turn')
    flags=[]
    for i,current in enumerate(rows):
        prev=rows[i-1]
        for version in ['actual','v2']:
            a,b=prev[version],current[version]
            b['area_step']=float(abs(b['area']-a['area'])/max(a['area'],b['area']))
            b['light_step']=float(abs(b['luminance']-a['luminance']))
        b=current['v2']
        ref=current['actual']
        reasons=[]
        if b['margin']<2:
            reasons.append('border')
        if max(b['islands'],default=0)>=4:
            reasons.append('detached')
        if b['area_step']>max(.22,ref['area_step']+.05):
            reasons.append('area_jump')
        if b['light_step']>max(14.,ref['light_step']+4.):
            reasons.append('light_jump')
        if b['contrast']<ref['contrast']*.65:
            reasons.append('contrast')
        if reasons:
            flags.append(dict(angle=current['angle'],reasons=reasons))
    return flags

"""Local fitted character assets. Coordinates in cm, +Z up, forward -Y.
A mesh is a sequence of closed parts made from rings with two bone influences.
"""
from hashlib import sha256
import json
from pathlib import Path
import numpy as np


def axes(azimuth, elevation):
    a, e = np.radians([azimuth, elevation])
    right = np.array([np.cos(a), np.sin(a), 0.])
    front = np.array([np.sin(a), -np.cos(a), 0.])
    return np.stack((right, -front*np.sin(e)+[0,0,np.cos(e)], front*np.cos(e)+[0,0,np.sin(e)]))


def project(points, camera):
    xyz = points @ axes(camera['azimuth'], camera['elevation']).T
    return xyz[..., :2]*[camera['density'], -camera['density']] + camera['origin']


def smooth(x, lo, hi):
    t = np.clip((x-lo)/(hi-lo), 0., 1.)
    return t*t*(3.-2.*t)


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def read_npz(path):
    with np.load(path, allow_pickle=False) as data:
        return dict(data)


def resolve_asset(root, record):
    path = (root / record[0]).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f'Asset absent or outside character directory: {record[0]}')
    if digest(path) != record[1].lower():
        raise ValueError(f'Unexpected source version for {record[0]}')
    return path


def material_name(profile, label):
    found = [name for name, patterns in profile['parts'].items() if label.startswith(tuple(patterns))]
    if len(found) != 1:
        raise ValueError(f'Expected exactly one material for {label}, found {found}')
    return found[0]


def validate_mesh(m, nbones):
    n = len(m['v'])
    if not n or len(set(m['labels'])) != len(m['labels']):
        raise ValueError('Empty model or ambiguous parts')
    for name, width in {'v':3, 'vn':3, 'weights':3, 'tex':2, 'shade':1, 'aux':4, 'group':1}.items():
        shape = (n,width) if width>1 else (n,)
        if m[name].shape != shape or not np.isfinite(m[name]).all():
            raise ValueError('Invalid mesh channel '+name)
    f = m['tri']
    if f.ndim!=2 or f.shape[1]!=3 or not len(f) or f.dtype.kind not in 'iu' or f.min()<0 or f.max()>=n:
        raise ValueError('Invalid triangle')
    g = m['group']
    if g.dtype.kind not in 'iu' or set(g)!=set(range(len(m['labels']))) or np.ptp(g[f],axis=1).any():
        raise ValueError('Unmapped part or triangle across parts')
    w = m['weights']
    if ((w < 0).any() or (w[:,2] > 1).any() or (w[:,:2] >= nbones).any()
            or not np.array_equal(w[:,:2],np.rint(w[:,:2]))):
        raise ValueError('Invalid bone weights')
    if np.any((m['aux'][:,2]<0)|(m['aux'][:,2]>1)):
        raise ValueError('Invalid UV blend')


def load_asset(root, profile):
    from PIL import Image
    if profile.get('version') != 2:
        raise ValueError('Expected fitted asset profile version 2')
    paths = {k:resolve_asset(Path(root),v) for k,v in profile['inputs'].items()}
    with Image.open(paths['image']) as image:
        source = image.convert('RGBA')
    mesh = read_npz(paths['mesh'])
    clips = {k:read_npz(paths[k]) for k in profile['samples']}
    first = next(iter(clips.values()))
    order = first['order'].tolist()
    if len(set(order)) != len(order) or set(profile['required_bones'])-set(order):
        raise ValueError('Missing or ambiguous bones')
    validate_mesh(mesh,len(order))
    for key, c in clips.items():
        n = len(c['skin'])
        if (c['order'].tolist()!=order or not np.array_equal(first['bind'], c['bind'])
                or c['bind'].shape!=(len(order),4,4) or not np.isfinite(c['bind']).all()
                or c['skin'].shape!=(n,len(order),4,4) or not np.isfinite(c['skin']).all()
                or not 0 < float(c['fps']) < 1000 or not all(1<=i<=n for i in profile['samples'][key])):
            raise ValueError(f'Incompatible action {key}')
    for label in mesh['labels']:
        material_name(profile, label)
    return source, mesh, clips, paths


def rings(m):
    # Recover the regular grid from the first quad. Reject arbitrary triangulations.
    for i,label in enumerate(m['labels']):
        idx = np.flatnonzero(m['group']==i)
        ids = np.flatnonzero(m['group'][m['tri'][:,0]]==i)
        faces = m['tri'][ids]-idx[0]
        width = int(faces[0].max())
        if (width<3 or len(idx)%width or len(idx)<2*width or
                idx[-1]-idx[0]+1!=len(idx) or len(faces)!=len(idx)*2-4):
            raise ValueError('Expected contiguous closed rings for '+label)
        grid = idx.reshape(-1,width)
        a = grid[:-1]
        b = np.roll(a,-1,axis=1)
        expected = np.stack((a,b,a+width,b,b+width,a+width),axis=-1).reshape(-1,3)
        if not np.array_equal(np.sort(m['tri'][ids[:len(expected)]],axis=1),np.sort(expected,axis=1)):
            raise ValueError('Unexpected ring topology for '+label)
        yield str(label),grid,ids


def normals(points, old=None):
    along = np.roll(points,-1,axis=1)-np.roll(points,1,axis=1)
    n = np.cross(along, np.gradient(points,axis=0))
    outward = points-points.mean(axis=1,keepdims=True) if old is None else old
    if np.sum(n*outward)<0:
        n *= -1
    return n/np.maximum(1.e-10,np.linalg.norm(n,axis=2,keepdims=True))


def add_part(mesh, name, points, weights):
    h,w = points.shape[:2]
    start = len(mesh['v'])
    loop = np.arange(h*w).reshape(h,w)
    a = loop[:-1]
    b = np.roll(a,-1,axis=1)
    faces = np.stack((a,b,a+w,b,b+w,a+w),axis=-1).reshape(-1,3)
    end = np.array([[0,j+1,j] for j in range(1,w-1)])
    faces = np.concatenate((faces,end,end[:,::-1]+(h-1)*w))
    normal = normals(points)
    p = points.reshape(-1,3)
    tri = p[faces[0]]
    if np.dot(np.cross(tri[1]-tri[0],tri[2]-tri[0]),normal[0,0])<0:
        faces = faces[:,::-1]
    n = len(p)
    changes = dict(v=p,vn=normal.reshape(-1,3),weights=weights.reshape(-1,3),
                   shade=np.zeros(n),tex=np.ones((n,2)),aux=np.ones((n,4)),
                   tri=faces+start,group=np.full(n,len(mesh['labels'])),labels=np.array([name]))
    for key, item in changes.items():
        mesh[key] = np.concatenate((mesh[key],item))


def fit(control, profile, clip):
    m = {k:v.copy() for k,v in control.items()}
    camera = profile['camera']
    right = axes(camera['azimuth'],camera['elevation'])[0]
    parts = list(rings(m))
    for label, idx, _ in parts:
        v = m['v'][idx]
        for band in profile['geometry'].get('bands',[]):
            if not label.startswith(tuple(band['prefix'])):
                continue
            x,y = project(v,camera).transpose(2,0,1)
            curve = np.array(band['curve']).T
            l,r,u,t = [np.interp(y,curve[0],row) for row in curve[1:]]
            delta = u+(t-u)*(x-l)/(r-l)-x
            v += (delta/camera['density'])[...,None]*right
        m['v'][idx] = v
    # Character-specific sculpting is opt-in. The common path needs no ogre names.
    if profile.get('sculpt')=='ogre-v2':
        from humanoid_ogre import sculpt
        sculpt(m,profile,clip)
    elif profile.get('sculpt'):
        raise ValueError('Unsupported sculpt adapter')
    for _,idx,_ in parts:
        if not np.array_equal(control['v'][idx],m['v'][idx]):
            m['vn'][idx] = normals(m['v'][idx],control['vn'][idx])
    validate_mesh(m,len(clip['order']))
    return m


def skin_batches(mesh, samples):
    wt = mesh['weights']
    v = np.column_stack((mesh['v'],np.ones(len(wt))))
    groups = []
    for k,factor in [(0,1.-wt[:,2]),(1,wt[:,2])]:
        for b in np.unique(wt[:,k].astype(int)):
            rows = np.flatnonzero((wt[:,k]==b)&(factor>0))
            if len(rows):
                groups.append((rows,b,v[rows]*factor[rows,None]))
    for sample in samples:
        xyz = np.zeros((len(v),3))
        for rows,b,points in groups:
            xyz[rows] += points@sample[b,:3].T
        yield xyz


def save_json(path, data):
    Path(path).write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf8')

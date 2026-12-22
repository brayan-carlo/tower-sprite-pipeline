"""Offline temple finish on an immutable fitted V2.8 ogre. Build in a new directory."""
from pathlib import Path
import argparse
import subprocess
from shutil import copyfile

import numpy as np
from PIL import Image
from scipy import ndimage
from humanoid_model import axes, digest, read_npz, rings, save_json, smooth, validate_mesh
from humanoid_model_check import check_atlas
from humanoid_surfaces import noise
from humanoid_face_v21 import read, verified, manifest
from humanoid_material_check import check_motion


def region(p):
    """Smooth bilateral support in centimetres for the calibrated ogre only."""
    x,y,z=np.moveaxis(p,-1,0)
    return (smooth(np.abs(x),.8,5.2)*smooth(z,218.5,228.)*(1.-smooth(z,241.,245.))*
            smooth(y,-66.,-57.)*(1.-smooth(y,-31.,-23.)))


def support(model,indices,axis):
    # Spare the rear of the head and surfaces already using their own UVs.
    facing=model['vn'][indices]@axis
    primary=1.-smooth(model['aux'][indices,2],.68,.99)
    return region(model['v'][indices])*smooth(facing,-.60,-.15)*primary


def selected_parts(styles):
    return [k for k,(part,material) in styles.items() if part in ('skull','temple_R','temple_L','facial_plane')]


def detail(p,n):
    light=np.clip(.92*n[...,2]-.36*n[...,1]-.14*n[...,0],-1.,1.)
    slow=noise(p,.25,6.)
    medium=noise(p,.72,4.)
    small=noise(p,1.45,8.)
    grain=.64*(slow-.5)+.72*(medium-.5)+.45*(small-.5)
    brightness=.71+.52*light+grain+.46*(.55*medium+.45*slow>.664)
    return np.clip(brightness[...,None]*np.array([86.,82.,76.]),11,220)


def uv_grid(model,grid,rect):
    """Invert the existing arclength UV knots, including the wrapped ring."""
    x,y,w,h=rect
    uv=model['aux'][grid,:2]-[x,y]
    ui=np.interp(np.arange(w)+.5,np.r_[uv[0,:,0],w],np.arange(grid.shape[1]+1))
    vi=np.interp(np.arange(h)+.5,uv[:,0,1],np.arange(grid.shape[0]))
    coords=np.array(np.meshgrid(vi,ui,indexing='ij'))
    def sample(data):
        circ=np.concatenate([data,data[:,:1]],axis=1)
        return np.stack([ndimage.map_coordinates(a,coords,order=1,mode='nearest')
                        for a in np.moveaxis(circ,-1,0)],axis=-1)
    return sample(model['v'][grid]),sample(model['vn'][grid])


def mineral_tile(previous,pos,n):
    """Carry the painted low frequencies and break bands with stone grain anchored in 3D."""
    low=ndimage.gaussian_filter(previous.astype(float),(1.6,1.6,0),mode=('nearest','wrap','nearest'))
    sparkle=noise(pos,.54,17.)
    fine=noise(pos,1.12,19.)
    chips=.47*sparkle+.53*fine
    result=.45*low+.55*detail(pos,n)
    grain=1.10
    result*=1.+(grain*(.38*(chips>.647)-.22*(chips<.35)+.43*(fine-.5)))[...,None]
    result+=((fine>.78)&(sparkle>.48))[...,None]*np.array([19,18,16])*grain
    return np.rint(result).clip(7,231).astype('u1')


def bake(model,styles,boxes,cam,atlas):
    labels=selected_parts(styles)
    if any(name in model for name in ('temple','temple_map','temple_axis')):
        raise ValueError('Temple remedy already present')
    if len(labels)!=4 or {styles[label][0] for label in labels}!={'skull','facial_plane','temple_L','temple_R'}:
        raise ValueError('Need the calibrated skull, facial plane and two temple surfaces')
    field=np.zeros((len(model['v']),3),dtype='f4')
    pixels=np.asarray(atlas)
    tiles=[]
    rects={}
    # Keep the existing UVs. Per-island offsets account for packing and duplicated seam vertices.
    pad=2
    width=max(boxes[k]['rect'][2] for k in labels)+pad*2
    width=((width+31)//32)*32
    col=row=line=0
    for label,grid,faces in rings(model):
        if label not in labels:
            continue
        x,y,w,h=rect=boxes[label]['rect']
        if col+w+2*pad>width:
            col,row,line=0,row+line,0
        px,py=col+pad,row+pad
        field[grid,:2]=[px-x,py-y]
        field[grid,2]=support(model,grid,axes(cam['azimuth'],cam['elevation'])[2])
        if not (region(model['v'][grid])>.25).any():
            raise ValueError('Temple calibration misses '+label)
        rects[label]=[px,py,w,h]
        pos,n=uv_grid(model,grid,rect)
        tile=mineral_tile(pixels[y:y+h,x:x+w],pos,n)
        tile=np.pad(tile,((0,0),(pad,pad),(0,0)),mode='wrap')
        tiles.append((col,row,np.pad(tile,((pad,pad),(0,0),(0,0)),mode='edge')))
        col+=w+pad*2
        line=max(line,h+pad*2)
    packed=np.zeros((row+line,width,3),dtype='u1')
    for x,y,tile in tiles:
        packed[y:y+tile.shape[0],x:x+tile.shape[1]]=tile
    result=dict(model,temple=field,temple_map=packed,
                temple_axis=axes(cam['azimuth'],cam['elevation'])[2].astype('f4'))
    verify_material(model,result,rects,styles)
    return result,rects


def verify_material(old,new,rects,styles):
    if any(not np.array_equal(old[k],new[k]) for k in old):
        raise ValueError('A V2.8 mesh, binding or UV channel changed')
    field=new['temple']
    h,w=new['temple_map'].shape[:2]
    if (not np.isfinite(field).all() or np.min(field[:,2])<0 or np.max(field[:,2])>1
            or set(rects)!=set(selected_parts(styles))):
        raise ValueError('Invalid temple field')
    names=new['labels'][new['group']]
    if np.any(field[~np.isin(names,list(rects))]):
        raise ValueError('Temple field outside the four permitted parts')
    tri=new['tri']
    groups=names[tri[:,0]]
    for key,(x,y,tw,th) in rects.items():
        ids=groups==key
        uv=new['corner_uv'][ids]+field[tri[ids],:2]
        if (min(x,y)<2 or x+tw+2>w or y+th+2>h or not np.isfinite(uv).all()
                or (uv<[x,y]).any() or (uv>[x+tw,y+th]).any()):
            raise ValueError('Seam outside the mineral tile')
        vertices=names==key
        if not np.allclose(field[vertices,2],support(old,vertices,new['temple_axis']),atol=1e-6):
            raise ValueError('Wrong spatial falloff')

def build(root,out):
    hashes=read(root/'SHA256.json')
    def asset(name):
        return verified(root,hashes,'modelo/'+name)
    cfg=read(asset('perfil.json'))
    prior=read(verified(root,hashes,'controles/revision.json'))
    if (cfg.get('edition')!='V2.8' or cfg.get('candidate')!='v28' or cfg.get('sculpt')!='ogre-v2'
            or prior.get('edition')!='V2.8' or prior.get('status')!='TECHNICAL_PASS'):
        raise ValueError('Expected the verified V2.8 ogre build')
    if digest(asset('original.png'))!=cfg['inputs']['image'][1]:
        raise ValueError('Reference mismatch')
    old=read_npz(asset('v28.npz'))
    atlas=Image.open(asset('materiales.png')).convert('RGB')
    styles=read(asset('piezas.json'))
    boxes=read(asset('islas.json'))
    model,patch=bake(old,styles,boxes,cfg['camera'],atlas)
    cfg.update(edition='V2.9',candidate='v29',control_id='v28',compare_names=['V2.8','V2.9'],
               temple_rects=patch,detail_angles=list(range(16)),color_tolerance=0.)
    report=dict(edition='V2.9',art_approved=False,landmarks=prior['landmarks'],
                control_sha256=digest(root/'SHA256.json'),clip_matrices={},
                vertices=len(old['v']),triangles=len(old['tri']),used_texels=check_atlas(model,boxes,atlas),
                temple_vertices=int(np.count_nonzero(model['temple'][:,2])),
                patch_bytes=int(model['temple_map'].nbytes))
    out.mkdir(parents=True,exist_ok=False)
    folder=out/'modelo'
    for d in (folder,out/'controles',out/'vistas'):
        d.mkdir()
    for name in ('original.png','rostro.json','albedo.png','materiales.png','islas.json','piezas.json','License.txt'):
        copyfile(asset(name),folder/name)
    copyfile(asset('materiales.png'),folder/'materiales-v2.png')
    copyfile(asset('v28.npz'),folder/'actual.npz')
    for key in cfg['samples']:
        name=key+'.npz'
        path=folder/name
        copyfile(asset(name),path)
        clip=read_npz(path)
        if digest(path)!=cfg['inputs'][key][1]:
            raise ValueError('Mismatched action')
        validate_mesh(model,len(clip['order']))
        report['clip_matrices'][key]=check_motion(read_npz(asset(name))['skin'],clip['skin'])
    np.savez_compressed(folder/'v29.npz',**model)
    Image.fromarray(model['temple_map']).save(folder/'sienes.png')
    verify_material(read_npz(folder/'actual.npz'),read_npz(folder/'v29.npz'),patch,styles)
    save_json(folder/'perfil.json',cfg)
    save_json(out/'controles/modelo.json',report)
    return cfg


def run(control,output,blender=None,ffmpeg=None):
    from humanoid_face_review import review
    from humanoid_face_viewer import present
    cfg=build(control,output)
    result=review(control,output)
    if blender:
        hashes=read(control/'SHA256.json')
        for key,scene in read(output/'modelo/rostro.json')['scenes'].items():
            name=Path(scene).name.removesuffix('-V2.blend')
            start=verified(control,hashes,'escenas/'+name+'-V28.blend')
            end=output/'escenas'/(name+'-'+cfg['candidate'].upper()+'.blend')
            subprocess.run([str(blender),'--background','--factory-startup','--disable-autoexec',
                            str(start),'--python-exit-code','1','--python',
                            str(Path(__file__).with_name('humanoid_model_blender.py')),'--',
                            str(output/'modelo'),key,str(end)],check=True)
    present(output,ffmpeg)
    manifest(output)
    print(result['status'],result['flags'],flush=True)
    return 2 if result['flags'] else 0


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('control',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--ffmpeg',type=Path)
    parser.add_argument('--blender',type=Path)
    raise SystemExit(run(**vars(parser.parse_args())))

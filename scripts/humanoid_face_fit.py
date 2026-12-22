"""Rest-space fitting of the V2.1 ogre. The reference camera is used only at build time."""
from pathlib import Path
import argparse
import subprocess
from shutil import copyfile
import numpy as np
from PIL import Image
from humanoid_model import axes, smooth, normals, project, rings, save_json, read_npz, digest, validate_mesh
from humanoid_face import facial_solids, landmark_check
from humanoid_model_check import check_sculpt, compare_png, check_atlas
from humanoid_model_render import Scene
from humanoid_material_check import check_motion
from humanoid_face_v21 import verified, read, manifest
from humanoid_face_review import review
from humanoid_face_viewer import present
from scipy import ndimage
from humanoid_expression import (profile_sculpt, side_pigment, recover_trim, match_crown,
                                 oblique_texture, atlas_samples, adapt_atlas)


EDITIONS=('V2.2','V2.3','V2.4','V2.5','V2.6','V2.7','V2.8')


def refine(a, styles, cam, im, depth):
    rawuv=project(a['v'],cam)
    p0=np.subtract(cam['pivot'],cam['origin'])
    angles=axes(cam['azimuth'],cam['elevation'])
    b={k:v.copy() for k,v in a.items()}
    uv=rawuv
    q=(uv+p0)*3-.5
    normal=a['vn']@angles[2]
    selected=np.array([name in styles for name in a['labels']])[a['group']]
    g=a['labels'][a['group']]
    x,y=uv.T
    edge=np.isin(g,['Piel al hombro','Banda','Manto puente 0','Pasador 0','Torso'])
    edge&=(x>=171)&(x<=193)&(y>=55)&(y<=110)
    dep=ndimage.map_coordinates(depth,q[:,::-1].T,order=1,mode='nearest')
    delta=np.abs(dep-a['v']@angles[2])
    alpha=ndimage.map_coordinates(np.asarray(im)[:,:,3].astype('f'),(uv-.5)[:,::-1].T,order=1,mode='nearest')
    weight=(1-smooth(delta,1.15,3.75))*smooth(normal,-.08,.23)*smooth(alpha,18,122)
    weight[edge]=1-smooth(delta[edge],8.,13.)
    weight[edge & np.isin(g,['Banda','Piel al hombro','Manto puente 0']) & (x>180)&(normal>-.14)&(delta<12.)]=1.
    weight[np.isin(g,['Rostro facial_plane','Craneo','Arco facial 178']) & (x>166)]*=smooth(normal[np.isin(g,['Rostro facial_plane','Craneo','Arco facial 178']) & (x>166)],.32,.69)
    chin=selected&(y>=62)&(x>=177)&np.isin(g,[name for name,(key,style) in styles.items() if style in ('lip','jaw','beard','hair','chin','jowl','skin')])
    weight[chin]=np.maximum(weight[chin],(1-smooth(delta[chin],.8,2.4))*smooth(normal[chin],-.3,.06))
    weight*=np.where(edge,smooth(x,172,176)*(1-smooth(x,187,193))*smooth(y,55,62)*(1-smooth(y,102,110)),selected)
    b['tex'][edge]=rawuv[edge]
    b['aux'][:,2]*=1-weight
    b['shade']*=1-weight
    b['tex'][selected]=rawuv[selected]
    def move(k,xdir,ydir):
        b['v'][:]+=((k*xdir)[:,None]*angles[0]-(k*ydir)[:,None]*angles[1])/cam['density']
    # Calibrated crown, temple, orbital rim and chin. The offsets are baked once.
    move(selected*(1-smooth(y,12,27)),.0,1.95)
    move(selected*smooth(x,139,167)*smooth(y,14,18)*(1-smooth(y,22,26)),1.,0)
    move(selected*(1-smooth(x,133,142))*smooth(y,17,25)*(1-smooth(y,27,31)),1.7,0.)
    move(selected*smooth(x,170,181)*smooth(y,44,48)*(1-smooth(y,50,53)),-.43,0)
    move(selected*smooth(x,173,181)*smooth(y,53,59)*(1-smooth(y,61,64)),-.48,0)
    move(selected*smooth(x,176,182)*smooth(y,34,37)*(1-smooth(y,44,46)),.32,0)
    move(chin*smooth(x,177,182)*smooth(y,63,73)*(1-smooth(y,90,96)),-1.,0)
    b['tex'][selected]=project(b['v'][selected],cam)
    b['aux'][chin,2]=np.maximum(b['aux'][chin,2],smooth(b['tex'][chin,0],180.88,181.9))
    gmask=selected&(normal<.35)&(x>170)&(y<60)
    b['aux'][gmask,2]=np.maximum(b['aux'][gmask,2],1-smooth(normal[gmask],-.12,.26))
    for label,grid,_ in rings(b):
        if label in styles: b['vn'][grid]=normals(b['v'][grid])

    b['tex'][selected,1]+=im.height

    return b,edge


def albedo(reference, colors, trim=False, separate=False):
    # Two UV islands. A hidden jaw must never acquire the neighboring leather.
    height,width=reference.shape[:2]
    y,x=np.indices((height,width))
    skin=((x>=180)&(y>=65))
    cheek=colors.copy()
    cheek[skin,:3]=np.minimum(cheek[skin,:3].mean(axis=1,keepdims=True),36)*[1.06,1.,.94]
    gear=reference.copy()
    cover=(x>=174)&(x<=190)&(y>=54)&(y<=105)
    gear[cover]=np.rint(colors[cover]).clip(0,255)
    if trim:
        # Avoid chromatic fringes from near-transparent edge texels at the fastening.
        edge=cover&(reference[:,:,3]<128)
        gear[edge,:3]=np.array([29,25,22])
        chroma=gear[:,:,0].astype(float)-gear[:,:,1]
        red=cover&(chroma>32)
        gear[red,0]=gear[red,1].astype(float)+32
        if separate:
            # Wearer's shoulder beneath the top buckle. Keep warm highlights on the gear.
            contact=((x>=177)&(x<=180)&(y>=61)&(y<=70))|((x>=180)&(x<=183)&(y>=61)&(y<66))
            tone=gear[contact,:3].mean(axis=1,keepdims=True)
            gear[contact,:3]=np.clip(tone*[1.04,1.,.97],14,72)
            gear[contact,3]=255
    return Image.fromarray(np.rint(np.vstack((gear,cheek))).clip(0,255).astype('u1'))


def train(model, source, atlas, cfg, spec, rest, stage, out, rounds, samples=None):
    """Fit bounded albedo in the UV chart, never copy generated pixels onto a frame."""
    reference=np.asarray(source)
    colors=reference.astype(float)
    active=np.zeros(reference.shape[:2],bool)
    active[9:109,123:190]=True
    active&=reference[...,3]>=128
    phase=EDITIONS.index(cfg['edition'])
    history=[]
    if samples is not None:
        actual=np.asarray(atlas).reshape(-1,3).astype(float)
        local=actual.copy()
    lower=reference[:,:,:3]*.42-6
    upper=reference[:,:,:3]*1.95+8
    cam=cfg['camera']
    x,y=np.subtract(cam['pivot'],cam['origin'])
    pick=dict(cfg,regions={**cfg['regions'],**spec['regions_px']})
    for i in range(rounds+1):
        pigment=albedo(reference,colors,phase>=4,phase>=5)
        renderer=Scene(model,pigment,*cam['size'],3,context=stage.ctx,atlas=atlas)
        frame=renderer.draw(rest,cam['azimuth'],cam['elevation'],cam['density'],cam['pivot'])
        score=compare_png(source,frame,pick)
        history.append({k:stat['color_mae'] for k,stat in score.items()})
        if i==0 or i==rounds:
            prefix=('initial' if phase>=2 else 'v22') if i==0 else cfg['candidate']
            frame.save(out/f'{prefix}-camara.png')
            pigment.save(out/f'{prefix}-albedo.png')
        if i==rounds:
            break
        pix=np.asarray(frame)[y:y+source.height,x:x+source.width]
        active &= pix[...,3]>=128
        diff=reference[:,:,:3].astype(float)-pix[:,:,:3]
        gain=colors[:,:,:3]+1.06*diff
        colors[active,:3]=np.clip(gain,lower,upper)[active]
        if samples is not None:
            adapt_atlas(samples,actual,local,diff,active)
            atlas=Image.fromarray(np.rint(local).astype('u1').reshape(atlas.height,atlas.width,3))
    return pigment,history,atlas


def affected_triangles(before,model,styles,height):
    """Cover faces touched by a local UV/blend edit, including interpolation on seams."""
    touched=np.isin(model['labels'][model['group']],list(styles))
    for channel in ('tex','aux','shade'):
        changed=before[channel]!=model[channel]
        touched|=changed if changed.ndim==1 else changed.any(axis=1)
    tri=model['tri']
    uv=model['tex'][tri]
    lo,hi=uv.min(axis=1),uv.max(axis=1)
    overlap=(lo[:,0]<191)&(hi[:,0]>=174)&(lo[:,1]<106)&(hi[:,1]>=54)
    touched[tri[overlap]]=True
    if not np.array_equal(before['weights'],model['weights']):
        raise ValueError('Movement binding changed')
    if not np.array_equal(before['tri'],tri) or not np.array_equal(before['corner_uv'],model['corner_uv']):
        raise ValueError('Changed topology or base atlas')
    return touched


def build(root, framing, out, edition='V2.8'):
    if edition not in EDITIONS:
        raise ValueError('Choose a registered ogre study')
    phase=EDITIONS.index(edition)
    rounds=0 if not phase else (16 if phase>=6 else 6)
    samples=None
    expression,bilateral,contour=phase>=2,phase>=3,phase>=4
    label=edition.replace('.','').lower()
    hashes=read(root/'SHA256.json')
    def asset(name):
        return verified(root,hashes,'modelo/'+name)
    cfg=read(asset('perfil.json'))
    if cfg.get('edition')!='V2.1' or cfg.get('sculpt')!='ogre-v2':
        raise ValueError('Expected a verified fitted V2.1 ogre')
    parent=read(framing/'SHA256.json')
    previous=read(verified(framing,parent,'controles/revision.json'))
    control=read(verified(root,hashes,'controles/revision.json'))
    if digest(framing/'SHA256.json')!=control['control_sha256']:
        raise ValueError('The camera source is not the original V2 package')
    cfg['pivots']={f'{k}_-{i:02d}':row['pivot'] for k,rows in previous['game'].items()
                   for i,row in enumerate(rows)}
    cfg.update(control_id='v21',candidate=label,edition=edition,compare_names=['V2.1',edition])
    spec=read(asset('rostro.json'))
    styles=read(asset('piezas.json'))
    source=Image.open(asset('original.png')).convert('RGBA')
    atlas=Image.open(asset('materiales.png')).convert('RGB')
    data=read_npz(asset('v21.npz'))
    clips={name:read_npz(asset(name+'.npz')) for name in cfg['samples']}
    order=clips['walk']['order'].tolist()
    rest=np.repeat(np.eye(4)[None],len(order),axis=0)
    cam=cfg['camera']
    stage=Scene(data,source,*cam['size'],3,atlas=atlas)
    stage.draw(rest,cam['azimuth'],cam['elevation'],cam['density'],cam['pivot'])
    model,edge=refine(data,styles,cam,source,stage.depth())
    if expression:
        profile_sculpt(model,styles,cam,source.height)
    if bilateral:
        calibration=Scene(model,albedo(np.asarray(source),np.asarray(source).astype(float)),*cam['size'],3,
                          context=stage.ctx,atlas=atlas)
        initial=calibration.draw(rest,cam['azimuth'],cam['elevation'],cam['density'],cam['pivot'])
        if contour:
            cfg['crown']=match_crown(model,styles,cam,source,initial)
            calibration=Scene(model,albedo(np.asarray(source),np.asarray(source).astype(float),True),
                              *cam['size'],3,context=stage.ctx,atlas=atlas)
            calibration.draw(rest,cam['azimuth'],cam['elevation'],cam['density'],cam['pivot'])
        atlas=side_pigment(model,styles,read(asset('islas.json')),cam,source,atlas,calibration.depth(),.78)
        recover_trim(model,cam,calibration,rest)
        if contour:
            # Keep the authored far iris visible at grazing incidence without a second glint.
            far=np.flatnonzero(model['labels'][model['group']]=='Iris lejano')
            facing=model['vn'][far] @ axes(cam['azimuth'],cam['elevation'])[2]
            model['aux'][far,2]*=1.-smooth(facing,.08,.32)
        if phase>=5:
            u,v=project(model['v'],cam).T
            collar=(model['labels'][model['group']]=='Torso')&(u>=173)&(u<193)&(v>=55)&(v<=75)
            model['aux'][collar,2]=np.maximum(model['aux'][collar,2],.84*(1.-smooth(v[collar],67,72)))
            model['aux'][far,2]*=1.-smooth(facing,.02,.23)
        if phase>=6:
            oblique_texture(model,styles,cam)
            lookup=Scene(model,source,*cam['size'],3,context=stage.ctx,atlas=atlas)
            samples=atlas_samples(lookup,rest,cam,source,atlas,styles,read(asset('islas.json')))
            cfg['facial_atlas_texels']=len(samples[0])
    validate_mesh(model,len(order))
    check=check_sculpt(data,model)
    touched=affected_triangles(data,model,styles,source.height)
    body=~np.isin(data['labels'][data['group']],list(styles))
    if not np.array_equal(data['v'][body],model['v'][body]):
        raise ValueError('Body geometry changed')
    out.mkdir(parents=True,exist_ok=False)
    folder,qa=out/'modelo',out/'controles'
    for directory in (folder,qa,out/'vistas'):
        directory.mkdir()
    pigment,history,atlas=train(model,source,atlas,cfg,spec,rest,stage,qa,rounds,samples)
    for name in ('original.png','islas.json','piezas.json','rostro.json','License.txt','materiales.png'):
        copyfile(asset(name),folder/name)
    copyfile(asset('v21.npz'),folder/'actual.npz')
    copyfile(asset('materiales.png'),folder/'materiales-v2.png')
    if bilateral:
        atlas.save(folder/'materiales.png')
    pigment.save(folder/'albedo.png')
    save_json(folder/'perfil.json',cfg)
    np.save(folder/'material-mask.npy',touched,allow_pickle=False)
    np.savez_compressed(folder/(label+'.npz'),**model)
    matrices={}
    for name,clip in clips.items():
        path=folder/(name+'.npz')
        copyfile(asset(path.name),path)
        if digest(path)!=cfg['inputs'][name][1] or clip['order'].tolist()!=order:
            raise ValueError('Unmatched action')
        matrices[name]=check_motion(clip['skin'],read_npz(path)['skin'])
    report=dict(edition=edition,history=history,sculpt=check,art_approved=False,
                body_vertices=int(body.sum()),adjusted_gear_vertices=int(edge.sum()),
                vertices=len(model['v']),triangles=len(model['tri']),clip_matrices=matrices,
                landmarks=landmark_check(model,spec,cam),control_sha256=digest(root/'SHA256.json'),
                used_texels=check_atlas(model,read(asset('islas.json')),atlas),
                solid_volumes_cm3=facial_solids(model,styles))
    save_json(qa/'modelo.json',report)
    return cfg


def run(root,framing,out,ffmpeg=None,blender=None,edition='V2.8'):
    cfg=build(root,framing,out,edition)
    result=review(root,out)
    present(out,ffmpeg)
    if blender:
        for key,scene in read(out/'modelo'/'rostro.json')['scenes'].items():
            name=Path(scene).name.removesuffix('-V2.blend')
            source=verified(root,read(root/'SHA256.json'),'escenas/'+name+'-V21.blend')
            target=out/'escenas'/(name+'-'+cfg['candidate'].upper()+'.blend')
            subprocess.run([str(blender),'--background','--factory-startup','--disable-autoexec',
                            str(source),'--python-exit-code','1','--python',
                            str(Path(__file__).with_name('humanoid_model_blender.py')),'--',
                            str(out/'modelo'),key,str(target)],check=True)
    manifest(out)
    print(result['status'],result['flags'],flush=True)
    return 2 if result['flags'] else 0


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ('control','framing','output'):
        parser.add_argument(arg,type=Path)
    parser.add_argument('--ffmpeg',type=Path)
    parser.add_argument('--blender',type=Path)
    variants=parser.add_mutually_exclusive_group()
    variants.add_argument('--edition',choices=EDITIONS,default='V2.8')
    for flag,version in zip(('geometry-only','calibrated','expression','bilateral','contour'),EDITIONS):
        variants.add_argument('--'+flag,action='store_const',dest='edition',const=version)
    opt=parser.parse_args()
    raise SystemExit(run(opt.control,opt.framing,opt.output,opt.ffmpeg,opt.blender,opt.edition))

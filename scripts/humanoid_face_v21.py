"""Build and review a local facial variant of a calibrated V2 character."""
import argparse
import subprocess
import json
from pathlib import Path
from shutil import copyfile
import numpy as np
from PIL import Image
from humanoid_model import digest, read_npz, validate_mesh, save_json
from humanoid_model_render import Scene
from humanoid_model_check import check_atlas
from humanoid_material_check import check_motion
from humanoid_face import sculpt_face, landmark_check, facial_solids
from humanoid_face_material import face_atlas


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def protected_body(old, new, styles):
    """Original body attributes, triangle order and UVs are invariant."""
    n=len(old['v'])
    f=len(old['tri'])
    if not np.array_equal(old['labels'],new['labels'][:len(old['labels'])]):
        raise ValueError('Reordered body groups')
    facial=np.isin(old['labels'][old['group']],list(styles))
    for key in ('group','weights','v','vn','tex','shade','aux'):
        keep=np.ones(n,dtype=bool) if key in ('group','weights') else ~facial
        if not np.array_equal(old[key][keep],new[key][:n][keep]):
            raise ValueError('Changed body or binding '+key)
    body=~facial[old['tri'][:,0]]
    for key in ('tri','corner_uv'):
        if not np.array_equal(old[key][body],new[key][:f][body]):
            raise ValueError('Changed body triangles or UV')
    if not np.isin(new['labels'][new['group'][n:]],list(styles)).all():
        raise ValueError('Unknown new geometry')
    return int((~facial).sum())


def verified(root, hashes, relative):
    file=(root/relative).resolve()
    if not file.is_relative_to(root.resolve()) or digest(file)!=hashes[relative]:
        raise ValueError('Changed or missing V2 input '+relative)
    return file


def build(spec_path, root, out):
    spec=read(spec_path)
    hashes=read(root/'SHA256.json')
    def asset(name):
        return verified(root,hashes,'modelo/'+name)
    cfg=read(asset('perfil.json'))
    if cfg.get('sculpt')!=spec['base'] or cfg.get('edition','V2')!='V2':
        raise ValueError('This face requires its fitted V2 base')
    clips={k:read_npz(asset(k+'.npz')) for k in cfg['samples']}
    first=next(iter(clips.values()))
    order=first['order'].tolist()
    for key,clip in clips.items():
        if (clip['order'].tolist()!=order or not np.array_equal(clip['bind'],first['bind'])
                or digest(asset(key+'.npz'))!=cfg['inputs'][key][1]):
            raise ValueError('Wrong animation '+key)
    old=read_npz(asset('v2.npz'))
    validate_mesh(old,len(order))
    source=Image.open(asset('original.png')).convert('RGBA')
    original_atlas=Image.open(asset('materiales.png')).convert('RGB')
    boxes=read(asset('islas.json'))
    check_atlas(old,boxes,original_atlas)
    new,styles=sculpt_face(old,spec,order,cfg['camera'])
    cam=cfg['camera']
    rest=np.repeat(np.eye(4)[None],len(order),axis=0)
    stage=Scene(new,source,*cam['size'],3)
    stage.draw(rest,cam['azimuth'],cam['elevation'],cam['density'],cam['pivot'])
    atlas,patches=face_atlas(new,styles,original_atlas,source,cam,stage.depth(),spec['avoid_shoulder_px'])
    boxes.update(patches)
    validate_mesh(new,len(order))
    if not np.array_equal(np.asarray(atlas)[:original_atlas.height],np.asarray(original_atlas)):
        raise ValueError('Changed V2 atlas')
    report=dict(solid_volumes_cm3=facial_solids(new,styles),vertices=len(new['v']),triangles=len(new['tri']),islands=len(boxes),
                facial_pieces=len(styles),atlas_size=atlas.size,used_texels=check_atlas(new,boxes,atlas),
                body_vertices=protected_body(old,new,styles),landmarks=landmark_check(new,spec,cam),
                clip_matrices={},control_sha256=digest(root/'SHA256.json'),art_approved=False)
    cfg['edition']='V2.1'
    cfg['clearance']['parts'][spec['skull_group']].append('Rostro ')
    out.mkdir(parents=True,exist_ok=False)
    folder=out/'modelo'
    folder.mkdir()
    (out/'controles').mkdir()
    (out/'vistas').mkdir()
    for src,dst in [('v2.npz','actual.npz'),('materiales.png','materiales-v2.png'),
                    ('original.png','original.png'),('License.txt','License.txt')]:
        copyfile(asset(src),folder/dst)
    for key,clip in clips.items():
        name=key+'.npz'
        copyfile(asset(name),folder/name)
        verified(out,{f'modelo/{name}':cfg['inputs'][key][1]},f'modelo/{name}')
        report['clip_matrices'][key]=check_motion(clip['skin'],read_npz(folder/name)['skin'])
    save_json(folder/'perfil.json',cfg)
    save_json(folder/'rostro.json',spec)
    save_json(folder/'piezas.json',styles)
    save_json(folder/'islas.json',boxes)
    np.savez_compressed(folder/'v21.npz',**new)
    atlas.save(folder/'materiales.png')
    save_json(out/'controles'/'modelo.json',report)
    return report


def scenes(blender,root,out):
    config=read(out/'modelo'/'rostro.json')
    hashes=read(root/'SHA256.json')
    for key,filename in config['scenes'].items():
        if Path(filename).name!=filename or not filename.endswith('-V2.blend'):
            raise ValueError('Use named V2 scene controls')
        source=verified(root,hashes,'escenas/'+filename)
        target=out/'escenas'/filename.replace('-V2.blend','-V21.blend')
        subprocess.run([str(blender),'--background','--factory-startup','--disable-autoexec',
                        str(source),'--python-exit-code','1','--python',
                        str(Path(__file__).with_name('humanoid_model_blender.py')),'--',
                        str(out/'modelo'),key,str(target)],check=True)


def manifest(out):
    save_json(out/'SHA256.json',{p.relative_to(out).as_posix():digest(p)
              for p in sorted(out.rglob('*')) if p.is_file() and p!=out/'SHA256.json'})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile',type=Path)
    parser.add_argument('control',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--blender',type=Path,help='Rebuild and validate the source clips in Blender')
    parser.add_argument('--ffmpeg',type=Path,help='Also encode a matched turntable')
    args=parser.parse_args()
    build(args.profile,args.control,args.output)
    from humanoid_face_review import review
    from humanoid_face_viewer import present
    result=review(args.control,args.output)
    present(args.output,args.ffmpeg)
    if args.blender:
        scenes(args.blender,args.control,args.output)
    manifest(args.output)
    print(result['status'],result['flags'])
    return 2 if result['flags'] else 0


if __name__=='__main__':
    raise SystemExit(main())

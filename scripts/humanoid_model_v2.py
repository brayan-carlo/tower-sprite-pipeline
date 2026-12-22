"""Build a new fitted humanoid variant and review it against its character package."""
import argparse
from pathlib import Path
import json
from shutil import copyfile
import numpy as np
from PIL import Image
from humanoid_model import load_asset, fit, save_json, digest, read_npz
from humanoid_model_check import (inspect_frame, compare_png, compare_region_controls,
                                  check_atlas, preflight, angular_checks, check_sculpt)
from humanoid_surfaces import bake_atlas, projected_chart
from humanoid_model_render import Scene


def render_pair(models,source,atlas,size,ctx=None,ss=3):
    a=Scene(models[0],source,*size,ss,context=ctx)
    b=Scene(models[1],source,*size,ss,context=a.ctx,atlas=atlas)
    return dict(actual=a,v2=b)


def checked_save(image,path):
    image.save(path,compress_level=3)
    with Image.open(path) as decoded:
        if decoded.mode!=image.mode or decoded.tobytes()!=image.tobytes():
            raise ValueError('PNG roundtrip failed for '+str(path))
        return inspect_frame(decoded) if decoded.mode=='RGBA' else None


def review_game(out,profile,models,source,atlas,clips,framing,ctx=None):
    """Decode both versions in the proposed fixed cell per direction. Preview only."""
    conf=profile['game']
    size=conf['size']
    if any(x['suggested'] is None for x in framing['directions'].values()):
        return {},[{'shot':'game','reasons':['need_larger_cell']}]
    pair=render_pair(models,source,atlas,(size,size),ctx,ss=4)
    results={}
    errors=[]
    for key,selected in profile.get('game_samples',{}).items():
        for frame in selected:
            if frame not in profile['samples'][key]:
                raise ValueError('Game pose needs a matching model proof')
            label=f'game-{key}-{frame}'
            rows=[]
            for j in range(16):
                angle=j*22.5
                pivot=framing['directions'][str(angle)]['suggested']
                row=dict(angle=angle,pivot=pivot)
                for name,stage in pair.items():
                    image=stage.draw(clips[key]['skin'][frame-1],angle,conf['elevation'],conf['density'],pivot)
                    row[name]=checked_save(image,out/'vistas'/f'{label}-{name}-{j:02d}.png')
                    if row[name]['margin']<conf['border']:
                        errors.append(dict(shot=label,version=name,angle=angle,reasons=['border']))
                rows.append(row)
            results[label]=rows
    save_json(out/'controles'/'juego.json',results)
    return results,errors


def portable_profile(profile):
    names={'mesh':'actual.npz','image':'original.png'}
    files={k:[names.get(k,k+'.npz'),v[1]] for k,v in profile['inputs'].items()}
    if len(set(x[0] for x in files.values()))!=len(files):
        raise ValueError('Conflicting package filenames')
    return dict(profile,inputs=files)


def compile_model(profile,root,out):
    source,control,clips,paths=load_asset(root,profile)
    out.mkdir(parents=True,exist_ok=False)
    folder=out/'modelo'
    folder.mkdir()
    save_json(folder/'perfil.json',profile)
    local=portable_profile(profile)
    save_json(folder/'perfil-local.json',local)
    for k,path in paths.items():
        if not k.isidentifier():
            raise ValueError('Use an identifier for each asset')
        target=folder/local['inputs'][k][0]
        copyfile(path,target)
        if digest(target)!=profile['inputs'][k][1].lower():
            raise ValueError('Input changed during copy')
    data=next(iter(clips.values()))
    model=fit(control,profile,data)
    geometry=check_sculpt(control,model)
    cam=profile['camera']
    rest=np.repeat(np.eye(4)[None],len(data['order']),axis=0)
    probe=Scene(model,source,*cam['size'],3)
    probe.draw(rest,cam['azimuth'],cam['elevation'],cam['density'],cam['pivot'])
    visibility=projected_chart(model,control,source,cam,probe.depth())
    atlas,boxes=bake_atlas(model,profile)
    area=check_atlas(model,boxes,atlas)
    checked_save(atlas,folder/'materiales.png')
    save_json(folder/'islas.json',boxes)
    np.savez_compressed(folder/'v2.npz',**model)
    model=read_npz(folder/'v2.npz')
    check_atlas(model,boxes,atlas)
    print('model',len(model['v']),len(boxes),'parts',flush=True)
    qa=out/'controles'
    qa.mkdir()
    pictures=out/'vistas'
    pictures.mkdir()
    models=(control,model)
    pair=render_pair(models,source,atlas,cam['size'],probe.ctx)
    report=dict(vertices=len(model['v']),triangles=len(model['tri']),islands=len(boxes),
                sculpt=geometry,atlas_size=atlas.size,used_texels=area,visibility=visibility,
                reference={},flags=[],angles={},checks={},art_approved=False)
    for name,stage in pair.items():
        frame=stage.draw(rest,cam['azimuth'],cam['elevation'],cam['density'],cam['pivot'])
        path=pictures/f'png-{name}.png'
        checked_save(frame,path)
        with Image.open(path) as decoded:
            report['reference'][name]=compare_png(source,decoded,profile)
    report['checks']['reference']=compare_region_controls(report['reference'],profile)
    # Wider canvas for an arm in full extension. Same scale, pose and projection.
    wide_size=profile.get('action_size',[600,464])
    wide=render_pair(models,source,atlas,wide_size,probe.ctx)
    def turn(key,pose,stages,pivot):
        rows=[]
        for j in range(16):
            angle=j*22.5
            row={'angle':angle}
            for name,stage in stages.items():
                args=(pose,angle,cam['elevation'],cam['density'],pivot)
                frame=stage.draw(*args)
                file=pictures/f'{key}-{name}-{j:02d}.png'
                row[name]=checked_save(frame,file)
                if key=='reposo':
                    row[name]['secondary_weight']=stage.draw(*args,clay=2)
            rows.append(row)
        flags=angular_checks(rows)
        print(key,'flags',flags,flush=True)
        report['flags'].extend(dict(shot=key,**f) for f in flags)
        report['angles'][key]=rows
        save_json(qa/(key+'.json'),rows)
    turn('reposo',rest,pair,cam['pivot'])
    for k,indices in profile['samples'].items():
        for tick in indices:
            turn(f'{k}-{tick}',clips[k]['skin'][tick-1],wide,
                 [wide_size[0]//2,wide_size[1]-cam['size'][1]+cam['pivot'][1]])
    framing=preflight(model,clips,profile)
    save_json(qa/'encuadre.json',framing)
    report['game'],game_errors=review_game(out,profile,models,source,atlas,clips,framing,probe.ctx)
    report['flags'].extend(game_errors)
    report['checks']['floor']=[k for k,c in framing['actions'].items() if c['min_z_cm']<-.01]
    report['checks']['fit']=[k for k,d in framing['directions'].items() if d['suggested'] is None]
    report['checks']['input_hashes']={k:digest(p) for k,p in paths.items()}
    report['checks']['changed_inputs']=[k for k,p in paths.items() if digest(p)!=profile['inputs'][k][1].lower()]
    report['status']='REVIEW' if report['flags'] or any(
        v for k,v in report['checks'].items() if k!='input_hashes') else 'TECHNICAL_PASS'
    save_json(qa/'revision.json',report)
    from humanoid_model_viewer import build
    build(out)
    print(report['status'],report['checks'],flush=True)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile',type=Path)
    parser.add_argument('root',type=Path,help='Local fitted character package')
    parser.add_argument('output',type=Path,help='Must not already exist')
    args=parser.parse_args()
    result=compile_model(json.loads(args.profile.read_text(encoding='utf8')),args.root,args.output)
    if result['status']!='TECHNICAL_PASS':
        raise SystemExit(2)

"""Per-surface visibility, full-body regression and camera-matched close-ups."""
import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation
from humanoid_model import axes, digest, read_npz, save_json
from humanoid_model_render import Scene
from humanoid_model_check import angular_checks, compare_png, inspect_frame, preflight
from humanoid_material_check import check_geometry_frame, check_material_frame
from humanoid_face_v21 import read, verified


def id_mesh(model, styles):
    tags={'eye_R':80,'eye_L':110,'socket_R':140,'socket_L':170,'mouth':200}
    labels=np.zeros(len(model['labels']),dtype='f4')
    for j,name in enumerate(model['labels']):
        if name in styles:
            key,style=styles[name]
            labels[j]=(230 if style=='ivory' else tags.get(key,32))/255.
    aux=model['aux'].copy()
    aux[:,2]=labels[model['group']]
    return dict(model,aux=aux)


def material_ids(model,styles,edited):
    # Restrict the body pass to triangles incident on a changed texel or UV.
    # Masking entire arms or the torso could hide unrelated regressions.
    tagged=id_mesh(model,styles)
    tags=tagged['aux'][:,2]
    tags[edited & (tags==0)]=32/255.
    return tagged


def surface_ids(stage,args):
    stage.draw(*args,clay=2)
    w,h=stage.high.size
    samples=np.frombuffer(stage.high.read(attachment=0,components=1),dtype='u1')
    samples=samples.reshape(h,w)[::-1]
    counts=np.bincount(samples.ravel(),minlength=256)
    mask=samples.reshape(stage.h,h//stage.h,stage.w,w//stage.w).max(axis=(1,3))>0
    return mask,{name:int(counts[code]) for name,code in
                 zip(('eye_R','eye_L','socket_R','socket_L','mouth','enamel'),(80,110,140,170,200,230))}


def preserve(before,raw,left,right):
    """Retain the decoded control outside both depth masks plus one outline pixel."""
    mask=binary_dilation(left|right)
    a,b=np.asarray(before),np.asarray(raw)
    if a.shape!=b.shape or np.any((a[:,:,3]!=b[:,:,3])&~mask):
        raise ValueError('Wrong camera, silhouette change outside the head or moved body')
    kept=np.count_nonzero((~mask)&np.any(a!=b,axis=2))
    result=a.copy()
    result[mask]=b[mask]
    return Image.fromarray(result),int(kept)


def profile_issues(counts,angle,minimum):
    near,far=('L','R') if angle==90 else ('R','L')
    problems=[]
    if counts['eye_'+near]<minimum or not counts['socket_'+near]:
        problems.append('hidden near eye')
    if counts['eye_'+far]:
        problems.append('visible far iris')
    if not counts['enamel'] or not counts['mouth']:
        problems.append('missing mouth or teeth')
    return problems


def focus(skin,head,center,angle,wh=384,density=4.6,elevation=5.5):
    point=skin[head,:3]@np.r_[center,1.]
    p=axes(angle,elevation)@point
    return angle,elevation,density,(wh/2-density*p[0],wh/2+density*p[1])


def materials(out):
    folder=out/'modelo'
    source=Image.open(folder/'original.png').convert('RGBA')
    name=read(folder/'perfil.json').get('candidate','v21')
    models=[read_npz(folder/(k+'.npz')) for k in ('actual',name)]
    atlases=[Image.open(folder/(k+'.png')).convert('RGB') for k in ('materiales-v2','materiales')]
    return source,models,atlases


def directional_detail(before,after,mask):
    # The local structure tensor separates long aligned marks from grain in both directions.
    from scipy import ndimage
    ys,xs=np.nonzero(mask)
    if not len(xs):
        return None
    region=np.s_[max(0,ys.min()-9):ys.max()+10,max(0,xs.min()-9):xs.max()+10]
    core=ndimage.binary_erosion(mask[region],iterations=3)
    if core.sum()<70:
        return None
    def measure(image):
        lum=np.asarray(image)[region][...,:3].astype(float)@[.2126,.7152,.0722]
        dy,dx=np.gradient(lum)
        def blur(v):
            return ndimage.gaussian_filter(v,3.)[core]
        d,e,p=blur(dx*dx-dy*dy),blur(2.*dx*dy),blur(dx*dx+dy*dy)
        return dict(alignment=float(np.mean(np.hypot(d,e)/np.maximum(p,1e-8))),
                    detail=float(np.sqrt(np.mean(p))))
    return dict(pixels=int(core.sum()),before=measure(before),after=measure(after))


def summarize_detail(rows):
    """Average the native cues separately for the oblique views on each side."""
    groups={}
    issues=[]
    for name,indices in (('left',(1,2,3)),('right',(11,12,13))):
        measures=[r['texture'] for key,r in rows.items()
                  if int(key[-2:]) in indices and r.get('texture')]
        if not measures:
            issues.append('no texture observations '+name)
            continue
        def average(tone,metric):
            return float(np.mean([row[tone][metric] for row in measures]))
        values={tone:{metric:average(tone,metric) for metric in ('alignment','detail')}
                for tone in ('before','after')}
        a,b=values['before'],values['after']
        if b['alignment']>=a['alignment']:
            issues.append('inspect elongated marks '+name)
        if not (0.<.85*a['detail']<=b['detail']<=1.18*a['detail']):
            issues.append('inspect texture contrast '+name)
        groups[name]=dict(values,samples=len(measures))
    return groups,issues


def temple_pair(stage,args,*,measure_texture=False):
    """Compare the two materials with exactly the same depth, pose and visible surfaces."""
    before,after,hits=stage.draw(*args,paired=True)
    h,w=hits.shape[:2]
    if h%stage.h or w%stage.w or hits.shape[2]!=4:
        raise ValueError('Invalid coverage buffer')
    area=hits[:,:,0].reshape(stage.h,h//stage.h,stage.w,w//stage.w).max(axis=(1,3))>0
    area&=np.asarray(before)[:,:,3]>0
    delta=check_material_frame(before,after,area)
    if measure_texture:
        delta['texture']=directional_detail(before,after,area)
    scale=255.*(h//stage.h)*(w//stage.w)
    # These are area-weighted projected contributions, not counts of defective pixels.
    a,b,blend=[float(hits[:,:,i].sum(dtype=np.int64)/scale) for i in (1,2,3)]
    if b>a+1e-6:
        raise ValueError('Projected stretch increased')
    delta.update(alpha_changed=0,source_area=a,remaining_area=b,blend_area=blend)
    return before,after,delta


def summarize_temple(rows):
    if not rows:
        raise ValueError('No temple samples')
    summary={k:sum(v[k] for v in rows.values()) for k in
             ('source_area','remaining_area','blend_area','changed','outside','alpha_changed')}
    value=summary['source_area']
    summary.update(pairs=len(rows),reduction=1.-summary['remaining_area']/value if value else None)
    return summary


def temple_flags(frames):
    issues=[]
    if frames['png']['changed']:
        issues.append('reference camera changed')
    for j in (1,2,3,11,12,13):
        row=frames[f'reposo_-{j:02d}']
        if not row['changed'] or not row['source_area'] or row['remaining_area']>.55*row['source_area']:
            issues.append(f'check temple {j*22.5:g} degrees')
    return issues


def detail_stages(out,wh,ctx=None):
    source,models,atlases=materials(out)
    baked=out/'modelo'/'albedo.png'
    pigment=Image.open(baked).convert('RGBA') if baked.is_file() else source
    control=pigment if 'temple' in models[1] else source
    first=Scene(models[0],control,wh,wh,3,atlas=atlases[0],context=ctx)
    source=pigment
    second=Scene(models[1],source,wh,wh,3,atlas=atlases[1],context=first.ctx)
    return first,second


def review(root,out):
    folder=out/'modelo'
    qa=out/'controles'
    pictures=out/'vistas'
    report=read(qa/'modelo.json')
    if report['control_sha256']!=digest(root/'SHA256.json'):
        raise ValueError('Control manifest changed')
    hashes=read(root/'SHA256.json')
    prior=read(verified(root,hashes,'controles/revision.json'))
    cfg=read(folder/'perfil.json')
    spec=read(folder/'rostro.json')
    styles=read(folder/'piezas.json')
    clips={k:read_npz(folder/(k+'.npz')) for k in cfg['samples']}
    order=next(iter(clips.values()))['order'].tolist()
    rest=np.repeat(np.eye(4)[None],len(order),axis=0)
    head=order.index(spec['bone'])
    source,models,atlases=materials(out)
    left=cfg.get('control_id','v2')
    right=cfg.get('candidate','v21')
    temple='temple' in models[1]
    if temple:
        if left!='v28' or any(not np.array_equal(models[0][k],models[1][k]) for k in models[0]):
            raise ValueError('Paired pass needs the unchanged V2.8 mesh')
        for file in ('original.png','albedo.png','materiales.png','walk.npz','punch.npz'):
            if digest(verified(root,hashes,'modelo/'+file))!=digest(folder/file):
                raise ValueError('V2.8 input mismatch')
        baked=Image.open(folder/'albedo.png').convert('RGBA')
        ids=[id_mesh(models[0],styles)]
    elif 'candidate' in cfg:
        baked=Image.open(folder/'albedo.png').convert('RGBA')
        edited=np.load(folder/'material-mask.npy',allow_pickle=False)
        ids=[material_ids(m,styles,edited) for m in models]
    else:
        baked=source
        ids=[id_mesh(m,styles) for m in models]
    cam=cfg['camera']
    report.update(flags=[],frames={},profiles={},reference={},angular={})
    flags=report['flags']
    for name,item in report['landmarks'].items():
        if not item['within']:
            flags.append('landmark '+name)
    ctx=None
    def setup(size,ss):
        nonlocal ctx
        stage=Scene(models[1],baked,*size,ss,atlas=atlases[1],context=ctx)
        ctx=stage.ctx
        return (stage,*(Scene(m,source,*size,ss,context=ctx) for m in ids))
    def check(key,args,stages):
        stage=stages[0]
        name,sep,suffix=key.partition('_')
        stem=name+'-'+left+suffix
        path=verified(root,hashes,'vistas/'+stem+'.png')
        with Image.open(path) as pic:
            before=pic.convert('RGBA')
        if temple:
            archive=before
            before,after,delta=temple_pair(stage,args)
            _,parts=surface_ids(stages[1],args)
            retained=0
            delta['archive_rgb_difference']=int(np.any(
                np.asarray(before)[:,:,:3]!=np.asarray(archive)[:,:,:3],axis=-1).sum())
        else:
            raw=stage.draw(*args)
            old,_=surface_ids(stages[1],args)
            new,parts=surface_ids(stages[2],args)
            after,retained=preserve(before,raw,old,new)
        before.save(pictures/(stem+'.png'))
        final=pictures/(name+'-'+right+suffix+'.png')
        after.save(final)
        with Image.open(final) as pic:
            if not temple:
                delta=check_geometry_frame(before,pic,old,new,outline=True)
            elif not np.array_equal(np.asarray(after),np.asarray(pic)):
                raise ValueError('Lossless temple image mismatch')
            review=inspect_frame(pic)
        report['frames'][key]=dict(**delta,restored_external_rgb=retained,parts=parts)
        if name=='png':
            for version,frame in [(left,before),(right,after)]:
                areas={**cfg['regions'],**spec['regions_px']}
                report['reference'][version]=compare_png(source,frame,dict(cfg,regions=areas))
        return dict(actual=inspect_frame(before),v2=review,angle=args[1])
    narrow=setup(cam['size'],3)
    check('png',(rest,cam['azimuth'],cam['elevation'],cam['density'],cam['pivot']),narrow)
    previous,now=report['reference'][left],report['reference'][right]
    for region in previous:
        if now[region]['color_mae']>previous[region]['color_mae']+cfg.get('color_tolerance',.25):
            flags.append('color '+region)
        if now[region]['iou']+1e-6<max(previous[region]['iou'],cfg.get('minimum_iou',{}).get(region,0)):
            flags.append('silhouette '+region)
    for collection in ('angles','game'):
        game=collection=='game'
        cfg_camera=cfg['game'] if game else cam
        size=[cfg_camera['size']]*2 if game else cfg.get('action_size',[600,464])
        wide=setup(size,4 if game else 3)
        pivot=[size[0]//2,size[1]-cam['size'][1]+cam['pivot'][1]]
        expected={'game-'+k+'-'+str(t) if game else k+'-'+str(t)
                  for k,ticks in cfg['game_samples' if game else 'samples'].items() for t in ticks}
        if not game:
            expected.add('reposo')
        series=prior.get('angular',prior.get(collection))
        series={k:v for k,v in series.items() if k.startswith('game-')==game}
        if set(series)!=expected:
            raise ValueError('Incomplete control series')
        for shot,reference in series.items():
            plain=shot.removeprefix('game-')
            idle=plain=='reposo'
            if idle:
                pose=rest
            else:
                action,tick=plain.split('-')
                pose=clips[action]['skin'][int(tick)-1]
            turn=[]
            for i,row in enumerate(reference):
                angle=row['angle']
                origin=(row.get('pivot') or prior.get('pivots',{}).get(f'{shot}_-{i:02d}') or cfg.get('pivots',{}).get(f'{shot}_-{i:02d}')) if game else cam['pivot'] if idle else pivot
                args=pose,angle,cfg_camera['elevation'],cfg_camera['density'],origin
                key=f'{shot}_-{i:02d}'
                if game:
                    report.setdefault('pivots',{})[key]=origin
                turn.append(check(key,args,narrow if idle else wide))
                if idle and angle in spec['profiles_deg']:
                    parts=report['frames'][key]['parts']
                    report['profiles'][str(int(angle))]=parts
                    flags.extend(f'{angle} {item}' for item in profile_issues(
                        parts,angle,spec['limits']['min_profile_iris_samples']))
            flags.extend(dict(shot=shot,**f) for f in angular_checks(turn))
            report['angular'][shot]=[{'angle':row['angle'],left:row['actual'],right:row['v2']} for row in turn]
            print(shot,len(turn),flush=True)
    pair=detail_stages(out,384,ctx)
    if temple:
        flags.extend(temple_flags(report['frames']))
        report['temple_summary']=summarize_temple(report['frames'])
        report['details']={}
    for shot in report['angular']:
        if shot.startswith('game-'):
            continue
        if shot=='reposo':
            pose=rest
        else:
            action,tick=shot.split('-')
            pose=clips[action]['skin'][int(tick)-1]
        for j in (range(16) if shot=='reposo' else cfg.get('detail_angles',(0,4,12))):
            args=(pose,*focus(pose,head,spec['center_cm'],j*22.5,elevation=cam['elevation']))
            if temple:
                first,second,stats=temple_pair(pair[1],args,measure_texture=True)
                report['details'][f'{shot}_-{j:02d}']=stats
                images=(first,second)
            else:
                images=(stage.draw(*args) for stage in pair)
            for version,image in zip((left,right),images):
                image.save(pictures/f'cara-{shot}-{version}-{j:02d}.png')
    if temple:
        report['texture_summary'],inspection=summarize_detail(report['details'])
        flags.extend(inspection)
    framecheck=preflight(models[1],clips,cfg)
    save_json(qa/'encuadre.json',framecheck)
    flags.extend('floor '+k for k,c in framecheck['actions'].items() if c['min_z_cm']<-.01)
    flags.extend('fit '+k for k,d in framecheck['directions'].items() if d['suggested'] is None)
    report['status']='REVIEW' if flags else 'TECHNICAL_PASS'
    save_json(qa/'revision.json',report)
    return report

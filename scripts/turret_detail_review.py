"""Optional native-scale controls for crank, overlap and empty glove. Box ends are exclusive."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image
from turret_planar import PlanarView


def check_support(contacts, pivot_before, pivot_after, offset, scale):
    if len(contacts)!=2 or not math.isfinite(scale) or scale<=0:
        raise ValueError("Declare both boots and a positive scale")
    valid=[item.get("visible_on_floor") is True or
           (item.get("behind_wall") is True and item.get("front_above_leg") is True
            and bool(str(item.get("contour","")).strip())) for item in contacts]
    drift=math.dist(np.asarray(pivot_before)+offset,pivot_after)*scale
    return dict(boots=valid,drift_px=drift,passed=all(valid) and drift<=.5)


def rigid_points(master, actor, transform, points, tolerance, visible=None):
    if (not points or not math.isfinite(tolerance) or not 0<=tolerance<=255
            or not all(map(math.isfinite,transform)) or actor.mode!='RGBA'):
        raise ValueError('Invalid rigid-point controls')
    view=PlanarView(*transform)
    if abs(view.a*view.d-view.b*view.c)<1.e-9:
        raise ValueError("Singular hub matrix")
    ref=np.asarray(view.paint(master,actor.size),dtype=np.int16)
    actual=np.asarray(actor,dtype=np.int16)
    keep=ref[:,:,3]>=128
    if visible is not None:
        if visible.size!=actor.size or visible.mode!='L' or set(np.unique(np.asarray(visible)))-{0,255}:
            raise ValueError('Expected a binary L visibility mask')
        keep&=np.asarray(visible)>0
    yy,xx=np.ogrid[:actor.height,:actor.width]
    result=[]
    for label,(cx,cy,radius) in points.items():
        if not all(map(math.isfinite,(cx,cy,radius))) or radius<=0:
            raise ValueError("Invalid anchor radius")
        u,v=view.point((cx,cy))
        area=keep&((xx+.5-u)**2+(yy+.5-v)**2<=radius**2)
        row=dict(point=label,center=[u,v],samples=int(area.sum()))
        if area.any():
            error=float(np.abs(actual[area,:3]-ref[area,:3]).mean())
            missing=int((actual[area,3]<128).sum())
            row.update(mae=error,missing=missing,status='fail' if missing or error>tolerance else 'pass')
        else:
            expected=((xx+.5-u)**2+(yy+.5-v)**2<=radius**2)&(ref[:,:,3]>=128)
            row.update(status='occluded' if expected.any() else 'invalid')
        result.append(row)
    return result


def box_area(image,box):
    x,y,r,b=box
    if not (all(type(v) is int for v in box) and 0<=x<r<=image.width and 0<=y<b<=image.height):
        raise ValueError('Expected a non-empty interior box')
    return np.asarray(image.crop(box),dtype=np.int16)


def inspect_poses(records, get_image, crops=None):
    failures,warnings,rows=[],[],[]
    first_gap=None
    if not records:
        raise ValueError('Missing pose controls')
    for i,item in enumerate(records,1):
        pose=item['pose']
        actor=get_image(item['layer'])
        if actor.mode!='RGBA':
            raise ValueError('Provide a transparent layer before background')
        row=dict(pose=pose)
        if item.get('rigid'):
            cfg=item['rigid']
            visible=get_image(cfg['visible']) if 'visible' in cfg else None
            row['rigid']=rigid_points(get_image(cfg['master']),actor,cfg['matrix'],cfg['points'],
                                      cfg['tolerance'],visible)
            for point in row['rigid']:
                if point['status'] in ('fail','invalid'):
                    failures.append(f"{pose} / {point['point']}")
        if 'overlap' in item:
            region=item['overlap']
            threshold=region['min_alpha']
            if type(threshold) is not int or not 1<=threshold<=255:
                raise ValueError('Invalid minimum opacity')
            union=actor.copy()
            for other in region.get('layers',[]):
                part=get_image(other)
                if part.mode!='RGBA' or part.size!=actor.size:
                    raise ValueError('Incompatible union layer')
                union=Image.alpha_composite(union,part)
            alpha=box_area(union,region['box'])[:,:,3]
            row['gap_pixels']=int((alpha<threshold).sum())
            row['min_alpha']=int(alpha.min())
            if row['gap_pixels']:
                if first_gap is None:
                    first_gap=pose
                failures.append(f'{pose} / overlap')
        if 'glove' in item and item['loaded'] is False:
            glove=item['glove']
            block=box_area(actor,glove['box'])
            red,_,blue,alpha=np.moveaxis(block,-1,0)
            candidates=(red>glove['r_gt'])&(red-blue>glove['r_minus_b_gt'])&(alpha>glove['a_gt'])
            row['fiber_samples']=int(candidates.sum())
            if candidates.any():
                warnings.append(f'{pose} / glove')
            if crops:
                path=Path(crops)/f'glove-{i:03d}.png'
                crop=actor.crop(glove['box'])
                with path.open('xb') as stream:
                    crop.resize((crop.width*6,crop.height*6),Image.Resampling.NEAREST).save(stream,format='PNG')
                row['crop']=str(path)
        rows.append(row)
    return dict(passed=not failures,failures=failures,warnings=warnings,first_gap=first_gap,observations=rows)


def review_details(recipe, crops=None, package=None):
    path=Path(recipe).resolve()
    spec=json.loads(path.read_text(encoding='utf-8-sig'))
    if crops:
        Path(crops).mkdir(parents=True,exist_ok=False)
    def load(name):
        origin=(path.parent/name).resolve()
        if not origin.is_relative_to(path.parent):
            raise ValueError('Keep controls in the study folder')
        with Image.open(origin) as image:
            if image.format!='PNG' or image.n_frames!=1:
                raise ValueError('Expected one PNG')
            return image.copy()
    if package is not None:
        for item in spec['poses']:
            src=item['binding']
            index=src['index']
            if type(index) is not int or index<0:
                raise ValueError('Zero-based pose index required')
            row=package.spec['views'][src['view']][src['phase']][index]
            baked=package.images[row['file']]
            sample=load(item['layer'])
            if (sample.size!=baked.size or sample.tobytes()!=baked.tobytes()
                    or ('glove' in item and row['loaded']!=item['loaded'])):
                raise ValueError('Control differs from published pose')
    return inspect_poses(spec['poses'],load,crops)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('recipe')
    parser.add_argument('--crops')
    data=review_details(**vars(parser.parse_args()))
    print(json.dumps(data,indent=2))
    raise SystemExit(0 if data['passed'] else 1)

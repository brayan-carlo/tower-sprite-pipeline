"""Independent, unapproved local review exports. Never touches task history."""
import argparse
import io
import json
import struct
import zlib
from pathlib import Path
from hashlib import sha256

import numpy as np
from PIL import Image, ImageDraw
from sheet_images import _gif_bytes


def gif_delays(frame_ms,count):
    """Round accumulated times to 10 ms, with exact ties rounded down."""
    if type(frame_ms) is not int or not 10<=frame_ms<=655350 or type(count) is not int or count<1:
        raise ValueError('Invalid timing')
    bounds=[10*((i*frame_ms+4)//10) for i in range(count+1)]
    return [y-x for x,y in zip(bounds,bounds[1:])]


def validate_frames(frames):
    if not frames or any(im.mode!='RGBA' or im.size!=frames[0].size for im in frames):
        raise ValueError('Equal RGBA frames required')
    if len(frames)*frames[0].width*frames[0].height>64_000_000:
        raise ValueError('Preview too large')


def transparent_gif(frames,frame_ms,loop,*,alpha_threshold=128,palette='median_cut'):
    validate_frames(frames)
    delays=gif_delays(frame_ms,len(frames))
    data=_gif_bytes(frames,frame_ms,loop,binary_alpha=True,alpha_threshold=alpha_threshold,
                    palette_strategy=palette,delays_ms=delays)
    decoded=[]
    with Image.open(io.BytesIO(data)) as image:
        if image.n_frames!=len(frames) or image.info.get('loop')!=(0 if loop else None):
            raise ValueError('Unexpected GIF timeline')
        for index,expected in enumerate(frames):
            image.seek(index)
            pose=image.convert('RGBA')
            if image.info['duration']!=delays[index] or not np.array_equal(
                    np.asarray(expected)[:,:,3]>=alpha_threshold,np.asarray(pose)[:,:,3]>0):
                raise ValueError(f'Unexpected alpha or duration at frame {index+1}')
            decoded.append(pose)
        image.seek(0)
        if image.convert('RGBA').tobytes()!=decoded[0].tobytes():
            raise ValueError('Residual pixels across GIF boundary')
    return data,decoded


def compare_palettes(frames,frame_ms,loop,region,alpha_threshold=128):
    """Per-channel absolute RGB error in visible pixels, locally and overall."""
    x,y,r,b=region
    validate_frames(frames)
    if not 0<=x<r<=frames[0].width or not 0<=y<b<=frames[0].height:
        raise ValueError('Invalid color region')
    scores={}
    for strategy in ('median_cut','max_coverage'):
        data,poses=transparent_gif(frames,frame_ms,loop,palette=strategy,alpha_threshold=alpha_threshold)
        sums=[0,0]
        counts=[0,0]
        for before,after in zip(frames,poses):
            a=np.asarray(before,dtype=np.int16)
            error=np.abs(a[:,:,:3]-np.asarray(after,dtype=np.int16)[:,:,:3])
            for j,sl in enumerate([np.s_[:,:],np.s_[y:b,x:r]]):
                values=error[sl][a[sl][:,:,3]>=alpha_threshold]
                sums[j]+=int(values.sum())
                counts[j]+=values.size
        row={'sha256':sha256(data).hexdigest()}
        for i,name in enumerate(('global','region')):
            if counts[i]:
                row[name]={'pixels':counts[i]//3,'mae':sums[i]/counts[i]}
        scores[strategy]=row
    return scores


def small_apng(frames,size,frame_ms,loop,method='area'):
    """Full-canvas frames with source blending retain even identical poses."""
    validate_frames(frames)
    width,height=size
    if (method not in ('area','nearest') or type(frame_ms) is not int or not 1<=frame_ms<=65535
            or not 0<width<=frames[0].width or not 0<height<=frames[0].height):
        raise ValueError('Invalid reduction or delay')
    def chunk(kind,content):
        return struct.pack('>I',len(content))+kind+content+struct.pack('>I',zlib.crc32(kind+content))
    payload=[b'\x89PNG\r\n\x1a\n',chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,6,0,0,0)),
             chunk(b'acTL',struct.pack('>II',len(frames),0 if loop else 1))]
    seq=0
    for i,im in enumerate(frames):
        if method=='area':
            im=im.convert('RGBa').resize(size,Image.Resampling.BOX).convert('RGBA')
        else:
            im=im.resize(size,Image.Resampling.NEAREST)
        payload.append(chunk(b'fcTL',struct.pack('>IIIIIHHBB',seq,width,height,0,0,frame_ms,1000,0,0)))
        seq+=1
        raw=im.tobytes()
        stride=width*4
        data=zlib.compress(b''.join(b'\0'+raw[y:y+stride] for y in range(0,len(raw),stride)))
        if i==0:
            payload.append(chunk(b'IDAT',data))
        else:
            payload.append(chunk(b'fdAT',struct.pack('>I',seq)+data))
            seq+=1
    return b''.join(payload)+chunk(b'IEND',b'')


def study_recipe(recipe,destination,event_frame=None):
    from native_articulation import render_recipe
    from native_articulated_workflow import _outside_skill
    frames,report=render_recipe(recipe,preview_only=True)
    if event_frame is not None and not 1<=event_frame<=len(frames):
        raise ValueError('Invalid event frame')
    ms=report['frame_ms']
    loop=report['declared_action']=='walk'
    data,_=transparent_gif(frames,ms,loop)
    delays=gif_delays(ms,len(frames))
    dst=_outside_skill(destination)
    dst.mkdir(parents=True,exist_ok=False)
    w,h=frames[0].size
    sheet=Image.new('RGB',(4*w,2*(h+24)),(106,110,114))
    draw=ImageDraw.Draw(sheet)
    for i,frame in enumerate(frames):
        frame.save(dst/f'pose-{i+1:02d}.png')
        x,y=(i%4)*w,(i//4)*(h+24)
        sheet.paste(frame,(x,y),frame.getchannel('A'))
        draw.text((x+2,y+h+3),f'{i+1} / {i*ms} ms',fill='white')
    sheet.save(dst/'contactos.png')
    (dst/'preview.gif').write_bytes(data)
    report.update(gif_delays_ms=delays,loop=loop,diagnostic_only=True)
    if event_frame is not None:
        report['event']={'frame':event_frame,'game_ms':(event_frame-1)*ms,'gif_ms':sum(delays[:event_frame-1])}
    (dst/'observaciones.json').write_text(json.dumps({'recipe_sha256':report['recipe_sha256'],
        'observations':[{'frame':i+1,'support':'','crossing':'','equipment':'','defect':''}
                        for i in range(len(frames))]},indent=2),encoding='utf8')
    (dst/'estudio.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('frames',nargs='+',type=Path)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--frame-ms',type=int,required=True)
    p.add_argument('--loop',action='store_true')
    p.add_argument('--size',nargs=2,type=int)
    p.add_argument('--color-region',nargs=4,type=int)
    p.add_argument('--actor',action='store_true')
    args=p.parse_args()
    images=[]
    for path in args.frames:
        with Image.open(path) as im:
            images.append(im.convert('RGBA'))
    validate_frames(images)
    products={}
    meta=dict(source_sha256=[sha256(path.read_bytes()).hexdigest() for path in args.frames],
              frame_ms=args.frame_ms,loop=args.loop,delivery_allowed=False)
    if args.size:
        meta.update(size=args.size,filters=['nearest','area'])
        for method in meta['filters']:
            products[method+'.apng']=small_apng(images,tuple(args.size),args.frame_ms,args.loop,method)
    if args.actor:
        from background_export import isolated_actor_gif
        products['actor.gif']=isolated_actor_gif(images,args.frame_ms)
        meta.update(actor_loop=True,actor_alpha_threshold=128)
    if args.color_region:
        meta['region']=args.color_region
        meta['palette_errors']=compare_palettes(images,args.frame_ms,args.loop,args.color_region)
        for key in meta['palette_errors']:
            products[key+'.gif']=transparent_gif(images,args.frame_ms,args.loop,palette=key)[0]
    if not products:
        p.error('Select --size, --actor or --color-region')
    args.out.mkdir(parents=True,exist_ok=False)
    for name,data in products.items():
        (args.out/name).write_bytes(data)
    (args.out/'preview.json').write_text(json.dumps(meta,indent=2),encoding='utf8')


if __name__=='__main__':
    main()

"""Offline turntable and proof sheet from real meshes, one camera and fixed drawing."""
import os
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import numpy as np
from humanoid_model import project, read_npz, save_json
from humanoid_face_review import detail_stages, focus, temple_pair, summarize_temple
from humanoid_face_v21 import read

PAPER='#0F171A'
PANEL='#303C40'
TEXT='#F2EFE6'
MUTED='#B4C4C6'
GOLD='#F3BE72'
MINT='#8DE3CB'


def font(size,bold=False):
    family='segoeuib.ttf' if bold else 'segoeui.ttf'
    options=[Path(os.getenv('WINDIR','C:/Windows'))/'Fonts'/family,
             'DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf']
    for name in options:
        try:
            return ImageFont.truetype(str(name),size)
        except OSError:
            pass
    return ImageFont.load_default()


def square(camera, spec, rendered=False):
    center=project(np.array(spec['center_cm']),camera)
    if rendered:
        center=center-camera['origin']+camera['pivot']
    x,y=np.rint(center).astype(int)-64
    return x,y,x+128,y+128


def plate(image,box=None):
    # The crop is a viewport at native pixel scale. Never use it for a texture.
    if box:
        image=image.crop(box).resize((384,384),Image.Resampling.NEAREST)
    frame=Image.new('RGB',(384,384),PANEL)
    frame.paste(image,(0,0),image.getchannel('A'))
    return frame


def page(width,height,title,subtitle):
    page=Image.new('RGB',(width,height),PAPER)
    draw=ImageDraw.Draw(page)
    draw.text((32,15),title,font=font(30,True),fill=TEXT)
    draw.text((width-32,24),subtitle,font=font(18),fill=MUTED,anchor='ra')
    return page


def poster(out,camera,spec,original):
    cfg=read(out/'modelo'/'perfil.json')
    a,b=cfg.get('compare_names',['V2','V2.1'])
    left,right=cfg.get('control_id','v2'),cfg.get('candidate','v21')
    name=read(out/'modelo'/'perfil.json')['name']
    film=page(1248,974,name+'   /   Estudio facial','Misma pose y escala en las dos versiones')
    draw=ImageDraw.Draw(film)
    small=font(19,True)
    label=font(17)
    for i,(angle,caption) in enumerate([(4,'Mira a izquierda'),(12,'Mira a derecha')]):
        y=72+443*i
        for j,(version,txt,tone) in enumerate([('original','PNG original',GOLD),(left,a,TEXT),(right,b,MINT)]):
            x=32+400*j
            more='Vista de origen' if j==0 else caption
            if not j and i:
                txt,tone,more=b,MINT,'Cámara del PNG'
            draw.text((x,y),txt,font=small,fill=tone)
            draw.text((x+382,y+3),more,font=label,fill=MUTED,anchor='ra')
            if not j:
                tile=original if i==0 else plate(Image.open(out/f'vistas/png-{right}.png'),square(camera,spec,True))
            else:
                tile=plate(Image.open(out/'vistas'/f'cara-reposo-{version}-{angle:02d}.png'))
            film.paste(tile,(x,y+35))
    film.save(out/'Perfiles.png')


def temple_sequence(rest,clips,initial):
    """Both sides use the entire native tracks. Only the review camera orbits."""
    rates={float(clip['fps']) for clip in clips.values()}
    if len(rates)!=1 or not (0<next(iter(rates))<=120):
        raise ValueError('One shared native animation clock required')
    fps=next(iter(rates))
    result=[]
    def move(a,b,seconds,hold=.3):
        count=max(1,round(seconds*fps))
        for f in range(count):
            t=f/count
            result.append((rest,a+(b-a)*(.5-.5*np.cos(np.pi*t)),'Giro'))
        result.extend([(rest,b,'Giro')]*round(hold*fps))
    def action(key,angle,label):
        for j,pose in enumerate(clips[key]['skin'],1):
            result.append((pose,angle,f'{label}   /   Cuadro {j}'))
    move(initial,initial,.5,0)
    move(initial,45,1.65,.65)
    action('walk',45,'Marcha')
    move(45,67.5,.65)
    action('punch',67.5,'Puñetazo')
    move(67.5,247.5,3.1,.65)
    action('walk',247.5,'Marcha')
    move(247.5,292.5,1.2,.52)
    action('punch',292.5,'Puñetazo')
    move(292.5,360+initial,.86,.2)
    return fps,result


def temple_poster(out,original,left,right,a,b):
    board=page(1248,1110,'Ogro   /   Textura de las sienes','Cámaras sincronizadas     ·     Misma escala')
    ink=ImageDraw.Draw(board)
    label=font(20,True)
    for j,(name,tone) in enumerate([('PNG original',GOLD),(a,TEXT),(b,MINT)]):
        x=32+j*400
        ink.text((x,70),name,font=label,fill=tone)
        if not j:
            board.paste(original,(x,108))
        else:
            file=out/'vistas'/f'cara-reposo-{(left,right)[j-1]}-02.png'
            with Image.open(file) as pic:
                board.paste(plate(pic),(x,108))
    ink.text((32,503),'El dibujo permanece fijo. Ambos modelos miran a 45°.',font=font(17),fill=MUTED)
    for i,(angle,pose,title,tag,x0,y0) in enumerate([
            (2,'walk-16','Marcha','45°    /    Cuadro 16',72,36),
            (11,'punch-44','Puñetazo','247,5°    /    Cuadro 44',60,43)]):
        y=550+276*i
        ink.line((32,y,1216,y),fill='#374447')
        ink.text((32,y+57),title,font=font(26,True),fill=TEXT)
        ink.text((32,y+103),tag,font=font(18),fill=MUTED)
        ink.text((32,y+141),'Detalle ampliado 2×',font=font(17),fill=MUTED)
        for j,(key,name,tone) in enumerate(((left,a,TEXT),(right,b,MINT))):
            x=288+474*j
            ink.text((x,y+13),name,font=label,fill=tone)
            with Image.open(out/'vistas'/f'cara-{pose}-{key}-{angle:02d}.png') as pic:
                tile=plate(pic).crop((x0,y0,x0+227,y0+105)).resize((454,210),Image.Resampling.NEAREST)
                board.paste(tile,(x,y+47))
    board.save(out/'Sienes.png')


def film(out,ffmpeg=None,*,reference=None,output=None):
    folder=out/'modelo'
    cfg=read(folder/'perfil.json')
    camera=cfg['camera']
    spec=read(folder/'rostro.json')
    original=plate(Image.open(folder/'original.png').convert('RGBA'),square(camera,spec))
    local=cfg.get('candidate')=='v29' and reference is None
    if reference is None:
        poster(out,camera,spec,original)
        if local:
            temple_poster(out,original,cfg['control_id'],cfg['candidate'],*cfg['compare_names'])
    if not ffmpeg:
        return
    clips={k:read_npz(folder/(k+'.npz')) for k in cfg['samples']}
    order=next(iter(clips.values()))['order'].tolist()
    head=order.index(spec['bone'])
    rest=np.repeat(np.eye(4)[None],len(order),axis=0)
    if reference:
        from humanoid_model_render import Scene
        from humanoid_face_v21 import verified
        from humanoid_model import digest
        hashes=read(reference/'SHA256.json')
        current=read(out/'SHA256.json')
        def checked(root,table,name):
            return verified(root,table,'modelo/'+name)
        for name in ('original.png','walk.npz','punch.npz','rostro.json'):
            if digest(checked(reference,hashes,name))!=digest(checked(out,current,name)):
                raise ValueError('Film comparison requires matching inputs')
        older=read_npz(checked(reference,hashes,'actual.npz'))
        newer=read_npz(checked(out,current,cfg['candidate']+'.npz'))
        base=Image.open(checked(reference,hashes,'original.png')).convert('RGBA')
        previous_atlas=Image.open(checked(reference,hashes,'materiales-v2.png')).convert('RGB')
        first=Scene(older,base,384,384,3,atlas=previous_atlas)
        final_atlas=Image.open(checked(out,current,'materiales.png')).convert('RGB')
        pigment=Image.open(checked(out,current,'albedo.png')).convert('RGBA')
        stages=first,Scene(newer,pigment,384,384,3,atlas=final_atlas,context=first.ctx)
    else:
        stages=detail_stages(out,384)
    title='Textura de las sienes' if local else 'Estudio facial'
    layout=page(1248,554,cfg['name']+'   /   '+title,'Vista de origen fija     ·     Dos modelos en 3D')
    ink=ImageDraw.Draw(layout)
    a,b=cfg.get('compare_names',['V2','V2.1'])
    if reference:
        a='V2'
    for i,(name,tone) in enumerate([('PNG original',GOLD),(a,TEXT),(b,MINT)]):
        ink.text((32+400*i,72),name,font=font(21,True),fill=tone)
    layout.paste(original,(32,110))
    label=font(18)
    if local:
        fps,sequence=temple_sequence(rest,clips,camera['azimuth'])
        frames={}
    else:
        fps=25
        sequence=[]
        def turn(start,end,frames,hold):
            for t in np.linspace(0.,1.,frames,endpoint=False):
                angle=start+(end-start)*(.5-.5*np.cos(t*np.pi))
                sequence.append((rest,angle,'Giro en reposo'))
            sequence.extend([(rest,end,'Giro en reposo')]*hold)
        initial=camera['azimuth']
        turn(initial,0,16,12)
        turn(0,90,40,20)
        turn(90,270,64,20)
        turn(270,360+initial,32,14)
        for key,angle,desc in [('walk',90,'Marcha'),('punch',270,'Puñetazo')]:
            if key not in clips:
                continue
            clip=clips[key]
            step=float(clip['fps'])/fps
            sequence.extend((clip['skin'][int(index)],angle,desc+'   /   Cuadro '+str(int(index)+1))
                            for index in np.arange(0,len(clip['skin']),step))
    command=[str(ffmpeg),'-v','error','-nostdin','-n','-f','rawvideo','-pix_fmt','rgb24',
             '-s','1248x554','-r',str(fps),'-i','-','-an','-c:v','libx264','-crf','14',
             '-pix_fmt','yuv420p','-movflags','+faststart',str(output or out/'Comparacion.mp4')]
    with subprocess.Popen(command,stdin=subprocess.PIPE) as encoder:
        previous=None
        for i,(pose,angle,desc) in enumerate(sequence):
            page_image=layout.copy()
            if previous is None or previous!=(id(pose),angle):
                args=pose,*focus(pose,head,spec['center_cm'],angle,elevation=camera['elevation'])
                if local:
                    old,new,metrics=temple_pair(stages[1],args)
                    tiles=[plate(old),plate(new)]
                else:
                    tiles=[plate(stage.draw(*args)) for stage in stages]
                previous=(id(pose),angle)
            if local:
                frames[str(i+1)]=dict(metrics,angle=float(angle%360),shot=desc)
            for j,tile in enumerate(tiles):
                page_image.paste(tile,(432+400*j,110))
            draw=ImageDraw.Draw(page_image)
            draw.text((32,510),desc,font=label,fill=TEXT)
            draw.text((1216,510),f'{angle%360:.1f}°'.replace('.',','),font=label,fill=MINT,anchor='ra')
            draw.line([(0,552),(1248*(i+1)/len(sequence),552)],fill=MINT,width=3)
            encoder.stdin.write(page_image.tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError('Video encoding failed')
    if local:
        save_json(out/'controles/movimiento.json',
                  dict(fps=fps,summary=summarize_temple(frames),frames=frames))

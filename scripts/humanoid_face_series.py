"""Local, offline comparison of successive releases using their verified renders."""
import argparse
from html import escape
import json
from pathlib import Path
from shutil import copyfile

from PIL import Image,ImageDraw
from humanoid_face_viewer import CSS, radio, number
from humanoid_face_film import square, plate, font, page, GOLD, MINT, TEXT, MUTED
from humanoid_face_v21 import read, verified, manifest


def collect(packages, output, ffmpeg=None):
    if len(packages)<2 or output.exists():
        raise ValueError('Supply the initial package and at least one revision, with a new output')
    rows=[]
    baseline=None
    cfg=spec=None
    for i,folder in enumerate(packages):
        hashes=read(folder/'SHA256.json')
        def get(path):
            return verified(folder,hashes,path)
        profile=read(get('modelo/perfil.json'))
        features=read(get('modelo/rostro.json'))
        report=read(get('controles/revision.json'))
        shared=('original.png','walk.npz','punch.npz')
        fingerprints=[hashes['modelo/'+name] for name in shared]
        for name in shared:
            get('modelo/'+name)
        if i==0:
            baseline=fingerprints
            cfg,spec=profile,features
            output.mkdir(parents=True)
            copyfile(get('modelo/original.png'),output/'original.png')
        if (cfg['camera']!=profile['camera'] or spec!=features or baseline!=fingerprints
                or cfg['regions']!=profile['regions'] or profile['samples']!=cfg['samples']):
            raise ValueError('Incompatible comparison')
        current=profile.get('candidate','v21')
        for version in (('v2',current) if i==0 else (current,)):
            title='V2' if version=='v2' else profile['edition']
            if any(row['title']==title for row in rows):
                raise ValueError('Repeated release')
            row=dict(title=title,measurements=report['reference'][version],
                     flags=report['flags'] if version==current else None)
            tag='r'+str(len(rows))
            with Image.open(get('vistas/png-'+version+'.png')) as image:
                plate(image,square(cfg['camera'],spec,True)).save(output/f'{tag}-ref.png')
            for j in range(16):
                copyfile(get(f'vistas/cara-reposo-{version}-{j:02d}.png'),output/f'{tag}-{j}.png')
            for name,ticks in cfg['samples'].items():
                for tick in ticks:
                    for angle in (0,4,12):
                        copyfile(get(f'vistas/cara-{name}-{tick}-{version}-{angle:02d}.png'),
                                 output/f'{tag}-{name}-{tick}-{angle}.png')
            rows.append(row)
    source=plate(Image.open(output/'original.png').convert('RGBA'),square(cfg['camera'],spec))
    source.save(output/'referencia.png')
    data=dict(inputs=dict(zip(shared,baseline)),rows=rows,art_approved=False)
    (output/'mediciones.json').write_text(json.dumps(data,indent=2),encoding='utf8')
    poster(output,rows,cfg['name'])
    if ffmpeg:
        from humanoid_face_film import film
        film(packages[-1],ffmpeg,reference=packages[0],output=output/'Giro.mp4')
    (output/'Evolucion.html').write_text(viewer(rows,cfg,video=bool(ffmpeg)),encoding='utf8')
    manifest(output)


def poster(output,rows,name):
    last=len(rows)-1
    board=page(1248,1390,name+'   /   Del dibujo al modelo','Mismo encuadre y escala dentro de cada fila')
    draw=ImageDraw.Draw(board)
    for i,view in enumerate(('ref',4,12)):
        y=70+i*438
        for j,index in enumerate(((-1,0,last) if i==0 else (0,1,last))):
            x=32+400*j
            title=rows[index]['title'] if index!=-1 else 'PNG original'
            draw.text((x,y),title,font=font(19,True),fill=MINT if index==last else GOLD if index==-1 else TEXT)
            draw.text((x+384,y+1),('Vista original','Mira a izquierda','Mira a derecha')[i],
                      anchor='ra',font=font(17),fill=MUTED)
            tile=Image.open(output/('referencia.png' if index==-1 else f'r{index}-{view}.png'))
            board.paste(tile if view=='ref' else plate(tile),(x,y+32))
            tile.close()
    board.save(output/'Evolucion.png')


def viewer(rows,cfg,video=False):
    last=len(rows)-1
    css=CSS+"""
    .version,.still,.action,.line{display:none}
    .meta{margin:14px 0 20px;display:flex;gap:12px;flex-wrap:wrap;align-items:center}
    .meta .pick{margin:0}table{max-width:none}.scroll{overflow:auto}tr:last-child{color:#97edd4}
    .row>div{min-width:0}.row .frame{border:1px solid #3c4f54}
    @media(max-width:620px){.row{grid-template-columns:repeat(2,minmax(0,1fr))}
    .row>div:first-child{grid-column:1/3;display:flex;gap:14px;align-items:center}
    .row>div:first-child .frame{width:31%;order:-1}.row>div:first-child h3{max-width:55%}}
    """
    titles=[r['title'] for r in rows]
    def pick(group,items,cls):
        nonlocal css
        css+=''.join(f'main:has(#{group}{i}:checked) .{cls}{i}{{display:block}}'
                     for i in range(len(items)))
        return '<div class="pick">'+radio(group,items)+'</div>'
    def frame(src,alt):
        return f'<a class="frame" href="{src}"><img loading="lazy" alt="{escape(alt)}" src="{src}"></a>'
    def panes(render):
        orig='<div><h3>PNG original</h3>'+frame('referencia.png','Dibujo de referencia')+'</div>'
        controls=''.join(f'<div class="version version{i}"><h3>{escape(titles[i])}</h3>{render(i)}</div>'
                         for i in range(last))
        return f'<div class="row">{orig}<div>{controls}</div><div><h3>{escape(titles[-1])}</h3>{render(last)}</div></div>'
    def stills(index):
        return ''.join(f'<div class="still still{i}">'+frame(f'r{index}-{key}.png',titles[index]+' · '+label)+'</div>'
                       for i,(key,label) in enumerate(angles))
    def actions(index):
        return ''.join(f'<div class="action action{i}">'+''.join(
            f'<div class="line line{j}">'+frame(f'r{index}-{name}-{tick}-{angle}.png',label)+'</div>'
            for j,angle in enumerate([0,4,12]))+'</div>' for i,(name,tick,label) in enumerate(poses))
    angles=[('ref','Cámara del PNG')]+[(i,{0:'Frente',4:'Izquierda',8:'Nuca',12:'Derecha'}.get(
        i,f'{i*22.5:g}°'.replace('.',','))) for i in range(16)]
    poses=[(name,tick,('Marcha ' if name=='walk' else 'Puñetazo ')+str(tick))
           for name,ticks in cfg['samples'].items() for tick in ticks]
    versions=pick('base',titles[:-1],'version')
    tabs=radio('tab',['Giro','Marcha y golpe','Mediciones']+(['Video'] if video else []))
    film_section=('<section id="page3"><video controls loop playsinline preload="metadata" src="Giro.mp4"></video>'
                  '<p>Giro y acciones en 3D. <a href="Giro.mp4">Abrir el video</a></p></section>') if video else ''
    css+='main:has(#tab3:checked) .meta{display:none}'
    css+=''.join(f'main:has(#tab{i}:checked) #page{i}{{display:block}}' for i in range(4))
    css+='main:has(#tab2:checked) .meta{display:none}'
    spin=pick('angle',[label for _,label in angles],'still')+panes(stills)
    motion=pick('pose',[label for _,_,label in poses],'action')+pick('cam',['Frente','Izquierda','Derecha'],'line')+panes(actions)
    keys=('cara','ojos','mandibula','boca','encuentro_hombro')
    table='<div class="scroll"><table><tr>'+''.join('<th>'+x+'</th>' for x in
           ('Versión','Cara','Ojos','Mandíbula','Boca','Unión con hombro','Silueta facial'))+'</tr>'
    for item in rows:
        stats=item['measurements']
        table+='<tr><td>'+escape(item['title'])+'</td>'+''.join(
            '<td>'+number(stats[k]['color_mae'])+'</td>' for k in keys)+f'<td>{stats["cara"]["different"]} px</td></tr>'
    table+='</table></div>'
    return f"""<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Ogro · Evolución facial</title><style>{css}</style><main><header><div><small>ESTUDIO DE PERSONAJE &nbsp; / &nbsp; {escape(titles[-1])}</small>
    <h1>{escape(cfg['name'])} · Evolución facial</h1></div><div class="links"><a href="original.png">PNG original</a>
    <a href="Evolucion.png">Lámina</a><a href="mediciones.json">Datos</a></div></header>
    <nav class="tabs">{tabs}</nav><div class="meta"><strong>Comparar con</strong>{versions}</div>
    <section id="page0">{spin}<p>El dibujo queda fijo. Seleccioná una versión y un ángulo para comparar los dos modelos. Los perfiles se reconstruyeron a partir de una sola vista.</p></section>
    <section id="page1">{motion}<p>Los modelos comparten los mismos cuadros y la misma cámara. El PNG muestra la pose de origen.</p></section>
    <section id="page2"><h2>Diferencias con el dibujo</h2>{table}<p>En la cámara original, un valor menor indica mayor coincidencia. Las primeras cinco columnas numéricas muestran el error absoluto medio por canal RGB sobre 255, solo en píxeles visibles en ambas imágenes. La última cuenta las diferencias de silueta de la cara con alfa desde 128.</p></section>
    {film_section}<footer><span>16 ángulos y cámara de origen</span><span>Aprobación artística pendiente</span></footer></main></html>"""


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packages',nargs='+',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--ffmpeg',type=Path)
    collect(**vars(parser.parse_args()))

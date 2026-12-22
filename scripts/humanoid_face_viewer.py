"""Self-contained offline comparison. No network, JavaScript or build server."""
from html import escape
from humanoid_face_v21 import read
from humanoid_face_film import film,square
from PIL import Image

CSS="""
*{box-sizing:border-box}body{background:#0e1619;color:#f6f0e6;margin:0;font:16px/1.45 'Segoe UI',sans-serif}
main{max-width:1260px;margin:auto;padding:22px 30px 42px}
header,footer,.tabs,.pick,.links{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
header,footer{justify-content:space-between}footer{border-top:1px solid #344348;padding-top:15px}
h1{font-size:clamp(24px,3.4vw,36px);line-height:1.1;letter-spacing:-1px;margin:8px 0 14px}
h2{font-size:21px;margin:12px 0}h3{font-size:17px;margin:0;padding:0 0 9px}
small,.sub,p,footer{color:#b6c5c7}small{letter-spacing:2px;font-size:11px;font-weight:bold}
label,.links a{padding:8px 14px;background:#1d2a2e;cursor:pointer;border:1px solid #354549;border-radius:6px;font-weight:600;font-size:14px}
label:hover,.links a:hover{background:#36494d}a{color:#9ce6d4;text-decoration:none}
input{position:absolute;width:1px;height:1px;clip-path:inset(50%)}input:checked+label{background:#92e6ce;color:#142d2b;border-color:#92e6ce}
input:focus-visible+label,a:focus-visible{outline:2px solid #ffbf67;outline-offset:3px}
.tabs{margin-top:9px;border-bottom:1px solid #314043;gap:17px}
.tabs label,.tabs input:checked+label{padding:8px 0 11px;border:0;background:transparent;color:#adbdc0;border-bottom:3px solid transparent;border-radius:0}
.tabs input:checked+label,.tabs label:hover{color:#94e7d1;border-bottom-color:#94e7d1}
section{display:none;padding-top:12px;margin-bottom:24px}
.pick{margin:4px 0 15px;gap:5px}.pick label{font-size:13px;font-variant-numeric:tabular-nums;padding:7px 11px}
.row{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin:15px 0}
.duo{grid-template-columns:repeat(2,minmax(0,1fr))}.row>:first-child h3,.amber{color:#f3bd70}.row>:last-child h3{color:#94e7d1}
.frame{background:#303c40;overflow:hidden;display:block;border-radius:6px;position:relative;aspect-ratio:1}
.frame img{width:100%;height:auto;image-rendering:pixelated;display:block}
.frame.game,.frame.full{aspect-ratio:auto;min-height:205px;align-content:center}
.frame.game img{width:min(100%,384px);margin:auto}
.view,.pose{display:none}.crop img{max-width:none;position:absolute}
.sub{font-size:14px}.links{gap:10px}.links a{font-size:13px;padding:7px 10px}
video{width:100%;background:#101719;display:block}
table{border-collapse:collapse;text-align:right;width:100%;max-width:800px;font-variant-numeric:tabular-nums}
th,td{padding:7px 11px;border-bottom:1px solid #344348}td:first-child,th:first-child{text-align:left}
@media(max-width:700px){main{padding:16px 12px}.tabs{gap:10px}.tabs label{font-size:13px}
.row{gap:6px}.row h3{font-size:14px}.sub{font-size:13px}.pick label{padding:7px 9px}th,td{padding:6px 4px;font-size:12px}
.frame.game,.frame.full{min-height:0}p{font-size:14px}}
"""


def radio(name, options, default=0):
    return ''.join(f'<input type="radio" id="{name}{i}" name="{name}"'+
                   (' checked' if i==default else '')+f'><label for="{name}{i}">{escape(label)}</label>'
                   for i,label in enumerate(options))


def number(d):
    return f'{d:.2f}'.replace('.',',')


def page(out):
    folder=out/'modelo'
    cfg=read(folder/'perfil.json')
    spec=read(folder/'rostro.json')
    data=read(out/'controles/revision.json')
    name=escape(cfg['name'])
    left,right=cfg.get('control_id','v2'),cfg.get('candidate','v21')
    older,newer=map(escape,cfg.get('compare_names',['V2','V2.1']))
    temple='temple_summary' in data
    panels=['Perfiles y giro','Cámara del PNG','En movimiento','Escala de juego','Controles']
    if temple:
        panels[2]='Poses'
    video=(out/'Comparacion.mp4').is_file()
    if video:
        panels.append('Video')
    css=CSS+''.join('main:has(#tab%d:checked) #page%d{display:block}'%(i,i) for i in range(len(panels)))
    def crop(version='original'):
        orig=version=='original'
        url='modelo/original.png' if orig else 'vistas/png-'+version+'.png'
        x,y,r,b=square(cfg['camera'],spec,not orig)
        with Image.open(out/url) as image:
            width=image.width*100./(r-x)
        style=f'width:{width}%;left:{-x*100/(r-x)}%;top:{-y*100/(b-y)}%'
        return f'<a class="frame crop" href="{url}"><img alt="{version}" src="{url}" style="{style}"></a>'
    def group(content,third=True):
        labels=['PNG original',older,newer] if third else [older,newer]
        cards=''.join(f'<div><h3>{k}</h3>{v}</div>' for k,v in zip(labels,content))
        return ('<div class="row">' if third else '<div class="row duo">')+cards+'</div>'
    def panel(i,content):
        return f'<section id="page{i}">{content}</section>'
    def controls(key,labels,default=0):
        nonlocal css
        css+=''.join('main:has(#%s%d:checked) .%s%d{display:block}'%(key,i,key,i)
                     for i in range(len(labels)))
        return '<div class="pick">'+radio(key,labels,default)+'</div>'
    def view(url,token,shape=''):
        return (f'<a href="vistas/{url}.png" class="view frame {token} {shape}">'
                f'<img alt="{url}" src="vistas/{url}.png"></a>')
    def angles(shot,version,key,prefix='',shape=''):
        return ''.join(view(f'{prefix}{shot}-{version}-{i:02d}',key+str(i),shape) for i in range(16))
    degrees=[f'{22.5*i:g}°'.replace('.',',') for i in range(16)]
    degrees[0]='Frente'
    degrees[4]='Hacia la izquierda'
    degrees[8]='Nuca'
    degrees[12]='Hacia la derecha'
    body=panel(0,controls('angle',degrees,2 if temple else 4)+group([crop()]+[
        angles('reposo',v,'angle','cara-') for v in (left,right)])+
        '<p>El dibujo queda fijo. Girá las dos mallas y compará la mirada, la comisura y el borde de la barba. Los perfiles son reconstrucciones a partir de una sola ilustración.</p>')
    body+=panel(1,'<h2>Coincidencia con la ilustración</h2>'+
        group([crop(),crop(left),crop(right)])+
        '<p>Mismo encuadre y escala de píxel. Abrí cada imagen para ver el cuerpo completo en su lienzo original.</p>')
    for game in (False,True):
        poses=[f'{k}-{t}' for k,ticks in cfg['game_samples' if game else 'samples'].items() for t in ticks]
        labels=[p.replace('walk-','Marcha ').replace('punch-','Puñetazo ') for p in poses]
        key='gamePose' if game else 'actionPose'
        mode='gameAngle' if game else 'actionAngle'
        angles_available=range(16) if game else cfg.get('detail_angles',[0,4,12])
        default=2 if temple else (4 if game else 1)
        content=controls(key,labels)+controls(mode,[degrees[i] for i in angles_available],default)
        def cards(v):
            result=''
            for i,pose in enumerate(poses):
                pictures=angles('game-'+pose,v,mode,'','game') if game else ''.join(
                    view(f'cara-{pose}-{v}-{j:02d}',mode+str(k)) for k,j in enumerate(angles_available))
                result+=f'<div class="pose {key}{i}">{pictures}</div>'
            return result
        cards_content=[cards(v) for v in (left,right)]
        content+=group(cards_content if game else [crop()]+cards_content,not game)
        content+=('<p>Cámara elevada del juego. Vista ampliada hasta 2×. Abrí una imagen para inspeccionar sus píxeles nativos.</p>' if game
                  else '<p>Mismo cuadro y cámara centrada en la cabeza para ambas versiones. La referencia de origen permanece en reposo.</p>')
        body+=panel(3 if game else 2,content)
    stats=data['reference']
    table=f'<table><tr><th>Zona</th><th>Color {older}</th><th>Color {newer}</th><th>Borde {older}</th><th>Borde {newer}</th></tr>'
    for k,label in [('ojos','Ojos'),('boca','Boca'),('mandibula_interior','Interior de mandíbula'),
                    ('encuentro_hombro','Borde con hombro'),('mandibula','Mandíbula completa'),('cara','Cara completa')]:
        a,b=[stats[v][k] for v in (left,right)]
        table+=f'<tr><td>{label}</td><td>{number(a["color_mae"])}</td><td>{number(b["color_mae"])}</td><td>{a["different"]}</td><td>{b["different"]}</td></tr>'
    table+='</table>'
    n=len(data['frames'])
    external=sum(r['outside'] for r in data['frames'].values())
    msg='Revisión pendiente' if data['flags'] else 'Controles técnicos superados'
    diagnostic=''
    if temple:
        summary=data['temple_summary']
        value=summary['reduction']
        gain=number(100*value)+' %' if value is not None else 'sin muestras'
        diagnostic=('<h3>Textura de las sienes</h3>'
                    f'<p>Reducción de la contribución del dibujo en superficies con proyección muy extendida en los {n} pares de control · {gain}.</p>'
                    '<p>Se compara cuánto aporta la proyección original donde la superficie ocupa al menos tres veces su área de referencia. Es un indicador de estiramiento, no un porcentaje de fidelidad visual.</p>'
                    '<p>Ambos materiales se renderizan juntos. La V2.8 se vuelve a calcular con su malla, mapas y animación originales. El color puede diferir levemente de sus capturas archivadas.</p>')
    body+=panel(4,'<h2>'+msg+'</h2><div style="overflow-x:auto">'+table+'</div>'+diagnostic+
        '<p>Valores menores indican mayor coincidencia con el PNG. Color mide el error medio absoluto por canal RGB, de 0 a 255, sobre píxeles visibles en ambas imágenes. Borde cuenta los píxeles de silueta que difieren con alfa ≥ 128. Las regiones se superponen.</p>'+
        f'<p>{n} pares de control. Píxeles distintos fuera de la zona retocada y su contorno en las vistas guardadas, {external}. El giro continuo muestra el render directo de cada malla.</p>'+
        '<p class="amber">La revisión artística queda pendiente. Las mediciones del PNG sólo corresponden a su propia cámara.</p>')
    if video:
        playback=' autoplay muted' if temple else ''
        details=''
        if temple:
            motion=read(out/'controles/movimiento.json')
            entries=[]
            for i,frame in motion['frames'].items():
                if frame['shot'].endswith('Cuadro 1'):
                    moment=(int(i)-1)/motion['fps']
                    angle=f'{frame["angle"]:g}'.replace('.',',')
                    label=escape(frame['shot'].split(' ')[0])
                    entries.append(f'<a href="Comparacion.mp4#t={moment:.2f}">{label} · {angle}°</a>')
            details=('<div class="links">'+''.join(entries)+'</div>'
                     '<p>Seguí las marcas claras por encima de cada oreja. El PNG queda fijo mientras ambas versiones comparten la misma cámara y el mismo cuadro.</p>')
        body+=panel(5,f'<video controls playsinline loop{playback} preload="metadata" src="Comparacion.mp4"></video>'+details)
    links=[('Perfiles.png','Lámina'),('modelo/original.png','Original'),('controles/revision.json','Mediciones')]
    if temple:
        links[0:1]=[('Sienes.png','Sienes'),('Perfiles.png','Perfiles')]
    if video:
        links.insert(0,('Comparacion.mp4','MP4'))
    buttons=''.join(f'<a href="{url}">{label}</a>' for url,label in links)
    return f"""<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name} · Comparación facial</title><style>{css}</style><main><header><div>
<small>MODELO 3D &nbsp; / &nbsp; {newer}</small><h1>{name} · {'Textura de las sienes' if temple else 'Estudio facial'}</h1></div>
<div class="links">{buttons}</div></header><nav class="tabs">{radio('tab',panels,5 if video and temple else 0)}</nav>
{body}<footer><span class="sub">Comparación local · 16 ángulos · Misma animación</span>
<span class="sub">Pendiente de aprobación visual</span></footer></main></html>"""


def present(out,ffmpeg=None):
    film(out,ffmpeg)
    (out/'Comparar.html').write_text(page(out),encoding='utf8')

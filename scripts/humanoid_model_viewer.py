"""Generate a self-contained set of local controls. The browser needs no server or JS."""
import json
from html import escape
from pathlib import Path
import sys


def num(x):
    return f'{x:.2f}'.replace('.',',')


def degree(x):
    return f'{x:g}'.replace('.',',')+'°'


def sheet(name,default,options):
    out=f'<div class="chooser {name}" role="group" aria-label="{name}">'
    for k,title in options:
        out+=f'<input type="radio" name="{name}" id="{name}{k}"'+(' checked' if k==default else '')+'>'
        out+=f'<label for="{name}{k}">{escape(title)}</label>'
    return out+'</div>'


def build(root):
    root=Path(root)
    report=json.loads((root/'controles/revision.json').read_text('utf8'))
    p=json.loads((root/'modelo/perfil.json').read_text('utf8'))
    cam=p['camera']
    name=escape(p['name'])
    angular=report['angles']
    game=report.get('game',{})
    css=[]
    sections=[[],[]]
    for i in range(16):
        css.append(f'main:has(#angulo{i}:checked) .d{i}{{display:grid}}')
    for k,key in enumerate([*angular,*game]):
        game_mode=key in game
        stage=sections[int(game_mode)]
        w,h=([p['game']['size']]*2 if game_mode else
             (cam['size'] if key=='reposo' else p.get('action_size',[600,464])))
        css.append(f'main:has(#pose{k}:checked) .p{k}{{display:block}}')
        stage.append(f'<div class="stack p{k}"><div class="head"><strong>Actual</strong><strong>Modelo V2</strong></div>')
        for i in range(16):
            stage.append(f'<div class="row d{i}">')
            for v in ['actual','v2']:
                url=f'vistas/{key}-{v}-{i:02d}.png'
                stage.append(f'<a href="{url}" aria-label="{v} {degree(i*22.5)}" class="view" style="background-image:url({url});aspect-ratio:{w}/{h};max-width:{w*(2 if game_mode else 1)}px"></a>')
            stage.append('</div>')
        stage.append('</div>')
    with_video=(root/'Comparacion.mp4').is_file()
    tabs=[(0,'Giro de 16 vistas'),(1,'PNG original')]
    if game:
        tabs.append((2,'Cámara del juego'))
    if with_video:
        tabs.append((3,'Video'))
    tabs.append((4,'Controles'))
    angle='<div class="angles" role="group" aria-label="Ángulo de cámara">'
    for j in range(16):
        checked=' checked' if j==8 else ''
        angle+=f'<input type="radio" name="angulo" id="angulo{j}"{checked}><label for="angulo{j}"><span style="background-image:url(vistas/reposo-v2-{j:02d}.png)"></span>{degree(j*22.5)}</label>'
    angle+='</div>'
    def pose_label(key):
        parts=key.removeprefix('game-').split('-')
        if len(parts)==1:
            return 'Reposo'
        return {'walk':'Marcha','punch':'Golpe'}.get(parts[0],parts[0].title())+' · '+parts[-1]
    def shots(seq,offset):
        return sheet('pose' if not offset else 'juego',offset,[(i+offset,pose_label(k)) for i,k in enumerate(seq)])
    # Separate radio groups keep the selected motion in each tab.
    rules=''.join(css)
    for k in range(len(angular),len(angular)+len(game)):
        rules=rules.replace(f'#pose{k}:',f'#juego{k}:')
    w,h=cam['size']
    from PIL import Image
    with Image.open(root/'modelo/original.png') as picture:
        iw,ih=picture.size
    dx,dy=[a-b for a,b in zip(cam['pivot'],cam['origin'])]
    png=f'<figure><figcaption>PNG original</figcaption><div class="ref"><img style="left:{100*dx/w}%;top:{100*dy/h}%;width:{100*iw/w}%" src="modelo/original.png" alt="Referencia original"></div></figure>'
    for key,title in [('actual','Actual'),('v2','Modelo V2')]:
        png+=f'<figure><figcaption>{title}</figcaption><div class="ref"><img style="width:100%" src="vistas/png-{key}.png" alt="{title}"></div></figure>'
    ref=report['reference']
    table='<table><thead><tr><th>Zona</th><th>Actual</th><th>V2</th><th>RGB actual</th><th>RGB V2</th></tr></thead><tbody>'
    for key,old in ref['actual'].items():
        new=ref['v2'][key]
        table+=f'<tr><td>{escape(key.title())}</td><td>{num(100*old["iou"])} %</td><td>{num(100*new["iou"])} %</td><td>{num(old["color_mae"])}</td><td>{num(new["color_mae"])}</td></tr>'
    table+='</tbody></table>'
    lines=len(angular)*16
    old,new=[sum(1 for rows in angular.values() for item in rows if item[key]['islands']) for key in ['actual','v2']]
    flag='Hay observaciones para revisar' if report['status']!='TECHNICAL_PASS' else 'Controles técnicos superados'
    detail=f"""<article class="tech"><h2>{flag}</h2>
    <p>Se compararon {lines} vistas por modelo. Se detectaron fragmentos aislados en {old} imágenes de la versión actual y {new} de la V2. La revisión de la cámara del juego abarca otras {len(game)*16} vistas por modelo.</p>
    <p>La V2 usa {report['islands']} zonas de textura independientes. Las superficies ocultas en el PNG son interpretaciones que necesitan revisión artística.</p>
    <h3>Coincidencia con el dibujo</h3>{table}
    <p>Los porcentajes miden la intersección de las siluetas dividida por su unión en la cámara del PNG. En RGB se muestra el error absoluto medio por canal dentro del área común, en una escala de 0 a 255. Un valor menor indica mayor cercanía al color del dibujo.</p>
    <p>La luz, la cámara y los tiempos se comparten entre cada par. Al girar se verifican contorno, contraste, fragmentos y cambios entre ángulos consecutivos. El parecido de las vistas ocultas no tiene una puntuación contra el original.</p>
    <div class="links"><a href="controles/revision.json">Mediciones</a><a href="controles/encuadre.json">Encuadre</a><a href="modelo/materiales.png">Texturas</a><a href="modelo/perfil.json">Perfil</a></div></article>"""
    video='<video controls muted loop playsinline preload="metadata" src="Comparacion.mp4"></video>' if with_video else ''
    rest,maps=map(''.join,sections)
    source=f"""<!doctype html><html lang="es-AR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name} · Modelo 3D V2</title>
<style>{STYLE}
.ref{{aspect-ratio:{w}/{h}}}
{rules}</style><body><main>
<header><h1>{name} <span>/ Modelo 3D</span></h1><div class="badge">V2</div></header>
{sheet('panel',0,tabs)}
<div class="turn">
<section class="viewset rest">{shots(angular,0)}<div class="panel">{rest}</div></section>
<section class="viewset map">{shots(game,len(angular))}<div class="panel">{maps}</div></section>
{angle}
<p class="hint rest">Elegí un ángulo o recorré la fila con las flechas del teclado. Abrí cada figura para verla a tamaño original. Los números de marcha y golpe corresponden al cuadro del máster.</p>
<p class="hint map">Vista ortográfica a {degree(p['game']['elevation'])}. Las celdas de {p['game']['size']} px se muestran ampliadas hasta 2×. Ambas versiones usan el mismo pivote en cada dirección. Falta verificar el giro dentro del motor.</p>
</div>
<section class="png"><div class="trio">{png}</div><p class="hint">Vista calibrada del dibujo a {degree(cam['azimuth'])} de azimut y {degree(cam['elevation'])} de elevación. Se conserva la misma escala en los tres paneles.</p></section>
<section class="movie">{video}</section>
<section class="review">{detail}</section>
</main></body></html>"""
    (root/'Comparar.html').write_text(source,encoding='utf8')


STYLE="""
*{box-sizing:border-box}body{margin:0;background:#121b20;color:#f6f2e8;font:16px/1.5 "Segoe UI",Arial,sans-serif}
main{max-width:1160px;padding:0 30px 22px;margin:auto}
header{display:flex;gap:13px;align-items:center;padding:19px 0 15px}h1{margin:0;font-size:30px;line-height:1.2;letter-spacing:-1px}h1 span{font-weight:400;color:#bac7c7}.badge{font:bold 15px Consolas,monospace;background:#25403b;color:#9be5c2;border-radius:4px;padding:4px 9px}
input{position:absolute;opacity:0;width:1px;height:1px}label{display:block;cursor:pointer;user-select:none}input:focus-visible+label,a:focus-visible{outline:2px solid #edf1e6;outline-offset:1px}
.chooser{display:flex;flex-wrap:wrap;gap:5px;color:#bdcece;font-size:14px;font-weight:550}
.panel.chooser{border-bottom:1px solid #395057;gap:4px 24px;font-size:16px;margin-bottom:15px}
.panel label{padding:7px 0 12px;border-bottom:3px solid transparent}.panel input:checked+label{color:#94e5bf;border-color:currentColor}
.pose,.juego{margin:0 0 12px;gap:5px}.pose label,.juego label{background:#243238;border-radius:5px;padding:5px 11px}.pose input:checked+label,.juego input:checked+label{color:#101d21;background:#9fe3c2}
.chooser label:hover,.angles label:hover{color:white;background-color:#35484b}
.viewset>.panel,.trio{overflow:hidden;background:radial-gradient(ellipse at 50% 30%,#374448,#222e34 85%);border:1px solid #3a4a4f;border-radius:8px}
.viewset>.panel{background-size:50% 100%}
.stack,.row,section,.turn,.hint{display:none}
main:has(#panel0:checked) .turn,main:has(#panel2:checked) .turn,main:has(#panel0:checked) .rest,main:has(#panel1:checked) .png,main:has(#panel2:checked) .map,main:has(#panel3:checked) .movie,main:has(#panel4:checked) .review{display:block}
.head,.row{grid-template-columns:repeat(2,1fr);text-align:center;align-items:center;position:relative}
.head{display:grid;padding-top:10px}.head strong,figcaption{font-weight:600;color:#f6ca85}.head strong+strong,figure:last-child figcaption{color:#9ce5c4}
.row:before{content:"";position:absolute;height:94%;top:1%;left:50%;width:1px;background:#465459}
.view,.angles span{display:block;background-position:center;background-size:contain;background-repeat:no-repeat;width:100%;margin:auto}
.view,.ref img,.angles span{image-rendering:pixelated}
.angles{display:grid;grid-template-columns:repeat(16,1fr);gap:5px;margin-top:12px}.angles label{background:#223037;border:1px solid transparent;border-radius:5px;text-align:center;padding:4px 0;color:#c6d1d0;font:13px/1.45 Consolas,monospace}
.angles span{height:64px;margin-bottom:2px}.angles input:checked+label{background:#2d4d46;color:#a6f4cd;border-color:#88d8b5}
.hint{font-size:14px;color:#afc0c2;max-width:92ch;margin:12px 0}
.trio{display:grid;grid-template-columns:repeat(3,1fr);padding:14px 0}.ref{position:relative;max-width:320px;margin:auto}.ref img{position:absolute;left:0;top:0}
figure{margin:0;text-align:center}figure:first-child figcaption{color:#ecefe2}figure+figure{border-left:1px solid #516367}
.movie video{display:block;width:100%;max-height:75vh}
.tech{max-width:840px;margin:26px 0 0}.tech p{color:#c1ced0}a{color:#a5e9ca;text-underline-offset:4px}.links{display:flex;flex-wrap:wrap;gap:18px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{border-bottom:1px solid #394d50;text-align:right;padding:8px}td:first-child,th:first-child{text-align:left;padding-left:0}td:nth-child(3),td:nth-child(5){color:#a3eac8}
@media(max-width:900px){main{padding:0 15px 20px}.angles{grid-template-columns:repeat(8,1fr)}.angles span{height:42px}.panel.chooser{font-size:14px;gap:3px 15px}.pose,.juego{font-size:13px}.pose label,.juego label{padding:5px 8px}.view{max-height:450px}}
@media(max-width:600px){h1{font-size:24px}.head,.trio{font-size:13px}.angles label{font-size:11px}.angles{gap:3px}.angles span{height:36px}header{padding:14px 0 8px}.hint,.tech p{font-size:13px}.panel label{padding:6px 0}.panel.chooser{gap:2px 10px}th,td{padding:7px 2px;font-size:12px}main{padding:0 10px 16px}.tech h2{font-size:21px}.row a{min-height:145px}.trio{grid-template-columns:repeat(2,1fr)}figure:first-child{grid-column:1/-1}.trio .ref{max-width:180px}figure:first-child .ref{max-width:146px}}
"""
if __name__=='__main__':
    build(Path(sys.argv[1]))

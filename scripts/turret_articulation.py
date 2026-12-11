"""Bake layered sprite parts with rigid pivots, local hinges and an elevated orthographic camera."""
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw

from turret_combat import PHASES
from turret_planar import PlanarView, register_head


CHANNELS = ("yaw", "flap", "pitch", "hinge", "dx", "dy", "lift")


def _vector(values, length):
    arr = np.asarray(values, dtype=float)
    if arr.shape != (length,) or not np.isfinite(arr).all():
        raise ValueError(f"Se esperaba un vector finito de {length} componentes")
    return arr


def _knots(curve):
    if isinstance(curve, (int, float)):
        curve = [curve]
    if not isinstance(curve, list) or not curve:
        raise ValueError("La curva debe contener al menos una muestra")
    if isinstance(curve[0], (list, tuple)):
        points = np.array([_vector(p, 2) for p in curve])
        if points[0, 0] < 0 or points[-1, 0] > 1 or (np.diff(points[:, 0]) <= 0).any():
            raise ValueError("Los tiempos de la curva deben crecer en el intervalo [0,1]")
        return points
    v = _vector(curve, len(curve))
    return np.column_stack((np.linspace(0, 1, len(v)), v))


def _evaluate(knots, t):
    index = int(np.searchsorted(knots[:, 0], t))
    if index == 0 or index == len(knots):
        return float(knots[0 if index == 0 else -1, 1])
    (a, va), (b, vb) = knots[index-1:index+1]
    u = (t-a)/(b-a)
    return float(va+(vb-va)*u*u*(3-2*u))


def _rotation(axis, degrees):
    x, y, z = axis
    angle = math.radians(degrees)
    skew = np.array(((0,-z,y),(z,0,-x),(-y,x,0)))
    return np.eye(3) + math.sin(angle)*skew + (1-math.cos(angle))*(skew@skew)


@dataclass
class Piece:
    image: Image.Image
    origin: tuple
    pivot: np.ndarray
    axis: np.ndarray
    parent: str | None
    edges: np.ndarray
    edge_colours: np.ndarray
    thickness: float


def _outline(image):
    rgba=np.asarray(image)
    inside=rgba[:,:,3]>=105
    bordered=np.pad(inside,1)
    h,w=inside.shape
    lines,colours=[],[]
    for dx,dy,start,end in ((0,-1,(0,0),(1,0)),(1,0,(1,0),(1,1)),
                            (0,1,(1,1),(0,1)),(-1,0,(0,1),(0,0))):
        y,x=np.nonzero(inside & ~bordered[1+dy:1+dy+h,1+dx:1+dx+w])
        xy=np.column_stack((x,y))
        lines.append(np.stack((xy+start,xy+end),axis=1))
        colours.append(rgba[y,x])
    return np.concatenate(lines),np.concatenate(colours)


class JointState:
    def __init__(self, source_size, matrices, signature, loaded, feed):
        self.source_size = source_size
        self.matrices = matrices
        self.signature = signature
        self.loaded = loaded
        self.feed = feed

    def world(self, part, xy):
        x, y = _vector(xy, 2)*self.source_size
        return (self.matrices[part] @ (x,y,0,1))[:3]


class ArticulatedHead:
    def __init__(self, original, rig, directory, width, pivot, mount, canvas, depth,
                 thickness=1, spherical=False):
        self.rig = rig
        self.source_size = np.array(original.size, dtype=float)
        self.width = float(width)
        self.scale = width/original.width
        self.pivot = _vector(pivot, 2)*self.source_size
        self.mount, self.canvas = _vector(mount, 2), tuple(canvas)
        self.depth, self.thickness, self.spherical = depth, thickness, spherical
        if not 0 < depth <= 1 or not math.isfinite(width) or width <= 0:
            raise ValueError("La escala y la profundidad de cámara deben ser positivas")
        self.vertical = self.scale*math.sqrt(1-depth**2)
        work_size = (max(1,round(2*width)), max(1,round(2*width*original.height/original.width)))
        self.source_per_pixel = self.source_size / work_size
        directory = Path(directory).resolve()

        def master(name):
            path = (directory/name).resolve()
            if not path.is_relative_to(directory):
                raise ValueError("La pieza debe estar dentro de la carpeta de autoría")
            with Image.open(path) as im:
                if im.size != original.size:
                    raise ValueError(f"{name} debe compartir el lienzo del cabezal {original.size}")
                return im.copy()

        def piece(art, pivot_px, axis, parent, edge):
            axis = _vector(axis, 3)
            norm = np.linalg.norm(axis)
            if norm < 1e-8:
                raise ValueError("Eje de bisagra de longitud cero")
            reduced = art.convert("RGBA").resize(work_size, Image.Resampling.LANCZOS)
            box = reduced.getchannel("A").getbbox()
            if box is None:
                raise ValueError("Una pieza carece de píxeles")
            cropped=reduced.crop(box)
            edges,colours=_outline(cropped)
            if not math.isfinite(edge) or edge<0:
                raise ValueError("El espesor debe ser finito y positivo o cero")
            return Piece(cropped,box[:2],np.array([*pivot_px,0]),axis/norm,parent,edges,colours,edge)

        original = original.convert("RGBA")
        remaining = original.getchannel("A")
        self.pieces = {}
        for item in rig["parts"]:
            name = item["id"]
            if not isinstance(name,str) or not name or "." in name or name in self.pieces or name == "core":
                raise ValueError(f"Identificador de pieza inválido o repetido: {name}")
            mask = None
            if "mask" in item:
                raw = master(item["mask"])
                mask = raw.getchannel("A") if "A" in raw.getbands() else raw.convert("L")
            elif "poly" in item:
                points = [tuple(_vector(pt,2)*self.source_size) for pt in item["poly"]]
                if len(points) < 3:
                    raise ValueError(f"Polígono insuficiente en {name}")
                mask = Image.new("L", original.size)
                ImageDraw.Draw(mask).polygon(points, fill=255)
            if mask is None and "texture" not in item:
                raise ValueError(f"{name} necesita un recorte o una textura")
            if mask is not None:
                alpha = ImageChops.multiply(mask, remaining)
                remaining = ImageChops.subtract(remaining, alpha)
            if "texture" in item:
                art = master(item["texture"]).convert("RGBA")
            else:
                art = original.copy()
                art.putalpha(alpha)
            self.pieces[name] = piece(art, _vector(item["pivot"],2)*self.source_size,
                                      item.get("axis",(1,0,0)), item.get("parent","core"),
                                      item.get("thickness",self.thickness))
        body = original.copy()
        body.putalpha(remaining)
        self.pieces["core"] = piece(body,self.pivot,(1,0,0),None,self.thickness)
        self.underpaint = (piece(master(rig["core_underpaint"]),self.pivot,(1,0,0),None,0)
                           if "core_underpaint" in rig else None)
        self.draw = rig["draw"]
        if len(self.draw)!=len(self.pieces) or set(self.draw)!=set(self.pieces):
            raise ValueError("El orden de dibujo debe contener cada pieza y el núcleo una vez")
        self.hierarchy = ["core"]
        while len(self.hierarchy) < len(self.pieces):
            connected = [n for n,p in self.pieces.items() if n not in self.hierarchy and p.parent in self.hierarchy]
            if not connected:
                raise ValueError("Padre ausente o ciclo en las articulaciones")
            self.hierarchy.extend(connected)
        self.socket_part = rig["socket"]["part"]
        if self.socket_part not in self.pieces:
            raise ValueError("La pieza declarada para la boca no existe")
        self.socket = _vector(rig["socket"]["xy"], 2)
        self.feed_from = _vector(rig.get("feed",{}).get("from",self.socket),2)
        self.curves, self.feeds = {}, {}
        for phase in PHASES:
            data = rig["phases"][phase]
            count = data["frames"]
            if type(count) is not int or count < 1:
                raise ValueError(f"Cantidad de cuadros inválida en {phase}")
            if "loaded" in data and (len(data["loaded"])!=count or
                                     any(type(v) is not bool or (phase=="release" and v) for v in data["loaded"])):
                raise ValueError(f"Revisá la munición acoplada en {phase}")
            curves = {}
            for key,values in data.get("curves",{}).items():
                split=key.split(".")
                if len(split)!=2 or split[0] not in self.pieces or split[1] not in CHANNELS:
                    raise ValueError(f"Canal de articulación desconocido: {key}")
                curves[tuple(split)] = _knots(values)
            self.curves[phase] = curves
            self.feeds[phase] = _knots(rig.get("feed",{}).get(phase,1))
        for mark in rig.get("witnesses",[]):
            if not isinstance(mark, dict) or not isinstance(mark.get("label"), str) or not mark["label"].strip():
                raise ValueError("Cada punto de control debe tener una etiqueta legible")
            if mark["part"] not in self.pieces:
                raise ValueError("El punto de control pertenece a una pieza ausente")
            _vector(mark["xy"],2)
            if mark.get("expect") not in (None, "moving", "fixed"):
                raise ValueError(f"expect debe ser moving o fixed en {mark['label']}")
            if "phases" in mark:
                phases = mark["phases"]
                if (mark.get("expect") != "moving" or not isinstance(phases, list) or not phases
                        or any(phase not in PHASES for phase in phases)):
                    raise ValueError(f"Indicá fases de movimiento válidas en {mark['label']}")

    def state(self, phase, index):
        data = self.rig["phases"][phase]
        count = data["frames"]
        if index < 0 or index >= count:
            raise IndexError(index)
        t = index/(count if phase=="ready" else max(1,count-1))
        values = {key:_evaluate(curve,t) for key,curve in self.curves[phase].items()}
        matrices, signature = {}, []
        for name in self.hierarchy:
            p = self.pieces[name]
            yaw,flap,pitch,hinge,dx,dy,lift = (values.get((name,k),0.) for k in CHANNELS)
            signature.extend(round(v,7) for v in (yaw,flap,pitch,hinge,dx,dy,lift))
            transform = np.eye(4)
            rotation = np.eye(3)
            for angle,axis in ((yaw,(0,0,1)),(pitch,(0,-1,0)),(flap,(1,0,0)),(hinge,p.axis)):
                if angle:
                    rotation = rotation@_rotation(axis,angle)
            transform[:3,:3] = rotation
            transform[:3,3] = p.pivot-rotation@p.pivot + np.array((dx,dy,lift))*self.source_size[0]
            matrices[name] = matrices[p.parent]@transform if p.parent else transform
        default = phase in ("ready","prepare") or (phase=="reload" and t>=.67)
        loaded = data["loaded"][index] if "loaded" in data else default
        feed = _evaluate(self.feeds[phase], t)
        if (phase == "prepare" and loaded and index == count-1) or (phase == "release" and index == 0):
            # Compare on the carrier itself. A swinging cup may occupy a different
            # screen position in each pose while keeping the projectile at its outlet.
            gap = (1-feed) * (self.feed_from-self.socket) * self.source_size * self.scale
            if np.linalg.norm(gap) > .5:
                raise ValueError(f"{phase}[{index}].feed deja la munición fuera del socket de {self.socket_part}")
        return JointState(self.source_size, matrices, tuple(signature), loaded, feed)

    def _camera(self, degrees):
        flat=register_head(self.pivot,self.mount,degrees,self.scale,self.depth)
        return np.array(((flat.a,flat.b,0,flat.tx),(flat.c,flat.d,-self.vertical,flat.ty)))

    def screen_point(self,state,part,xy,degrees):
        return (self._camera(degrees) @ (*state.world(part,xy),1)).tolist()

    def hold_joint(self,state,reference,part):
        """Freeze one local joint while its parent and all unrelated joints keep their sampled poses."""
        parent=self.pieces[part].parent
        desired=reference.matrices[part]
        if parent:
            desired=state.matrices[parent]@np.linalg.inv(reference.matrices[parent])@desired
        correction=desired@np.linalg.inv(state.matrices[part])
        matrices=state.matrices.copy()
        branch={part}
        for name in self.hierarchy:
            if name==part or self.pieces[name].parent in branch:
                branch.add(name)
                matrices[name]=correction@matrices[name]
        return JointState(self.source_size,matrices,(),state.loaded,state.feed)

    def ammo(self,state,degrees):
        xy=self.feed_from*(1-state.feed)+self.socket*state.feed
        position=self.screen_point(state,self.socket_part,xy,degrees)
        matrix=self._camera(degrees)@state.matrices[self.socket_part]
        axis=matrix[:,0]
        return dict(socket=[round(float(v),3) for v in position], loaded=state.loaded,
                    ammo_angle=round(math.degrees(math.atan2(axis[1],axis[0]))%360,5),
                    ammo_scale=1 if self.spherical else round(max(.08,np.linalg.norm(axis)/self.scale),5))

    def _surface(self,piece,transform,camera):
        matrix=camera@transform
        m=matrix[:,:2]*self.source_per_pixel
        origin=m@piece.origin+matrix[:,3]
        det=np.linalg.det(m)
        corners=np.array([(0,0),(piece.image.width,0),(0,piece.image.height),piece.image.size])
        screen=corners@m.T+origin
        normal=transform[:3,2]
        edge_vector=-(camera[:,:3]@normal)*(piece.thickness/max(self.vertical,self.scale*.3))
        screen=np.concatenate((screen,screen+edge_vector))
        left,top=np.floor(screen.min(axis=0)).astype(int)-3
        right,bottom=np.ceil(screen.max(axis=0)).astype(int)+4
        view=PlanarView(*m.ravel(),origin[0]-left,origin[1]-top)
        brightness=float(np.clip(.85+.15*normal[2]-.19*normal[0]-.13*normal[1],.64,1.13))
        if det<0:
            brightness*=.74
        box_size=(right-left,bottom-top)
        # At grazing angles the face can be thinner than a pixel. Project the exposed material
        # edge from the cutout's real contour so a tine, fold or slider still has a thickness.
        if piece.thickness and abs(det)<.24*self.scale**2*np.prod(self.source_per_pixel):
            rim=Image.new("RGBA",(2*box_size[0],2*box_size[1]))
            draw=ImageDraw.Draw(rim)
            projected=(piece.edges@m.T+origin-(left,top))*2
            drop=2*edge_vector
            delta=projected[:,1]-projected[:,0]
            facing=delta[:,0]*drop[1]-delta[:,1]*drop[0]
            idx=np.flatnonzero(facing<0 if det>=0 else facing>0)
            quads=np.concatenate((projected[idx],projected[idx,::-1]+drop),axis=1).round().astype(int)
            colours=piece.edge_colours[idx].copy()
            colours[:,:3]=np.rint(colours[:,:3]*(brightness*.65)).clip(0,255)
            for quad,colour in zip(quads.reshape(-1,8).tolist(),colours.tolist()):
                draw.polygon(quad,fill=tuple(colour))
            picture=rim.resize(box_size,Image.Resampling.LANCZOS)
            if abs(det)>1e-7:
                picture.alpha_composite(view.paint(piece.image,box_size,0,brightness))
        elif abs(det)>1e-7:
            picture=view.paint(piece.image,box_size,piece.thickness,brightness)
        else:
            return None
        bbox=picture.getchannel("A").getbbox()
        if not bbox:
            return None
        # For pixels on the same line of sight elevation orders opaque surfaces.
        slope=transform[2,:2]@np.linalg.pinv(matrix[:,:2])
        intercept=transform[2,3]-slope@matrix[:,3]
        return picture.crop(bbox),(left+bbox[0],top+bbox[1]),slope,intercept

    def paint(self,state,degrees):
        camera=self._camera(degrees)
        layers=[]
        if self.underpaint:
            floor=self._surface(self.underpaint,state.matrices["core"],camera)
            if floor:
                layers.append((floor[0],floor[1],np.zeros(2),-1.e9))
        for name in self.draw:
            layer=self._surface(self.pieces[name],state.matrices[name],camera)
            if layer:
                layers.append(layer)
        canvas=Image.new("RGBA",self.canvas)
        for picture,origin,_,_ in layers:
            canvas.alpha_composite(picture,origin)
            if (origin[0]<0 or origin[1]<0 or origin[0]+picture.width>canvas.width
                    or origin[1]+picture.height>canvas.height):
                box=picture.getchannel("A").point(lambda a:255 if a>24 else 0).getbbox()
                if box and (box[0]+origin[0]<0 or box[1]+origin[1]<0 or
                            box[2]+origin[0]>canvas.width or box[3]+origin[1]>canvas.height):
                    raise ValueError(f"Una pieza visible sale del lienzo en {degrees:g}°")
        # Only intersections need per-pixel sorting; flat poses already use the artist's draw order.
        if not any(np.any(np.abs(s)>1e-7) or (abs(i)>1e-7 and i>-1.e8) for _,_,s,i in layers):
            return canvas
        coverage=np.zeros((canvas.height,canvas.width),dtype=np.uint16)
        active=[]
        for pic,(left,top),slope,intercept in layers:
            x0,y0=max(0,left),max(0,top)
            x1,y1=min(canvas.width,left+pic.width),min(canvas.height,top+pic.height)
            if x1<=x0 or y1<=y0:
                continue
            rgba=np.asarray(pic)[y0-top:y1-top,x0-left:x1-left]
            coverage[y0:y1,x0:x1]+=rgba[:,:,3]!=0
            active.append((rgba,x0,y0,x1,y1,slope,intercept))
        ys,xs=np.nonzero(coverage>1)
        if not xs.size:
            return canvas
        colours=np.zeros((len(active),len(xs),4),dtype=np.uint8)
        heights=np.full((len(active),len(xs)),-np.inf)
        for n,(rgba,x0,y0,x1,y1,slope,intercept) in enumerate(active):
            idx=np.flatnonzero((xs>=x0)&(xs<x1)&(ys>=y0)&(ys<y1))
            colours[n,idx]=rgba[ys[idx]-y0,xs[idx]-x0]
            heights[n,idx]=np.round((xs[idx]+.5)*slope[0]+(ys[idx]+.5)*slope[1]+intercept,4)
        order=np.argsort(heights,axis=0,kind="stable")
        ordered=colours[order,np.arange(len(xs))[None,:]].astype(float)/255
        rgb=np.zeros((len(xs),3))
        alpha=np.zeros((len(xs),1))
        for row in ordered:
            a=row[:,3:4]
            rgb=row[:,:3]*a+rgb*(1-a)
            alpha=a+alpha*(1-a)
        result=np.array(canvas)
        result[ys,xs,:3]=np.rint(255*rgb/np.maximum(alpha,1.e-12)).clip(0,255).astype(np.uint8)
        result[ys,xs,3]=np.rint(255*alpha[:,0]).astype(np.uint8)
        return Image.fromarray(result)

    def render(self,state,degrees):
        return self.paint(state,degrees), self.ammo(state,degrees)

"""Seam-aware charts for fitted ring meshes. Texels are evaluated in 3D rest space.
Each part has a unique island with wrapped padding. No camera-dependent repaint.
"""
import numpy as np
from PIL import Image
from humanoid_model import axes, material_name, project, rings, smooth


def noise(p, frequency, seed):
    """Trilinear value noise in model centimetres, continuous across the UV seam."""
    u = p*frequency+seed*2.735
    k = np.floor(u).astype('i4')
    s = u-k
    s = s*s*(3-2*s)
    q = k @ np.array([1,113,941],dtype='i4')
    def value(x):
        return np.mod(np.sin(x*17.947+seed*78.233)*41213.3127,1.)
    def mix(a,b,t):
        return a+t*(b-a)
    def plane(idx):
        return mix(mix(value(idx),value(idx+1),s[...,0]),
                   mix(value(idx+113),value(idx+114),s[...,0]),s[...,1])
    return mix(plane(q),plane(q+941),s[...,2])


def pigment(material,label,p,n,u,v,seed):
    """Pixel-scale charcoal, hide and metal palette. Each surface owns the motif."""
    x,y,z = p.transpose(2,0,1)
    nx,ny,nz = n.transpose(2,0,1)
    coarse = noise(p,.119,seed)
    fleck = noise(p,.49,seed+1.)
    grit = noise(p,1.17,seed+2.)
    fold = np.cos(2*np.pi*(u*8+.48*coarse+.07*np.sin(v*14)))
    edge = (1.-np.abs(nz))
    key = (-.45*nx+.32*ny+.83*nz)
    def rgb(*args):
        return np.array(args,dtype=float)
    def paint(base,amount):
        return np.asarray(base)*amount[...,None]
    def mix(a,b,t):
        return a+(b-a)*np.clip(t,0.,1.)[...,None]
    light = .79 + .42*coarse+.27*(fleck-.5)+.24*(grit-.5)
    if material=='eye':
        color = (rgb(245,179,86) if label.startswith('Iris') else rgb(16,13,13))
        c = paint(color,.99+.15*key)
    elif material in ('skin','face'):
        scatter = .52*fleck+.25*grit+.23*coarse
        tone = light*(1.+.27*key)+.15*fold*coarse
        # Stone-like patches, broken contours, small clusters of mineral highlights.
        vein = np.abs(noise(p,.203,seed+3.)-.43)
        tone -= .25*(vein<.036)*(.35+fleck)
        tone -= .23*(scatter<.34)
        tone += (.36*(scatter>.64)+.45*(scatter>.718))*(.7+.42*key)
        if label=='Torso':
            dz = z-186.
            groove = np.exp(-((x+1.3*np.sin(z*.17))/2.)**2)
            ridge = np.exp(-((np.abs(x)-5.-.071*dz)/3.2)**2)
            blade = np.exp(-((dz+9.-.56*np.abs(x)+1.45*coarse)/2.1)**2)
            tone *= 1.+smooth(y,12,31)*(-.4*groove+.23*ridge-.29*blade+.12*np.sin(z*.27+x*.07))
        if label.startswith(('Muslo','Pantorrilla','Rotula')):
            tone *= .72
        if label.startswith(('Puno','Pulgar','Dedo')):
            tone *= .86
        if material=='face':
            tone *= .85
        c = paint(rgb(75,74,73),tone)
        c += paint(rgb(29,21,11),smooth(tone,1.15,1.8))
    elif material in ('hide','beard','rag'):
        angular = .92*fold+.53*np.cos(2*np.pi*(u*13+.39*coarse))+.52*fleck
        k = (.9+.4*angular+.38*key)*light
        if material=='beard':
            c = paint(rgb(34,30,27),k)
        else:
            fur = label.startswith(('Manto','Fleco','Piel'))
            if label.startswith('Manto'):
                k = (.46+.44*light+.17*angular+.23*key-.25*(fleck<.38))*(.66+.19*v)
                k *= 1.-.32*smooth(v,.86,1.)
                k += .33*(grit>.72)*(fleck>.57)
            else:
                k *= (.64+.58*v) if fur else .8
            k += (grit>.75)*(fleck>.52)*.27
            c = paint(rgb(102,72,44) if fur else rgb(71,52,36),k)
            c += paint(rgb(53,51,43),np.maximum(k-1.17,0.))
            c = mix(c,rgb(25,20,16),.57*(angular<-.65))
    elif material in ('belt','cuff','boot','brass'):
        brass = material=='brass'
        cuff = material=='cuff'
        belt = material=='belt'
        metal = brass or cuff
        base = rgb(132,92,51) if brass else (rgb(64,61,59) if cuff else rgb(56,40,30))
        shine = np.maximum(0,key)**4
        tone = light*(.79+.35*key+.13*fold)
        if material=='boot':
            tone += .27*np.cos(1.52*z+coarse*3.)
            base = rgb(61,52,41)
        c = paint(base,tone)
        c += paint(rgb(89,79,63),shine*(.52 if metal else .24)+.45*(grit>.81))
        if belt or cuff or label.startswith('Tobillera'):
            # Wrapped hems, recessed seams, surviving worn brass and raised studs.
            width = .163 if belt else .131
            q = np.minimum(v,1.-v)
            d = q-width+.009*(grit-.5)
            c = mix(c,rgb(31,24,19),.92*(d<.052))
            c = mix(c,paint(rgb(141,105,65),light+.25*key),.97*(np.abs(d)<.022))
            c = mix(c,rgb(220,192,148),(.65+.33*grit)*(np.abs(d+.018)<.009))
            c = mix(c,rgb(130,94,55),.87*(np.abs(d-.067)<.009))
            period = 14 if belt else 9
            dx = (np.mod(u*period+.5,1.)-.5)*(16 if belt else 14)
            dy = (q-width-.148)*42.
            radius = np.hypot(dx,dy)
            c = mix(c,rgb(19,14,12),.98*(radius<2.4))
            c = mix(c,rgb(123,86,49),.98*(radius<1.55))
            c = mix(c,rgb(236,208,158),.91*(np.hypot(dx+.45,dy+.64)<.74))
            if belt:
                strap = np.abs(np.mod(u*7.+.27,1.)-.5)*33.
                c = mix(c,rgb(20,14,12),.95*(strap<4.3))
                c = mix(c,paint(rgb(84,58,37),light+.2*key),.9*(strap<3.1))
                c = mix(c,rgb(170,129,75),.72*(np.abs(strap-2.6)<.41))
    else:
        raise ValueError('Unknown material '+material)
    return np.clip(np.rint(c/3.)*3,7,246).astype('u1')


def projected_chart(m, control, source, camera, depth):
    """Preserve the illustration where actually visible. Do not project props onto skin."""
    p = m['v']
    camera_axes = axes(camera['azimuth'],camera['elevation'])
    uv = project(p,camera)
    h,w = depth.shape
    xy = (uv-camera['origin']+camera['pivot'])*np.array([w,h])/camera['size']
    ix = np.clip(np.floor(xy[:,0]).astype(int),0,w-1)
    iy = np.clip(np.floor(xy[:,1]).astype(int),0,h-1)
    sampled = depth[iy,ix]
    behind = sampled-p@camera_axes[2]
    alpha = np.asarray(source)[:,:,3]
    pixel = np.clip(np.floor(uv).astype(int),0,np.array(source.size)-1)
    clear = alpha[pixel[:,1],pixel[:,0]]<128
    hidden = smooth(behind,1.4,6.5)
    grazing = 1.-smooth(m['vn']@camera_axes[2],-.14,.32)
    blend = np.maximum(grazing,hidden)
    blend[clear] = 1.
    original_count = len(control['v'])
    blend[original_count:] = 1.
    # Optional landmarks prevent the projected shoulder from painting the jaw.
    for rule in camera.get("occluders",[]):
        labels=m['labels'][m['group']]
        sel = np.isin(labels,rule['labels'])
        x0,y0,x1,y1=rule['box']
        x,y=uv.T
        mask = sel & (x>=x0) & (y>=y0) & (x<x1) & (y<y1)
        blend[mask] = np.maximum(blend[mask],smooth(behind[mask],.3,2.))
    # The source projection on the legs and face follows the new geometry.
    # Keep a safe texel under the interpolated border instead of exposing alpha.
    m['tex'][:original_count] = np.where(clear[:original_count,None],
        control['tex'],uv[:original_count])
    m['aux'][:,2] = blend
    m['aux'][:,3] = 1.
    return dict(vertices=len(uv),fully_inferred=int((blend>.999).sum()),
                fully_projected=int((blend<.001).sum()),occluded=int((hidden>.5).sum()))


def chart(points, normals, density):
    """Reparameterize by mean arclength, including the closing edge."""
    def knots(v):
        delta = np.mean(np.linalg.norm(np.diff(v,axis=0),axis=-1),axis=1)
        s = np.r_[0,np.cumsum(np.maximum(1.e-4,delta))]
        return s/s[-1],max(10,int(np.ceil(s[-1]*density)))
    ku,width = knots(np.concatenate((points,points[:,:1]),axis=1).transpose(1,0,2))
    kv,height = knots(points)
    u = (np.arange(width)+.5)/width
    v = (np.arange(height)+.5)/height
    def at(k,t):
        q = np.interp(t,k,np.arange(len(k)))
        return q.astype(int), (q-q.astype(int))[:,None]
    i,du = at(ku,u)
    j,dv = at(kv,v)
    def interp(data):
        a = data[:,i]*(1.-du)+data[:,(i+1)%len(ku[:-1])]*du
        return a[j]*(1.-dv[:,None])+a[j+1]*dv[:,None]
    uv = np.stack(np.meshgrid(ku[:-1]*width,kv*height),axis=-1)
    return uv, interp(points), interp(normals), u[None,:], v[:,None]


def bake_atlas(m, profile, density=1.56, width=2048):
    tiles = []
    for i,(label,grid,faces) in enumerate(rings(m)):
        name = material_name(profile,label)
        uv,p,n,u,v = chart(m['v'][grid],m['vn'][grid],density)
        tile = pigment(name,label,p,n,u,v,i+1)
        if name in profile.get('material_tint',{}):
            tint=np.asarray(profile['material_tint'][name],dtype=float)
            if tint.shape!=(3,) or not np.isfinite(tint).all() or (tint<0).any():
                raise ValueError('Invalid RGB gain for '+name)
            tile=np.clip(np.rint(tile*tint),0,255).astype('u1')
        tiles.append((tile,grid,faces,uv,label,name))
    # Shelf packing is stable for identical assets. Do not share islands across parts.
    tiles.sort(key=lambda t:-t[0].shape[0])
    pad = 3
    x=y=row=0
    boxes = {}
    for tile,_,_,_,label,name in tiles:
        h,w = tile.shape[:2]
        if w+2*pad>width:
            raise ValueError(f'Atlas too narrow for {label}')
        if x+w+2*pad>width:
            y += row
            x=row=0
        boxes[label]=dict(rect=[x+pad,y+pad,w,h],material=name)
        x += w+2*pad
        row = max(row,h+2*pad)
    atlas = np.zeros((((y+row+31)//32)*32,width,3),dtype='u1')
    corner = np.empty((*m['tri'].shape,2),dtype='f4')
    for tile,grid,ids,uv,label,_ in tiles:
        x,y,w,h = boxes[label]['rect']
        pixels = np.pad(tile,((0,0),(pad,pad),(0,0)),mode='wrap')
        atlas[y-pad:y+h+pad,x-pad:x+w+pad] = np.pad(pixels,((pad,pad),(0,0),(0,0)),mode='edge')
        m['aux'][grid,:2] = uv+[x,y]
        tc = m['aux'][m['tri'][ids],:2].copy()
        # On the last quad, longitude zero is the RIGHT edge of the island.
        wrap = np.ptp(tc[:,:,0],axis=1)>.5*w
        tc[:,:,0] += (wrap[:,None] & (tc[:,:,0]<x+w*.5))*w
        # Fan caps terminate inside the same chart. Keep all interpolants in bounds.
        tc[:,:,0] = np.clip(tc[:,:,0],x,x+w)
        corner[ids]=tc
    m['corner_uv'] = corner
    return Image.fromarray(atlas),boxes

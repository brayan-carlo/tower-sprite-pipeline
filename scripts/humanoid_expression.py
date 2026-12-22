"""Refine the sides of a facial rig without changing the character's animation."""
import numpy as np
from humanoid_model import axes, project, rings, normals, smooth


def profile_sculpt(model, styles, cam, chart_height, strength=1.0):
    """Apply calibrated centimetre offsets in rest space, on named facial solids only."""
    if not 0 < strength <= 1.6:
        raise ValueError("Invalid relief")
    for label, grid, _ in rings(model):
        if label not in styles:
            continue
        key, material=styles[label]
        pos=model['v'][grid].copy()
        x,y,z=np.moveaxis(pos,-1,0)
        center=(pos.max(axis=(0,1))+pos.min(axis=(0,1)))/2
        side=np.sign(center[0])
        front=1-smooth(y,-62,-49)
        if material=='iris':
            x += strength*(.12*(x-center[0])+.08*side)
            y += strength*(.38*(y-center[1])-.26)
            z += strength*.09*(z-center[2])
        elif material=='socket':
            y -= strength*front*.26
        elif material=='lid':
            y -= strength*.38*front
            z += strength*.18*front
        elif material=='lid_dark':
            y -= strength*.55*front
            z -= strength*.14*front
        elif material=='cheek':
            y -= strength*.7*front
        elif material=='ivory':
            y -= strength*(.24+.15*smooth(abs(x+2.8),3,8))
            z += strength*(.19 if key.endswith(('_0','_7')) else .07)*(z-center[2])
        elif material=='lip':
            y -= strength*(.39+.55*smooth(abs(x+2.8),3,9))*front
            z -= strength*.32*smooth(abs(x+2.8),4,9)
        elif key=='mouth':
            y -= strength*.24*front
            z -= strength*.35*smooth(abs(x+2.8),4,9)
        elif material=='jowl':
            y -= strength*.63*front
        elif material=='fold':
            y -= strength*.47*front
        elif material=='chin':
            y -= strength*.44*front
        elif material=='muzzle':
            y -= strength*.27*front
        elif material=='ridge' and key.startswith('brow'):
            y += strength*.5*(1-smooth(y,-58,-52))
        else:
            continue
        model['v'][grid]=pos
        model['vn'][grid]=normals(pos)
        model['tex'][grid]=project(pos.reshape(-1,3),cam).reshape(*grid.shape,2)+[0,chart_height]
        # Use the material of the solid on the unobserved side of each feature.
        normal=model['vn'][grid]
        blend=model['aux'][grid,2]
        if material in ('iris','socket','lid_dark','ivory') or key=='mouth':
            front_weight=smooth(normal @ axes(cam['azimuth'],cam['elevation'])[2],-.06,.25)
            if material=='iris':
                blend=1.-front_weight
            else:
                blend=np.maximum(blend,(1.-front_weight)*smooth(abs(normal[:,:,0]),.25,.8))
        # Changes are stored once. No pose or render-time orientation adjustment.
        model['aux'][grid,2]=blend
    return model


def side_pigment(model, styles, boxes, cam, original, atlas, depth, strength=1.):
    """Resample bilateral landmarks into existing UV islands. Preserve asymmetric equipment."""
    from PIL import Image
    from scipy.ndimage import map_coordinates
    texels=np.asarray(atlas).copy()
    source=np.asarray(original)
    rotation=axes(cam['azimuth'],cam['elevation'])
    def visibility(p):
        uv=project(p.reshape(-1,3),cam).reshape(*p.shape[:2],2)
        coords=(uv+np.subtract(cam['pivot'],cam['origin']))*3-.5
        z=map_coordinates(depth,np.moveaxis(coords[...,::-1],-1,0),order=1,mode='nearest')
        return uv,np.abs(z-p@rotation[2])
    for name,grid,_ in rings(model):
        if name not in styles:
            continue
        key,kind=styles[name]
        if key=='eye_L':
            ns=model['vn'][grid]
            side=smooth(ns[...,0],-.28,.21)*smooth(.83-np.einsum("...i,i->...",ns,rotation[2]),.17,.65)
            weight=model['aux'][grid,2]
            model['aux'][grid,2]=np.maximum(weight,side*min(1.,strength))
            continue
        if kind not in ('skin','ear','ridge','skull','cheek','temple','jowl','jaw','muzzle','fold','bone','lip','lid','wing','chin','beard','hair'):
            continue
        x,y,w,h=boxes[name]['rect']
        pos,norm=model['v'][grid],model['vn'][grid]
        # Invert the existing arclength parameterization, including the seam.
        uv=model['aux'][grid,:2]-[x,y]
        s=np.interp(np.arange(w)+.5,np.r_[uv[0,:,0],w],np.arange(grid.shape[1]+1))
        t=np.interp(np.arange(h)+.5,uv[:,0,1],np.arange(grid.shape[0]))
        coords=np.array(np.meshgrid(t,s,indexing='ij'))
        def sample(field):
            data=np.concatenate([field,field[:,:1]],axis=1)
            return np.stack([map_coordinates(a,coords,order=1,mode='nearest')
                             for a in np.moveaxis(data,-1,0)],axis=-1)
        p=sample(pos)
        n=sample(norm)
        other=p.copy()
        other[:,:,0]=-p[:,:,0]-5.4*(1-smooth(p[:,:,2],205,219))
        other[:,:,2]+=1.48*smooth(p[:,:,0],0,6)*smooth(p[:,:,2],211,220)
        st,gap=visibility(other)
        _,own=visibility(p)
        u,v=np.moveaxis(st.astype(int),-1,0)
        opposite_n=n.copy()
        opposite_n[:,:,0]*=-1
        confidence=(1.-smooth(gap,.75,3.25))*smooth(own,.45,2.1)*smooth(p[:,:,0],.3,5.5)
        confidence*=smooth(opposite_n@rotation[2],.12,.53)
        confidence*=((u>=0)&(u<original.width)&(v>=0)&(v<original.height))
        rgba=source[v.clip(0,original.height-1),u.clip(0,original.width-1)].astype(float)
        confidence*=(rgba[:,:,3]>=192)&(rgba[:,:,0]-rgba[:,:,2]<44)
        k=np.clip(strength*confidence,0.,1.)[...,None]
        painted=texels[y:y+h,x:x+w].astype(float)
        if kind in ('skin','cheek','lid','jowl','jaw','chin','temple','ear'):
            # Local contrasts at the lower orbit and the jawline follow the rest normal.
            upper=smooth(n[:,:,2],-.3,.6)
            relief=(.85+upper*.59)*(.95+.39*smooth(np.abs(n[:,:,0]),.32,.85))
            light=smooth(own,.85,2.7)*min(1.,strength)
            painted*=1+(light*(relief-1.))[...,None]
            rgba[:,:,:3]*=1.+(.24*upper)[...,None]
        texels[y:y+h,x:x+w]=np.rint(painted*(1-k)+rgba[:,:,:3]*k).clip(0,255).astype('u1')
        _,dist=visibility(pos)
        edge=smooth(dist,.95,2.95)*(1-smooth(norm@rotation[2],.16,.44))
        blend=model['aux'][grid,2]
        model['aux'][grid,2]=blend+(1-blend)*np.clip(edge*strength,0.,1.)
    return Image.fromarray(texels)

def recover_trim(model, cam, stage, rest, band=(179, 186, 62, 101)):
    """Recover visible equipment slivers, where a coarse triangle crosses an occluding beard."""
    from humanoid_model_render import Scene
    from scipy.ndimage import maximum_filter
    tags=model['group']
    if tags.max()>=255:
        raise ValueError("Need unique 8-bit labels for the local equipment mask")
    marked=model['aux'].copy()
    marked[:,2]=(tags+1)/255.
    from PIL import Image
    probe=Scene(dict(model,aux=marked),Image.new('RGBA',(1,1),'white'),
                *cam['size'],3,context=stage.ctx)
    probe.draw(rest,cam['azimuth'],cam['elevation'],cam['density'],cam['pivot'],clay=2)
    w,h=probe.high.size
    pixels=np.frombuffer(probe.high.read(attachment=0,components=1),dtype='u1').reshape(h,w)[::-1]
    depth=probe.depth()
    rotation=axes(cam['azimuth'],cam['elevation'])
    a,b,c,d=band
    for label in ('Banda','Piel al hombro','Manto puente 0','Torso'):
        ids=np.flatnonzero(model['labels'][tags]==label)
        if not len(ids):
            continue
        uv=project(model['v'][ids],cam)
        x,y=uv.T
        v,u=np.floor((uv+np.subtract(cam['pivot'],cam['origin']))*3).astype(int).T[::-1]
        hit=pixels==(tags[ids[0]]+1)
        # A foreground landmark can obscure a vertex although its incident faces remain visible.
        z=maximum_filter(np.where(hit,depth,-np.inf),size=13,mode='constant',cval=-np.inf)
        delta=abs(z[v.clip(0,h-1),u.clip(0,w-1)]-model['v'][ids]@rotation[2])
        front=model['vn'][ids]@rotation[2]
        valid=(x>=a)&(x<=b)&(y>=c)&(y<=d)&(delta<6)&(front>-.15)
        selected=ids[valid]
        model['aux'][selected,2]=0
        model['shade'][selected]=0
        model['tex'][selected]=uv[valid]

def oblique_texture(model, styles, cam, strength=.86):
    """Prefer the local UV island where the reference pixels are stretched around the head."""
    if not 0.<=strength<=1.:
        raise ValueError('Invalid projection blend')
    n=axes(cam['azimuth'],cam['elevation'])[2]
    for label,grid,_ in rings(model):
        if label not in styles:
            continue
        _,material=styles[label]
        if material not in ('skull','skin','temple','cheek','jowl','jaw','ridge','fold','bone'):
            continue
        dot=model['vn'][grid]@n
        confidence=1-smooth(dot,.22,.64)
        if material not in ('skull','temple','skin'):
            confidence*=.54
        p=model['v'][grid]
        x,y=np.moveaxis(project(p.reshape(-1,3),cam).reshape(*p.shape[:2],2),-1,0)
        confidence*=1.-smooth(x,173,179)*smooth(y,54,65)
        confidence*=1.-.56*smooth(y,31,38)*(1.-smooth(y,53,56))
        confidence*=.42+.58*(1.-smooth(dot,.03,.26))
        current=model['aux'][grid,2]
        model['aux'][grid,2]=np.maximum(current,confidence*strength)


def atlas_samples(stage, rest, cam, source, atlas, styles, boxes):
    """Link visible samples of the facial islands to the source illustration once."""
    from scipy import ndimage
    if atlas.width*atlas.height > (1<<24):
        raise ValueError('Atlas exceeds the index pass')
    raw=stage.draw(rest,cam['azimuth'],cam['elevation'],cam['density'],cam['pivot'],clay=3)
    w,h=stage.high.size
    x,y=np.subtract(cam['pivot'],cam['origin'])
    if (w,h)!=(stage.w*3,stage.h*3):
        raise ValueError('Expected 3x reference samples')
    if x<0 or y<0 or x+source.width>stage.w or y+source.height>stage.h:
        raise ValueError('Source is outside the reference camera')
    raw=raw[y*3:(y+source.height)*3,x*3:(x+source.width)*3]
    texels=raw[:,:,:3].astype(np.int32)@[1,256,65536]
    if int(texels.max())>=atlas.width*atlas.height:
        raise ValueError('Atlas index pass returned invalid coordinates')
    mask=np.zeros((atlas.height,atlas.width),dtype=bool)
    for label in styles:
        a,b,tw,th=boxes[label]['rect']
        mask[b:b+th,a:a+tw]=True
    v,u=np.nonzero(mask.ravel()[texels]&(raw[:,:,3]>18))
    if not len(v):
        raise ValueError('No visible secondary face samples')
    ids,index=np.unique(texels[v,u],return_inverse=True)
    coeff=raw[v,u,3].astype(float)/255.
    # Reduce the influence of the drawing's outer ink at the crown.
    distance=ndimage.distance_transform_edt(np.asarray(source)[:,:,3]>=128)
    coeff[(v//3<35)&(distance[v//3,u//3]<1.5)]*=.20
    return ids,index,v//3,u//3,coeff


def adapt_atlas(samples, original, colors, diff, active):
    ids,index,v,u,coeff=samples
    strength=coeff*active[v,u]
    mass=np.bincount(index,weights=strength,minlength=len(ids))
    error=np.stack([np.bincount(index,weights=d*strength,minlength=len(ids))
                    for d in diff[v,u].T],axis=-1)
    changes=error/np.maximum(mass,.5)[:,None]
    gain=colors[ids]+1.06*changes
    gain=original[ids]+np.clip(gain-original[ids],-38.,35.)*.97
    gain=np.clip(gain,original[ids]*.42-5,original[ids]*1.92+8)
    # The pigment of the leather next to the teeth must remain on its own UV island.
    gain[:,0]=np.minimum(gain[:,0],gain[:,2]+np.maximum(original[ids,0]-original[ids,2]+4.,12.))
    colors[ids]=np.clip(gain,0,255)


def match_crown(model, styles, cam, source, initial):
    """Fit the two crown outlines to the illustration in the reference camera."""
    from scipy.ndimage import gaussian_filter1d
    x0,y0=np.subtract(cam['pivot'],cam['origin'])
    control=np.asarray(initial)[y0:y0+source.height,x0:x0+source.width,3]
    guide=np.asarray(source)[:,:,3]
    y_min,y_max=13,30
    def outline(field):
        rows=field[y_min:y_max]>=128
        if not np.all(rows.any(axis=1)):
            raise ValueError("Crown not visible in calibrated rows")
        return np.array([np.argmax(rows,axis=1),source.width-1-np.argmax(rows[:,::-1],axis=1)])
    errors=outline(guide)-outline(control)
    offsets=gaussian_filter1d(errors.astype(float),1.15,axis=1,mode='nearest')
    offsets=np.clip(offsets,-1.8,1.95)
    right=axes(cam['azimuth'],cam['elevation'])[0]/cam['density']
    selected=np.isin(model['labels'][model['group']],list(styles))
    points=model['v'][selected]
    x,y=project(points,cam).T
    left,right_band=[np.interp(y,np.arange(y_min,y_max)+.5,row) for row in offsets]
    delta=left*(1.-smooth(x,137,151))+right_band*smooth(x,153,165)
    delta*=smooth(y,12,15)*(1-smooth(y,25,30))
    points+=delta[:,None]*right
    model['v'][selected]=points
    model['tex'][selected]=project(points,cam)+[0,source.height]
    for label,grid,_ in rings(model):
        if label in styles:
            model['vn'][grid]=normals(model['v'][grid])
    return dict(rows=[y_min,y_max],left=offsets[0].tolist(),right=offsets[1].tolist())

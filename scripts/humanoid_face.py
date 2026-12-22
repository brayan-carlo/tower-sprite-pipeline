"""Parametric bilateral facial sculpt for fitted ring meshes. All lengths are in cm.
The facial frame is anatomical (+X toward the character's left, -Y forward, +Z up).
"""
from math import pi
import numpy as np
from scipy.interpolate import PchipInterpolator
from humanoid_model import add_part, normals, rings, smooth, validate_mesh, project, axes


def validate_face(spec, model, order):
    if spec['schema']!=1 or spec['bone'] not in order or spec['chin_bone'] not in order:
        raise ValueError('Missing facial binding')
    if (spec['profiles_deg']!=[90,270] or set(spec['landmarks_px'])!={'eye_R','eye_L','mouth'}
            or not all(np.shape(v)==(2,) and np.isfinite(v).all() for v in spec['landmarks_px'].values())
            or any(not np.isfinite(t) or t<=0 for t in spec['limits'].values())):
        raise ValueError('Invalid projection controls')
    names=[v for k,v in spec['mapping'].items() if k!='locks']+spec['mapping']['locks']
    if len(names)!=len(set(names)) or not set(names).issubset(model['labels']):
        raise ValueError('Missing or ambiguous facial pieces')
    if len(spec['mapping']['locks'])<2:
        raise ValueError('Missing beard attachment')
    p=spec['shape']
    if not all(np.isfinite(v).all() for v in p.values()) or not (0<p['eye_radius']<p['eye_spacing']/4
            and p['eye_spacing']<p['jaw_width'] and 0<p['mouth_width']<p['jaw_width']
            and p['chin_height']<p['mouth_center']<p['eye_height']
            and 0<p['mouth_drop']<p['mouth_center']-p['chin_height']):
        raise ValueError('Invalid facial proportions')
    if not np.allclose(spec['look_at'],[0,-1,0]):
        raise ValueError('Calibrate the asset to the frontal anatomical basis')


def ellipse(hw,origin,radii,tilt=0.,slope=0.,bend=0.,fall=0.,power=1.):
    """Elliptical rings with a curved centreline for eyelids, brows and mouth."""
    h,w=hw
    phi=np.arange(w)[None,:]*(2*pi/w)
    t=np.linspace(1.555,-1.555,h)[:,None]
    def curve(v):
        return np.sign(v)*np.abs(v)**power
    a=curve(np.cos(t)*np.sin(phi))
    b=curve(-np.cos(t)*np.cos(phi))
    x=radii[0]*a
    y=radii[1]*b+tilt*x+bend*a*a
    z=radii[2]*curve(np.sin(t))+slope*x-fall*a*a
    return np.stack([x,y,z],-1)+origin


def loft(hw,rows,power=.9):
    h,w=hw
    keys=np.asarray(rows,dtype=float)
    z=np.linspace(keys[0,0],keys[-1,0],h)
    d,rx,ry=PchipInterpolator(-keys[:,0],keys[:,1:],axis=0)(-z).T[:,:,None]
    phi=np.arange(w)[None,:]*(2*pi/w)
    def curve(v):
        return np.sign(v)*np.abs(v)**power
    x=rx*curve(np.sin(phi))
    return np.stack((x,d-ry*curve(np.cos(phi)),z[:,None]+np.zeros_like(x)),axis=-1)


def sculpt_face(base, spec, order, camera):
    validate_face(spec,base,order)
    model={k:v.copy() for k,v in base.items()}
    r={label:(idx,ids) for label,idx,ids in rings(base)}
    specmap=spec['mapping']
    shape=spec['shape']
    head=order.index(spec['bone'])
    styles={}
    beard=order.index(spec['chin_bone'])
    for label in [specmap['beard'], *specmap['locks']]:
        if not np.isin(base['weights'][r[label][0]][:,:,:2], [head,beard]).all():
            raise ValueError('Unexpected beard binding')
    def part(key,style,make,hw=(14,32),name=None):
        label=name or specmap.get(key,'Rostro '+key)
        if label in styles:
            raise ValueError('Duplicate face piece '+label)
        if label in r:
            idx,faces=r[label]
            p=make(idx.shape)
            n=normals(p)
            model['v'][idx]=p
            model['vn'][idx]=n
            # Match the winding of the old solid after reparameterization.
            f=model['tri'][faces[0]]
            a,b,c=model['v'][f]
            if np.dot(np.cross(b-a,c-a),model['vn'][f[0]])<0.:
                model['tri'][faces]=model['tri'][faces,::-1]
        else:
            p=make(hw)
            add_part(model,label,p,np.broadcast_to([head,head,0.],p.shape))
        styles[label]=[key,style]
    def oval(key,style,point,radii,**kw):
        part(key,style,lambda hw:ellipse(hw,point,radii,**kw))
    eye=shape['eye_height']
    d=shape['eye_depth']
    space=shape['eye_spacing']/2
    m=shape['mouth_center']
    jaw=shape['jaw_width']/2
    chin=shape['chin_height']
    width=shape['mouth_width']/2
    drop=shape['mouth_drop']
    def skull(_):
        p=base['v'][r[specmap['skull']][0]].copy()
        x,y,z=p.transpose(2,0,1)
        f=(1.-smooth(y,-52,-34))*np.exp(-((z-eye+1)/10.)**2)
        p[:,:,1]+=3.8*f
        return p
    part('skull','skull',skull)
    part('jaw','jaw',lambda hw:loft(hw,[
        [eye-.45,-47.,7.,3.], [eye-3.3,-49.,jaw-.3,8.],
        [m+6,-50.2,jaw+1,10.5],[m+1,-52.5,jaw+.9,12.7],
        [m-5.2,-52.7,jaw+.72,13.2],[chin+2,-54.,jaw-1.95,10.7],
        [chin,-54.,6.,4.]],.75))
    part('nose','bone',lambda hw:loft(hw,[
        [eye+7,-53.,1.9,2.],[eye+2,-56.,2.8,5.2],[eye-2,-58.,3.3,6.],
        [eye-6,-60.2,4.6,6.5],[eye-7.7,-60.3,4.8,6.85],[eye-9.2,-60.,2.8,4.5]]))
    for sign,side in [(-1,'R'),(1,'L')]:
        x=sign*space
        z=eye-.77*sign
        sl=sign*shape['brow_slope']
        oval('ear_'+side,'ear',[sign*18.9,-41.9,eye+1.],[3.45,4.85,6.75],slope=sign*.34)
        oval('cheek_'+side,'cheek',[x*1.32,-52.,z-5.1],[6.5,4.,4.25],
             slope=sign*.25,tilt=.42*sign,bend=2.1,power=.83)
        oval('socket_'+side,'socket',[x,d+.08,z],[5.95,3.19,3.25],
             tilt=.24*sign,slope=sl*.78,bend=1.85,fall=.5)
        oval('brow_'+side,'ridge',[x,d+2.75,z+4.35],[7.8,3.18,3.15],
             slope=sl,tilt=.31*sign,bend=3.12,fall=.65,power=.78)
        oval('lower_'+side,'lid',[x,d+.67,z-2.55],[6.2,2.75,1.24],
             slope=sl*.72,tilt=.26*sign,bend=2.3,fall=-1.05)
        oval('upper_'+side,'lid_dark',[x,d-1.0,z+1.8],[5.8,1.18,.8],
             slope=sl*.83,tilt=.31*sign,bend=2.,fall=.85)
        radius=shape['eye_radius']
        oval('eye_'+side,'iris',[x,d-2.97,z],[radius,.90,.98*radius],tilt=.38*sign,slope=.11*sign)
        oval('temple_'+side,'temple',[sign*12.1,-48.8,z+5.5],
             [5.5,5.6,5.2],slope=.42*sign,tilt=.48*sign)
        oval('ala_'+side,'wing',[sign*4.1,-62.45,eye-7.46],[2.7,3.5,2.3],slope=.23*sign)
        oval('nostril_'+side,'dark',[sign*3.95,-65.15,eye-8.28],[1.44,1.24,.86],
             slope=.31*sign)
        oval('fold_'+side,'fold',[sign*8.45,-61.4,m+2.8],[2.07,2.1,5.67],
             tilt=.27*sign,slope=-1.44*sign)
        oval('jowl_'+side,'jowl',[sign*11.1,-51.8,m-2.2],
             [4.42,6.7,7.6],tilt=sign*.5,slope=sign*.39,power=.88)
    oval('bridge','ridge',[0,-56.45,eye+5.6],[3.1,5.1,4.8])
    oval('upperlip','muzzle',[0,-61.7,m+2.84],[width+.55,4.55,3.16],bend=3.,fall=drop,power=.85)
    oval('mouth','dark',[0,-64.85,m],[width+.65,2.35,2.1],bend=4.,fall=drop,power=.73)
    oval('lip','lip',[0,-63.85,m-2.48],[width+1,3.32,2.7],bend=3.7,fall=drop*.8,power=.73)
    for i,u in enumerate(np.linspace(-.87,.87,8)):
        # Enamel is inset between both lips. The end teeth are slightly longer.
        oval(f'tooth_{i}','ivory',[u*width,-66.76+3.95*u*u,m+.06-.83*drop*u*u+.105*np.sin(i*6.74)],
             [width*.144,.69,.73-.15*abs(u)],tilt=u*.75,slope=-u*.58,power=.63)
    oval('chin','chin',[0,-62.35,m-7.3],[12.12,5.8,5.45],bend=1.5,power=.77)
    part('beard','beard',lambda hw:loft(hw,[
        [m-2.6,-54.,7.,3.],[m-5.4,-57.,14.,7.],
        [chin+1,-57.5,14.2,10.5],[chin-5,-55.,10.,7.],[chin-10.5,-54.,5.,4.]]))
    locks=specmap['locks']
    for i,(u,label) in enumerate(zip(np.linspace(-1,1,len(locks)),locks)):
        def lock(hw):
            end=chin-12.+9.8*u*u+.62*np.sin(4*i)
            p=loft(hw,[[m-4.8,-61.4,1.75,1.65],[chin+4.,-62.,3.64,4.4],
                       [end+3.,-59.,2.9,3.55],[end,-57.,.43,.68]])
            p[:,:,0]+=u*(10.85-4*smooth(chin-p[:,:,2],0,12.))-.62*np.sin(p[:,:,2]*.47+i)
            p[:,:,1]+=4.25*u*u
            return p
        part('lock_'+str(i),'hair',lock,name=label)
    # A slight offset of the lower face keeps the occluding corner of the jaw
    # behind the near cheek in the original three-quarter view.
    for i,name in enumerate(model['labels']):
        if name not in styles:
            continue
        key,style=styles[name]
        if style in ('lip','muzzle','ivory','dark','jaw','jowl','chin','beard','hair','fold') and not key.startswith('nostril'):
            ids=np.flatnonzero(model['group']==i)
            p=model['v'][ids]
            weight=(1.-smooth(p[:,1],-63.,-43.))*(1.-smooth(p[:,2],m+3.,m+10.))
            p[:,0]+=weight*shape['mouth_offset'][0]
            p[:,1]+=weight*shape['mouth_offset'][1]*(.6+.4*smooth(p[:,2],chin,m-1))
            p[:,2]+=weight*shape['mouth_offset'][2]
            model['v'][ids]=p
    # A continuous high-density facial plane joins brow, temple and cheek.
    # In the orbital recess retain the dark socket behind the skin.
    def mask_surface(hw):
        h,w=hw
        theta=2*pi*np.arange(w)[None,:]/w
        z=np.linspace(eye+16.8,chin+.4,h)[:,None]+np.zeros_like(theta)
        z0=z-eye
        rad=np.interp(z0,[-27,-18,-11,-2,7,13,17],[7.,14.,16.,18.,18.4,16.,10.])
        x=rad*np.sin(theta)
        c=np.cos(theta)
        q=np.abs(x)
        def bell(dx,dz):
            return np.exp(-dx*dx-dz*dz)
        eye_line=z0+.77*np.tanh(x*.4)-shape['brow_slope']*(q-space)
        relief=4.15*bell((q-space)/7.4,(eye_line-4.3)/3.7)
        relief+=1.65*bell(x/2.8,(z0-5)/4.5)
        relief-=2.5*bell((q-space)/4.3,eye_line/1.5)
        relief+=2.55*bell((q-space-2.7)/6.,(eye_line+4.7)/3.)
        relief+=.65*bell((q-space+1.)/5.1,(eye_line+2.2)/.83)
        relief-=.88*bell((q-space-2.)/3.9,(eye_line+2.95)/.58)
        relief-=.83*bell((q-2.5)/.54,(z0-6.1)/3.)
        relief+=1.63*bell((q-11.)/4.,(z0+13.)/5.)
        # Nasolabial crease travels from the nose wing to the corner of the jaw.
        relief-=1.23*bell((q-8.+(z0+11.)*.51)/.9,(z0+11.)/4.6)
        relief+=.71*bell((q-9.5+(z0+11.)*.51)/1.7,(z0+11.)/4.6)
        relief+=4.55*bell(x/3.1,(z0+1.7)/7.)
        relief+=4.52*bell(x/4.25,(z0+6.65)/2.67)
        relief+=.13*np.sin(x*1.6+z*.84)*np.cos(z*2.37)
        front=np.interp(z0,[-27,-21,-16,-11,-5,-1,3,9,13,17],[53,59.7,60.45,61.35,60.1,59.8,59.85,58.6,56.,50.])
        y=-45.-(front-45.+relief)*np.sign(c)*np.abs(c)**.76
        x=x+shape['mouth_offset'][0]*.64*(1.-smooth(z0,-16.,-6.))
        return np.stack((x,y,z),axis=-1)
    part('facial_plane','skin',mask_surface,hw=(128,224))
    # A smooth displacement in rest space also corrects the far brow in profile.
    if spec.get('outline_bands_px'):
        affected=np.isin(model['labels'][model['group']],list(styles))
        bands=np.asarray(spec['outline_bands_px'])
        if not np.isfinite(bands).all() or np.any(np.diff(bands[:,0])<=0):
            raise ValueError('Outline bands must be ordered')
        uv=project(model['v'][affected],camera)
        offset=np.interp(uv[:,1],*bands.T,left=0.,right=0.)
        offset*=smooth(uv[:,0],*spec['outline_span_px'])
        eye_x,eye_y=spec['landmarks_px']['eye_L']
        soft=1.-smooth(np.abs(uv[:,1]-eye_y),2.,6.)
        offset*=1.-.6*soft*(1.-smooth(uv[:,0],eye_x+.5,eye_x+4.5))
        right=axes(camera['azimuth'],camera['elevation'])[0]
        model['v'][affected]+=offset[:,None]*right/camera['density']
    for label,grid,_ in rings(model):
        if label in styles:
            model['vn'][grid]=normals(model['v'][grid])
    validate_mesh(model,len(order))
    return model,styles


def facial_solids(model, styles):
    """Measure each closed component, including its two end caps."""
    volumes={}
    for name,grid,faces in rings(model):
        if name not in styles:
            continue
        pts=model['v'][model['tri'][faces]]-model['v'][grid[0,0]]
        a,b,c=pts.transpose(1,0,2)
        n=np.cross(b-a,c-a)
        volume=float(np.sum(a*n)/6)
        if volume<=0 or np.linalg.norm(n,axis=1).min()<=1e-10:
            raise ValueError('Degenerate or reversed solid '+name)
        volumes[name]=volume
    if set(volumes)!=set(styles):
        raise ValueError('Missing face solids')
    return volumes


def face_landmarks(model,spec):
    labels=list(model['labels'])
    def point(key):
        k=spec['mapping'].get(key,'Rostro '+key)
        v=model['v'][model['group']==labels.index(k)]
        return (v.min(0)+v.max(0))*.5
    teeth=np.stack([point('tooth_3'),point('tooth_4')])
    return dict(eye_R=point('eye_R'),eye_L=point('eye_L'),mouth=teeth.mean(0))


def landmark_check(model,spec,camera):
    projected={}
    for key,p in face_landmarks(model,spec).items():
        target=spec['landmarks_px'][key]
        q=project(p,camera)
        e=float(np.linalg.norm(q-target))
        limit=spec['limits']['mouth_reprojection_px' if key=='mouth' else 'eye_reprojection_px']
        projected[key]=dict(png=target,projected=q.tolist(),error_px=e,within=e<=limit)
    return projected

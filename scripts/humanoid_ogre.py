"""Ogre sculpt in the local rest frame. New surfaces share the existing skeleton."""
import numpy as np
from humanoid_model import add_part, smooth, axes


def sculpt(m, profile, clip):
    labels = m['labels'][m['group']]
    order = list(clip['order'])
    geometry = profile['geometry']
    for shoe in geometry['footprints']:
        side = shoe['side']
        ids = np.isin(labels, [x+' '+side for x in ['Bota','Puntera','Correa',*[f'Dedo del pie {i}' for i in range(4)]]])
        basis = clip['bind'][order.index('foot.'+side)]
        base = m['v'][ids]
        local = (base-basis[:3,3])@basis[:3,:3]
        arc,offset = np.array(shoe['toward']).T
        # Only lateral rest displacement. Keep heel height and the line of flexion.
        d = np.interp(-local[:,1],arc,offset)+(shoe['width']-1)*local[:,0]
        m['v'][ids] += d[:,None]*basis[:3,0]
        # Broader heel patch, same lowest line. Keep the toes and distal pivot.
        heel = np.flatnonzero(labels=='Bota '+side)
        p = m['v'][heel]
        fwd = (p-basis[:3,3])@(-basis[:3,1])
        a = 1.-smooth(fwd,-6.,20.)
        p[:,2] *= 1.-.42*a*(1.-smooth(p[:,2],1.,6.))
        m['v'][heel] = p
        # Shape the upper without sliding its contacts. The side farther from
        # the source camera has a lower, longer vamp in the illustration.
        p = m['v'][ids]
        t = smooth(p[:,2],.2,8.)
        travel = -local[:,1]
        if side=='L':
            p[:,2] *= 1.-.29*t*smooth(travel,1.,24.)
            p += (1.88*(1.-t)*smooth(travel,17.,32.))[:,None]*basis[:3,0]
            p += ((1.-smooth(travel,-3.,9.))*t*2.2)[:,None]*basis[:3,0]
        else:
            p[:,2] *= 1.-.13*t*smooth(travel,1.,21.)
            p += (np.clip(local[:,0]/20,-1.,1.)*(1.8-3.8*t))[:,None]*basis[:3,0]
        # Never move the contact vertices, even laterally. A small roll between
        # keys would otherwise move the edge of the sole through the ground.
        weight = 1.-np.exp(-((local[:,0]/10.)**2+(base[:,2]/4.)**2))
        weight[np.char.startswith(labels[ids],'Dedo del pie')] = 1.
        m['v'][ids] = base+(p-base)*weight[:,None]
    # Fasten the visible studs to the actual band, preserving the PNG projection.
    cam = profile['camera']
    axis = axes(cam['azimuth'],cam['elevation'])[2]
    band = np.flatnonzero(labels=='Banda')
    for k,depth in enumerate((6.,5.4,2.4)):
        ids = np.flatnonzero(labels==f'Pasador {k}')
        m['v'][ids] -= depth*axis
        nearest = band[np.argmin(np.linalg.norm(m['v'][band]-m['v'][ids].mean(0),axis=1))]
        m['weights'][ids] = m['weights'][nearest]
    # Fill the far cheek and mandible around the anatomical centreline.
    for part,delta in [('Mandibula',3.3),('Labio',6.1),('Barba',5.)]:
        ids = np.flatnonzero(labels==part)
        m['v'][ids,0] += delta*smooth(m['v'][ids,0],-8.,5.)
    orb(m,order,'Cuenca lejana',[9.7,-57.2,221.75],[4.75,1.8,2.36])
    orb(m,order,'Iris lejano',[9.64,-58.87,221.95],[.94,.54,.87])
    back = geometry['back']
    sel = np.flatnonzero(labels==back['label'])
    x,y,z = m['v'][sel].T
    across = np.abs(x)/back['half_width']
    height = (z-back['center'])/30.
    shoulder = np.exp(-((across-.45)/.32)**2-((height-.2+.45*across)/.6)**2)
    spine = np.exp(-(across/.095)**2-(height/.94)**4)
    trap = np.exp(-((across-.22)/.21)**2-((height-.72+across*.65)/.56)**2)
    lat = np.exp(-((across-.58-.25*height)/.26)**2-((height+.56)/.47)**2)
    relief = shoulder+trap*.52+lat*.46-spine*.53
    m['v'][sel,1] += back['relief']*smooth(y,7,22)*relief
    mantle(m, order, geometry['mantle'])


def orb(m,order,name,center,radii):
    theta = np.linspace(-1.52,1.52,12)[:,None]
    phi = np.arange(22)[None,:]*(np.pi/11.)
    points = np.stack([np.cos(theta)*np.sin(phi),-np.cos(theta)*np.cos(phi),
                       np.sin(theta)+np.zeros_like(phi)],axis=-1)*radii+center
    b = order.index('head')
    add_part(m,name,points,np.broadcast_to([b,b,0.],points.shape))


def mantle(m, order, spec):
    # A skin over the anatomical left shoulder with overlapping tapered pieces.
    # Centreline follows the scapula in the rest pose. The front hem is existing fur.
    widths = np.array([16,19,21,20,19,18,15,14,13,9,1.])
    centres = np.array([[37,-27,190],[38,-13,201],[36,0,206],[34,11,206],
                        [31,20,202],[29,27,196],[28,28.5,186],[27,28,177],
                        [25,29,167],[23,28,158],[22,26,150]],float)
    def surface(t,u):
        knots = np.arange(len(centres))
        x,y,z = (np.interp(t,knots,a) for a in centres.T)
        width = np.interp(t,knots,widths)
        x = x+u*width+1.45*np.sin(2.6*t+u*4)*smooth(t,2,7)
        y = y-u*width*(.19+.40*smooth(t,1,6)) - u*u*5*smooth(t,1,6)
        z = z-u*width*.4-u*u*6*(1.-smooth(t,3,7))
        return np.stack([x,y,z],axis=-1)
    def section(index,start,stop,u0,span,layer):
        r = np.linspace(0.,1.,28)[:,None]
        phi = np.linspace(0,2*np.pi,24,endpoint=False)[None,:]
        t = start+(stop-start)*r+np.zeros_like(phi)
        taper = (.09+.91*smooth(r,0,.24))*(1.-.975*smooth(r,.53,1))
        u = u0+span*taper*np.sin(phi)+.07*np.sin(index*2.4+r*4.)
        p = surface(t,u)
        direction = np.stack([.4+u*.36, np.clip((t-2.)*.39,-.8,1.),1.-smooth(t,2,6)*.92],axis=-1)
        direction /= np.linalg.norm(direction,axis=-1,keepdims=True)
        bump = layer*(1.-.85*smooth(r,.65,1))+.6*np.sin(2.8*t+u*5)+(2.25 if index else 4.)*taper*np.cos(phi)
        p += bump[...,None]*direction
        a,b = order.index(spec['bone']),order.index(spec['body'])
        w = smooth(t,1,6)*.83+.08
        if start>=4:
            a,b = b, order.index(spec['secondary'])
            w = .06+.18*smooth(t,start,stop)
        add_part(m, f'Manto {index}',p,np.stack([np.full_like(w,a),np.full_like(w,b),w],axis=-1))
    # The upper hide connects the front lappet and back even in strict profile.
    def bridge(index, offset, depth):
        t = np.linspace(0.,1.,30)[:,None]
        phi = np.arange(28)[None,:]*(np.pi/14.)
        knots = [0,.14,.34,.56,.78,1.]
        def line(values):
            return np.interp(t,knots,values)
        x = line([38,38,37,37,38,39])+offset
        y = line([-32,-29,-25,-16,-5,5])
        z = line([173,185,194,201,203,200])
        taper = line([.08,.79,1.,.97,.88,.16])
        normal = (t-.15)*2.35
        a = taper*np.sin(phi)
        b = taper*np.cos(phi)*depth
        p = np.stack([x+12*a,y-b*np.cos(normal),z+b*np.sin(normal)-.28*a*12],axis=-1)
        w = np.broadcast_to([order.index(spec['bone']),order.index(spec['body']),.16],p.shape)
        add_part(m, f'Manto puente {index}',p,w)
    bridge(0,2.,7.)
    section(0,0,10,0,1.,0.)
    for i,row in enumerate([(1,6,-.69,.38,2.5),(1.2,6.6,-.17,.39,3.1),(.4,6.8,.35,.48,3),
                            (1.1,5.8,.72,.27,2.7),(4.,8.8,-.62,.38,2.7),
                            (4.,9.7,-.2,.39,2.8),(4.1,8.7,.29,.35,3.2),(4.2,8.2,.84,.42,2.3),
                            (5.8,10,.15,.32,2.7)]):
        section(i+1,*row)

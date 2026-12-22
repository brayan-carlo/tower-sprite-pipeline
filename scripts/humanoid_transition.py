"""Inertial interruptions of the fitted Guerrero walk and sword cut. Centimetres, 60 Hz.
The event tick belongs to both clips. Keep it once. Root travel here is in world space.
"""
import numpy as np

from humanoid_3d import Body, normalize, smooth, turn
from humanoid_actions import kneel, VARIANTS
from humanoid_guerrero import death_skin


def transpose(x):
    return np.swapaxes(x, -1, -2)


def log_rotation(a):
    """Shortest rotation in radians. Use a diagonal pivot at a half turn."""
    v = .5*np.stack([a[...,2,1]-a[...,1,2], a[...,0,2]-a[...,2,0], a[...,1,0]-a[...,0,1]], -1)
    sine = np.linalg.norm(v, axis=-1)
    cosine = (np.trace(a, axis1=-2, axis2=-1)-1)*.5
    axis = v / np.maximum(sine[...,None],1.e-12)
    flip = (cosine<0) & (sine<1.e-6)
    if np.any(flip):
        h = a[flip]+np.eye(3)
        j = np.argmax(np.diagonal(h,axis1=-2,axis2=-1),axis=-1)
        axis[flip] = normalize(h[np.arange(len(j)),j])
    return axis*np.arctan2(sine,cosine)[...,None]


def exp_rotation(v):
    angle = np.linalg.norm(v,axis=-1)
    u = v / np.maximum(angle[...,None],1.e-12)
    skew = np.cross(u[...,None,:],-np.eye(3))
    return (np.eye(3) + skew*np.sin(angle)[...,None,None]
            + (skew@skew)*(1-np.cos(angle))[...,None,None])


def _rotations(a):
    z = normalize(a[...,2])
    y = normalize(np.cross(z,a[...,0]))
    return np.stack([np.cross(y,z),y,z],-1)


def _down(z,x):
    z = normalize(z)
    y = normalize(np.cross(z,x))
    return np.stack([np.cross(y,z),y,z],-1)


def _phase(action, tick):
    if action == 'walk':
        return tick,False
    lead = 0 if action[0]=='I' else 31
    if tick>=61:
        return lead,True
    return (tick+lead+1)%62,False


class GuerreroTransition:
    """Prepare one reference rig, then solve from any supported integer sample."""
    def __init__(self, rig):
        self.names = tuple(rig)
        bind = np.repeat(np.eye(4)[None],len(rig),axis=0)
        parents = []
        for i,(key,(parent,origin,r,_)) in enumerate(rig.items()):
            bind[i,:3,3] = origin
            bind[i,:3,:3] = r
            parents.append(self.names.index(parent) if parent else -1)
        self.bind = bind
        self.inverse = np.linalg.inv(bind)
        self.parents = np.asarray(parents)
        self.targets = {s:death_skin(kneel(Body(),s,11.6),rig)@bind for s in ('L','R')}
        self.heel, self.ball, self.tip = Body().sole()

    def on_health(self, life, hp, source, travel_cm, action, tick):
        """Consume a Life update once. Give a lethal event priority over damage on this tick."""
        if not np.isfinite(hp):
            raise ValueError('non-finite health')
        if life.dead or hp > 0:
            life.update(hp)
            return None
        # Compute first so an invalid source cannot leave the actor dead without a pose.
        result = self.interrupt(source, travel_cm, action, tick)
        life.update(hp)
        return result

    def interrupt(self, source, travel_cm, action, tick):
        """Return evaluated skin matrices relative to the actor at the trigger and event data."""
        if action not in ('walk', *VARIANTS):
            raise ValueError('expected walk or a supported attack variant')
        n = 62 if action == 'walk' else 127
        if not isinstance(tick,(int,np.integer)) or not 0<=tick<n:
            raise ValueError('invalid trigger tick')
        source = np.asarray(source)
        travel = np.asarray(travel_cm)
        if (source.shape!=(n,len(self.names),4,4) or travel.shape!=(n,)
                or not np.isfinite(source).all() or not np.isfinite(travel).all()):
            raise ValueError('incompatible transforms or travel')
        ix = self.names.index
        phase,planted = _phase(action,tick)
        passing = phase%31
        incoming = not planted and passing>=17
        anchor = 'I' if (phase < 31) != incoming else 'D'
        other = 'D' if anchor=='I' else 'I'
        first = 'R' if other=='D' else 'L'
        landing = 31-passing if incoming else 0
        lag = max(0, landing-3)
        t = np.arange(97+lag,dtype=float)
        q = t - lag*smooth(t,0,24)
        i = np.minimum(q.astype(int),95)
        base = self.targets[first]
        ref = base[i]+(q-i)[:,None,None,None]*(base[i+1]-base[i])
        if lag:
            ref[:,:,:3,:3] = _rotations(ref[:,:,:3,:3])
        # Follow only the committed step. Never evaluate subsequent damage events.
        idx = tick+np.arange(-1,landing+12)
        if action=='walk':
            path = travel[idx%n]+(idx//n)*(140*62/60)
            idx = idx%n
        else:
            idx = np.clip(idx,0,n-1)
            path = travel[idx]
        current = source[idx]@self.bind
        current[:,:,1,3] -= (path-travel[tick])[:,None]
        current[:,:,:3,:3] = _rotations(current[:,:,:3,:3])
        old,now = current[:2]
        if action!='walk' and tick==0:
            old = now.copy()
            old[:,:3,3] -= current[2,:,:3,3]-now[:,:3,3]
            old[:,:3,:3] = now[:,:3,:3]@transpose(current[2,:,:3,:3])@now[:,:3,:3]

        def pitch(A):
            return np.degrees(np.arctan2(A[...,2,1],A[...,2,2]))

        def foot_basis(side,beta):
            return turn(2,4 if side=='I' else -4) @ turn(0,beta)

        # Roll a landing about the heel, then keep the ball fixed. Never average the
        # leading foot with the opposite foot, even when the leading side changes.
        j,k = ix('Pie.'+anchor),ix('Puntera.'+anchor)
        landed = current[1+landing]
        p = pitch(landed[j])
        flat = foot_basis(anchor,0)
        support = landed[k,:3,3].copy()
        if p<0:
            support = landed[j,:3,3]+landed[j,:3,:3]@self.heel + flat@(self.ball-self.heel)
        support[2]=0.
        offset = support-ref[-1,k,:3,3]
        ref[:,:,:3,3] += offset
        out = ref.copy()
        # Pass the initial angular velocities down the articulated hierarchy.
        # Forearm and wrist offsets are parent-relative so the elbow keeps its hinge.
        rel = [ix(a+'.'+s) for a in ('Antebrazo','Mano') for s in ('I','D')]
        root = ix('Cadera')
        rot = ref[:,:,:3,:3].copy()
        pair = np.stack((old[:,:3,:3],now[:,:3,:3]))
        parents = self.parents[rel]
        rot[:,rel] = transpose(rot[:,parents])@rot[:,rel]
        pair[:,rel] = transpose(pair[:,parents])@pair[:,rel]
        duration = np.full(len(self.names),17.)
        decay = np.full(len(self.names),3.)
        for h,name in enumerate(self.names):
            if name.startswith(('Capa.','Faldon')):
                duration[h]=21.+(int(name[-1]) if name.startswith('Capa.') else 0)
            if name.startswith(('Brazo.', 'Antebrazo.', 'Mano.')):
                duration[h] = (29. if planted or tick>=44 and action!='walk' else 22.) + (1 if name.endswith('D') else 0.)
                decay[h] = 3.6
            if name in ('Craneo','Cuello'):
                duration[h]=21.
        delta = pair[1] @ transpose(rot[0])
        spin = log_rotation(pair[1]@transpose(pair[0]))
        elapsed = t[:,None]
        hold = 1-smooth(elapsed,0,duration)
        velocity = (1-np.exp(-elapsed/decay))/(1-np.exp(-1/decay))
        rotations = exp_rotation(spin*(velocity*hold)[...,None])@exp_rotation(log_rotation(delta)*hold[...,None])@rot
        for h in rel:
            rotations[:,h] = rotations[:,self.parents[h]]@rotations[:,h]
        # Cloth trails the change in height. Give the lower panels progressively
        # more room over the floor, especially after a low sword lunge.
        clearance = 5.8 + lag*.43 + max(0.,92-now[root,2,3])*.42
        for j in range(7):
            h = ix('Capa.'+str(j+1))
            flutter = smooth(t,.5+j*.35,10.+j*.25)*(1-smooth(q,22,35))
            rotations[:,h] = turn(0,clearance*(.36+.16*j)*flutter)@rotations[:,h]
        out[:,:,:3,:3] = rotations

        # Brake over the remaining step. Keep the initial vertical load of a crouched attack.
        begin = now[root,:3,3]
        speed = begin-old[root,:3,3]
        hips = out[:,root,:3,3]
        residual = begin-hips[0]
        window = 27+lag
        u = np.clip(t/window,0,1)
        hips[:,:2] += ((1-smooth(u,0,1))[:,None]*residual[:2]
                       + (window*u*(1-u)**2)[:,None]*speed[:2])
        # Scale the descent from the true height. A low lunge must never stand back up.
        until = np.clip((hips[:,2]-base[32,root,2,3])/(base[0,root,2,3]-base[32,root,2,3]),0,1)
        hips[:,2] += residual[2]*until + speed[2]*t*np.exp(-t/4)*(1-smooth(q,12,24))
        loss = (4.8+.64*lag)*smooth(t,0,13)*(1-smooth(q,14,32))
        hips[:,2] -= loss

        fr = ix('Pie.'+other)
        toe = ix('Puntera.'+other)
        for side in ('I','D'):
            foot = ix('Pie.'+side)
            ball = ix('Puntera.'+side)
            ref_pitch = pitch(ref[:,foot])
            if side==anchor:
                duration_roll = max(2,min(8,round(-p/3.0))) if p < -.05 else 0
                b = p*(1-smooth(t,landing,landing+max(1,duration_roll)))
                if p>0:
                    b = p*(1-smooth(q,0,21))
                beta = b + ref_pitch
                toe_beta = np.minimum(beta,0.)
                m = foot_basis(side,beta)
                point = np.tile(support,(len(t),1))
                rolling = beta<0
                point[rolling] += (m[rolling]-flat)@(self.ball-self.heel)
                if incoming:
                    m[:landing] = current[1:1+landing,foot,:3,:3]
                    point[:landing] = current[1:1+landing,ball,:3,3]
                    toe_beta[:landing] = pitch(current[1:1+landing,ball])
            else:
                # Unload before lifting the back foot. Keep horizontal momentum
                # when the trigger lands in the middle of the swing.
                init = now[toe,:3,3]
                flying = init[2]>.12
                release = 0 if flying else landing+2
                arrive = 27+lag
                s = np.clip((t-release)/(arrive-release),0,1)
                moving = smooth(s,0,1)
                drift = (init-old[toe,:3,3]) if flying else np.zeros(3)
                arc = np.sin(np.pi*s)**2
                point = init+(ref[:,ball,:3,3]-init)*moving[:,None]
                point += drift*(t*np.exp(-t/3.4)*(1-moving))[:,None]
                point[:,2] += (3.7 if flying else 5.7)*arc
                b0 = pitch(now[fr])
                b1 = pitch(now[toe])
                beta = b0 + (ref_pitch-b0)*smooth(s,0,.91)
                beta += (pitch(now[fr])-pitch(old[fr]))*t*np.exp(-t/3.)*(1-moving)
                beta += (55.-.64*b0)*arc*(1-.6*s)
                toe_beta = b1*(1-smooth(s,0,.7)) + 14*arc
                m = foot_basis(side,beta)
                point[:,2] = np.maximum(point[:,2], np.maximum(0,7*np.sin(np.radians(toe_beta))))
            out[:,foot,:3,:3] = m
            out[:,foot,:3,3] = point-m@self.ball
            out[:,ball,:3,3] = point
            out[:,ball,:3,:3] = foot_basis(side,toe_beta)
        # Preserve each segment's length. Fit the pelvis to the available reach.
        for side,sign in [('I',1),('D',-1)]:
            ankle = out[:,ix('Pie.'+side),:3,3]
            delta_h = rotations[:,root]@[10.*sign,0.,0.]
            lateral = np.sum((hips[:,:2]+delta_h[:,:2]-ankle[:,:2])**2,axis=1)
            limit = 89.98-1.85*smooth(t,0,10)
            cap = ankle[:,2]+np.sqrt(np.maximum(0,limit**2-lateral))-delta_h[:,2]
            hips[:,2] -= .5*(hips[:,2]-cap+np.hypot(hips[:,2]-cap,.7*smooth(t,0,6)*(1-smooth(q,20,28))))
        low = np.minimum.accumulate(hips[3:32+lag,2])
        hips[3:32+lag,2] = low
        filtered = np.convolve(np.pad(hips[:,2],3,mode='edge'),[.05,.12,.2,.26,.2,.12,.05],mode='valid')
        hips[:,2] += smooth(t,0,5)*(1-smooth(q,16,28))*(filtered-hips[:,2])
        for side,sign in [('I',1),('D',-1)]:
            h,j,k,g = (ix(name+'.'+side) for name in ('Muslo','Pierna','Pie','Rodillera'))
            hip = hips+rotations[:,root]@[10.*sign,0.,0.]
            ankle = out[:,k,:3,3]
            line = normalize(ankle-hip)
            dist = np.linalg.norm(ankle-hip,axis=1)
            if np.any((dist<=2.)|(dist>=90.)):
                raise ValueError('unreachable leg')
            along = (46**2-44**2+dist**2)/(2*dist)
            r = np.sqrt(np.maximum(0,46**2-along**2))
            def pole(a):
                return normalize(a[...,j,:3,3]-a[...,h,:3,3]-
                                 np.sum((a[...,j,:3,3]-a[...,h,:3,3])*normalize(a[...,k,:3,3]-a[...,h,:3,3]),axis=-1,keepdims=True)
                                 *normalize(a[...,k,:3,3]-a[...,h,:3,3]))
            w = smooth(q,0,24)[:,None]
            v = (1-w)*pole(now)+w*pole(ref)
            bend = normalize(v-line*np.sum(line*v,axis=-1,keepdims=True))
            knee = hip+along[:,None]*line+r[:,None]*bend
            out[:,h,:3,3],out[:,j,:3,3],out[:,g,:3,3] = hip,knee,knee
            for key,z in ((h,hip-knee),(j,knee-ankle)):
                out[:,key,:3,:3] = _down(z,rotations[:,key,:,0])
        # Rebuild torso, hands, their attachments and all cape joints from fixed offsets.
        fixed = ('Muslo.', 'Pierna.', 'Rodillera.', 'Pie.', 'Puntera.')
        for h,name in enumerate(self.names):
            if h==root or name.startswith(fixed):
                continue
            parent = self.parents[h]
            offset_local = self.inverse[parent]@self.bind[h]
            out[:,h,:3,3] = out[:,parent,:3,3]+out[:,parent,:3,:3]@offset_local[:3,3]
            if name in ('Espada','Escudo','Capucha','Hombrera.I','Hombrera.D','Bolsa','Esclavina'):
                out[:,h,:3,:3] = out[:,parent,:3,:3]@offset_local[:3,:3]
        result = out @ self.inverse
        result[0] = source[tick]
        return result,dict(action=action,tick=int(tick),lead=anchor,firstKnee=other,
                           supportAt=landing,events={'death':0,'knee_'+other:32+lag,
                           'knee_'+anchor:35+lag,'settled':90+lag}, terminal=True, loop=False,
                           cancelPendingHit=action != 'walk' and tick <= 71)

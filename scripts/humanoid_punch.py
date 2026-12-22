"""Local resisted right cross V1.1 for the fitted ogre. World axes in cm, -Y forward.
The control is the 50 Hz walk. World advance is stored separately from the bones.
"""
import json
import numpy as np
from humanoid_3d import Body, Gait, frame, rotation, euler, turn, leg_chain, smooth, normalize

N = 94
HIT = 43
SHEET_TICKS = (0, 5, 10, 15, 20, 25, 28, 31, 33, 35, 37, 38, 39, 40, 41, 42,
               43, 44, 45, 46, 47, 49, 51, 54, 57, 61, 66, 72, 78, 83, 88, 93)
EVENTS = dict(entry=0, coil=25, plant=31, drive=35, contact=HIT, recoil=47, guard=78, end=N-1)


def curve(t, keys):
    """Cubic Hermite interpolation with flat tangents at reversals and holds."""
    a = np.array(keys, dtype=float)
    x, p = a[:, 0], a[:, 1:]
    h = np.diff(x)
    d = np.diff(p, axis=0)/h[:, None]
    m = np.zeros_like(p)
    ok = d[:-1]*d[1:] > 0
    m[1:-1][ok] = 2*(d[:-1]*d[1:])[ok]/(d[:-1]+d[1:])[ok]
    j = np.clip(np.searchsorted(x,t,side='right')-1,0,len(x)-2)
    u = np.clip((t-x[j])/h[j],0,1)[:,None]
    return (p[j]+(p[j+1]-p[j])*u*u*(3-2*u)
            +h[j,None]*u*(1-u)*((1-u)*m[j]-u*m[j+1]))


def blend(a,b,u):
    return a+(b-a)*u[:,None]


def facing(z):
    """Orient a limb with its local -Z down the shaft. Stable roll near extension."""
    z = normalize(z)
    x = normalize([1.,0.,0.]-z*z[:,0:1])
    return np.stack((x,np.cross(z,x),z),axis=2)


def shoulder_frame(direction):
    # Minimal twist from the hanging rest pose, continuous as the elbow flares.
    z = normalize(-direction)
    k = np.zeros((len(z),3,3))
    k[:,:2,2] = z[:,:2]
    k[:,2,:2] = -z[:,:2]
    return np.eye(3)+k+(k@k)/(1.+z[:,2,None,None])


def open_elbow(arm, fore, hand, limit):
    """Leave space for the closed fist and bracer. Rotate the whole distal
    chain around the hinge so the wrist grip and bone lengths stay fixed.
    """
    a,b=arm[:,:,2],fore[:,:,2]
    axis=normalize(np.cross(b,a))
    angle=np.degrees(np.arccos(np.clip(np.sum(a*b,axis=1),-1.,1.)))
    # Smooth cap in degrees. Leave extension, entry and impact untouched.
    excess=angle-limit
    amount=np.deg2rad(np.where(excess<=-5.,0.,np.where(excess>=5.,excess,(excess+5.)**2/20.)))
    skew=np.cross(axis[:,None,:],np.eye(3)).transpose(0,2,1)
    change=np.eye(3)+np.sin(amount)[:,None,None]*skew+(1.-np.cos(amount))[:,None,None]*(skew@skew)
    return change@fore,change@hand


def impact_offsets(t):
    """Load over the rear foot, then let the lead leg absorb the shot.
    Vectors are world offsets in cm, then changes to absolute Euler angles.
    The hit, planted feet, world advance and exit match the walk adapter.
    """
    hips = curve(t, [
        (22,0,0,0),(30,-4,4,-3.5),(34,-3,3,-4.5),(39,1,.7,-.8),
        (43,0,0,0),(45,1.6,-2,-.8),(48,3.2,-3,-5.1),(51,3.5,-1,-6.4),
        (57,.7,2.8,-2.7),(65,-1.7,2,1.7),(72,0,-.5,0),(78,0,0,0)])
    waist = curve(t, [
        (22,0,0,0),(32,-1.8,1,-5),(39,1,-.5,4),(43,0,0,0),
        (47,3,-2,3),(52,3,0,1),(61,-1.4,0,-3),(74,0,0,0)])
    trunk = curve(t, [
        (24,0,0,0),(32,-3.5,2,-4),(37,-2,1,-5),(41,-1.3,0,-4),
        (43,0,0,0),(45,.7,-1,.3),(48,2.7,-2,-3),(51,2.5,-1,-5),
        (56,-.5,1,-6),(62,-3,1,-3),(68,-1,0,0),(76,0,0,0)])
    return hips, waist, trunk


def solve(walk, profile):
    b, g = Body(**profile['body']), Gait(**profile['gait'])
    if (profile.get('walk_control') != 'ogro-marcha-v1.npz' or
        set(profile['attachments']) != {'barba', 'manto', 'cuero', 'tela.L', 'tela.R'} or
        str(walk['action'])!='walk' or not bool(walk['loop']) or
        float(walk['fps']) != 50 or len(walk['pelvis'])!=62 or
        Body(**json.loads(str(walk['target']))) != b or
        json.loads(str(walk['events'])) != {'heel_L':0,'heel_R':31}):
        raise ValueError('requires the calibrated 62-sample ogre walk at 50 Hz')
    order = list(walk['order'])
    bind = walk['bind']
    t = np.arange(N,dtype=float)
    ix = (np.arange(N)+31)%62
    speed = float(walk['stride'])/62
    stop = np.minimum(t,47)
    advance = speed*(stop-np.maximum(0.,stop-26)**2/42)
    def src(k):
        return walk[k][ix]
    def angles(k,keys,end=19,start=3):
        return rotation(blend(euler(src(k)[:,:3,:3]),curve(t,keys),smooth(t,start,end)))
    def point(m,offset):
        return m[:,:3,3]+m[:,:3,:3]@offset
    def bone(k):
        return bind[order.index(k)]
    def relative(parent,k):
        return np.linalg.inv(bone(parent))@bone(k)
    out = {}
    # Left heel completes the last step. Right heel then turns on a fixed ball.
    h, ball, tip = b.sole()
    for side in ('L','R'):
        suf='.'+side
        end=38 if side=='L' else 32
        u=np.minimum(np.arange(N),end)
        f=src('foot'+suf)[u].copy()
        toes=src('toes'+suf)[u].copy()
        for m in (f,toes):
            m[:,1,3]+=advance-speed*u
        if side=='R':
            pitch=curve(t,[(32,23.7),(35,30),(40,36),(46,39),(51,34),(62,14),(73,0),(93,0)])[:,0]
            yaw=curve(t,[(32,-4),(38,-1),(45,12),(50,13),(64,2),(77,0)])[:,0]
            r=turn(2,yaw)
            active=t>32
            toes[active,:3,:3]=r[active]
            f[active,:3,:3]=(r@turn(0,pitch))[active]
            f[active,:3,3]=(toes[:,:3,3]-f[:,:3,:3]@ball)[active]
        out['foot'+suf]=f
        out['toes'+suf]=toes
        out['heel'+suf]=frame(point(f,h),f[:,:3,:3])
        out['tip'+suf]=frame(point(toes,tip),toes[:,:3,:3])

    # Compression and pelvis drive precede shoulder and elbow extension.
    pelvis=blend(src('pelvis')[:,:3,3],curve(t,[
        (10,-8,0,109),(19,-13,3,107),(26,-15,6,103),(31,-11,4,101),
        (35,-5,0,99.5),(42,8,-10,103),(46,12,-13,101),(50,13,-12,98.5),
        (61,6,-3,102),(73,2,2,105),(82,3,2,104),(93,3,2,104.5)]),smooth(t,5,23))
    pr=angles('pelvis',[(10,1,3,4),(23,2,4,-13),(30,3,3,-17),(35,4,1,-11),
        (42,6,-3,16),(46,7,-4,20),(54,5,-2,12),(69,3,1,-5),(80,2,1,-7),(93,2,1,-6)],20)
    load, waist, trunk = impact_offsets(t)
    pelvis += load
    pr = rotation(euler(pr)+waist)
    offsets={}
    for s,sign in [('L',1),('R',-1)]:
        offsets[s]=pr@[sign*b.hip,0.,0.]
        ankle=out['foot.'+s][:,:3,3]-offsets[s]
        limit=b.shin**2+b.thigh**2+2*b.shin*b.thigh*np.cos(np.radians(g.knee_min))
        cap=ankle[:,2]+np.sqrt(limit-np.sum((pelvis[:,:2]-ankle[:,:2])**2,axis=1))
        loss=pelvis[:,2]-cap
        pelvis[:,2]-=.5*(loss+np.hypot(loss,.68))*smooth(t,3,9)
    out['pelvis']=frame(pelvis,pr)
    diag={}
    for s in ('L','R'):
        parts,diag['knee_'+s]=leg_chain(pelvis+offsets[s],out['foot.'+s],1 if s=='L' else -1,b,g)
        out.update({k+'.'+s:v for k,v in parts.items()})

    lumbar=angles('lumbar',[(8,3,1,-6),(25,5,4,-16),(32,7,3,-15),(44,16,-5,23),
        (48,17,-6,25),(58,10,-3,8),(74,5,0,-9),(93,5,0,-8)])
    lumbar=rotation(euler(lumbar)+.55*waist+.45*trunk)
    out['lumbar']=frame(point(out['pelvis'],[0,0,b.sacrum]),lumbar)
    chest=angles('chest',[(8,8,0,-9),(21,12,2,-23),(29,13,4,-29),(34,14,3,-26),
        (39,18,1,-7),(43,24,-4,20),(46,26,-5,28),(50,24,-5,26),
        (58,16,-2,4),(70,11,1,-13),(79,10,1,-15),(93,11,1,-13)],16)
    chest=rotation(euler(chest)+trunk)
    out['chest']=frame(point(out['lumbar'],[0,0,b.waist]),chest)
    nr=angles('neck',[(10,6,0,0),(25,6,-3,4),(34,5,-3,6),(45,14,0,-3),
        (49,13,1,-4),(61,6,-1,1),(76,5,-1,2),(93,6,-1,2)])
    # Keep the gaze up during loading. The neck yields after the shoulder,
    # then the chin settles before the pelvis finishes rising.
    nr=nr@turn(0,curve(t,[(26,0),(34,1.5),(43,0),(45,-2),(49,4),(53,0),(62,-2),(74,0)])[:,0])
    out['neck']=frame(point(out['chest'],[0,-b.neck_forward,b.chest]),nr)
    hr=angles('head',[(8,2,0,-1),(22,4,0,4),(32,7,1,4),(42,9,-1,-5),
        (46,13,-3,-7),(51,12,-2,-5),(65,5,0,0),(79,4,0,1),(93,5,0,0)])
    hr=hr@turn(0,curve(t,[(24,0),(33,2),(43,0),(45,-3),(49,3),(53,0),(61,-3),(73,0)])[:,0])
    out['head']=frame(point(out['neck'],[0,-b.head_forward,b.neck]),hr)

    for side,sign in [('R',-1),('L',1)]:
        s='.'+side
        right=side=='R'
        cl=angles('clavicle'+s,[
            (6,1,2,-14),(22,4,5,-30),(30,5,7,-37),(35,7,9,-30),
            (39,12,10,-9),(43,17,7,33),(46,18,4,40),(51,14,2,32),
            (61,6,3,-3),(73,5,3,-18),(93,5,3,-15)] if right else [
            (7,1,1,-13),(24,4,1,-32),(30,6,3,-36),(36,8,4,-26),
            (44,12,5,24),(48,12,4,27),(60,5,2,-4),(73,4,1,-17),(93,5,2,-15)],17)
        if right:
            # Leave shoulder rotation for the final two frames of the wind-up.
            # The shoulder then stops leading while the hips are still moving.
            cl=rotation(euler(cl)+curve(t,[
                (25,0,0,0),(34,-2,-2,-4),(38,-1,-1,-6),(41,0,0,-6),
                (42,0,0,-4.7),(43,0,0,0),(44,0,.2,.6),(45,-1,1,-1.5),
                (48,-3,0,-5),(53,-2,-2,-8),(60,1,0,-5),(69,0,0,1),(78,0,0,0)]))
        out['clavicle'+s]=frame(point(out['chest'],[sign*b.sternum,0,b.shoulder_height]),cl)
        shoulder=point(out['clavicle'+s],[sign*b.clavicle,0.,0.])
        # Global directions at the key poses. Rotate about the elbow without
        # ever stretching either shaft. The free hand guards the other flank.
        keys=[
            (5,-.39,.16,-.90, -.28,-.23,-.93, 0),
            (15,-.56,.25,-.79, -.19,-.94,-.25, -23),
            (24,-.72,.37,-.61, -.09,-.94,.31, -36),
            (31,-.78,.32,-.52, .06,-.94,.33, -43),
            (35,-.86,.18,-.46, .11,-.95,.29, -43),
            (38,-.82,-.26,-.5, .24,-.94,.13, -47),
            (41,-.53,-.73,-.44, .40,-.89,-.14, -48),
            (42,-.344,-.84,-.41, .37,-.91,-.24, -48),
            (43,-.15,-.93,-.39, .31,-.905,-.32, -48),
            (44,-.185,-.91,-.415, .306,-.91,-.285, -48),
            (45,-.25,-.89,-.455, .302,-.92,-.235, -48),
            (47,-.336,-.81,-.51, .345,-.91,-.105, -48),
            (49,-.44,-.71,-.56, .43,-.90,.065, -45),
            (53,-.57,-.54,-.62, .39,-.87,.22, -36),
            (61,-.64,-.115,-.74, .27,-.86,.445, -30),
            (68,-.54,.045,-.84, .235,-.84,.475, -30),
            (78,-.46,.04,-.9, .20,-.88,.4, -28),
            (87,-.46,0,-.89, .18,-.91,.34, -26),
            (93,-.47,0,-.89, .18,-.92,.32, -26)] if right else [
            (5,.29,-.1,-.94, .10,-.48,-.87, 2),
            (16,.45,-.39,-.80, -.08,-.94,-.21, 12),
            (25,.42,-.48,-.76, -.32,-.9,.36, 25),
            (32,.40,-.44,-.79, -.37,-.85,.43, 28),
            (39,.55,-.14,-.82, -.10,-.86,.38, 29),
            (46,.6,.28,-.74, .13,-.95,.08, 30),
            (51,.64,.2,-.73, .07,-.93,.26, 28),
            (62,.55,-.22,-.8, -.17,-.92,.31, 27),
            (72,.4,-.32,-.86, -.32,-.84,.44, 24),
            (81,.43,-.33,-.84, -.29,-.9,.37, 24),
            (93,.43,-.32,-.84, -.29,-.9,.38, 24)]
        params=curve(t,keys)
        u=smooth(t,3,17)
        def match(key,rot):
            return rotation(blend(euler(src(key+s)[:,:3,:3]),euler(rot),u))
        arm=match('arm',shoulder_frame(params[:,:3]))
        fore0=facing(-params[:,3:6])@turn(2,params[:,6])
        fore=match('forearm',fore0)
        hand=match('hand',fore0@turn(0,8. if right else 6.))
        if right:
            fore,hand=open_elbow(arm,fore,hand,curve(t,[(30,111.),(52,105.),(67,101.),(93,104.)])[:,0])
        elbow=shoulder-b.arm*arm[:,:,2]
        wrist=elbow-b.forearm*fore[:,:,2]
        out['arm'+s]=frame(shoulder,arm)
        out['forearm'+s]=frame(elbow,fore)
        out['hand'+s]=frame(wrist,hand)
        diag['elbow_'+side]=np.degrees(np.arccos(np.clip(np.sum(arm[:,:,2]*fore[:,:,2],1),-1,1)))
        out['radius'+s]=out['forearm'+s]@np.linalg.inv(src('forearm'+s))@src('radius'+s)
        out['scapula'+s]=out['clavicle'+s]@np.linalg.inv(src('clavicle'+s))@src('scapula'+s)
    for key,parent in profile['attachments'].items():
        sway=curve(t,[(8,0,0),(21,-4,3),(31,5,6),(38,10,-3),(43,8,-13),
            (48,-20,-9),(53,-9,6),(59,8,7),(66,1,-3),(78,-2,-3),(91,0,0)])
        factor={'barba':.59,'manto':1.1,'cuero':1.,'tela.L':.8,'tela.R':.92}[key]
        swing=turn(0,sway[:,0]*factor)@turn(1,sway[:,1]*factor)
        rel=np.linalg.inv(src(parent))@src(key)
        neutral=relative(parent,key)
        target=neutral[:3,:3]@swing
        local_r=rotation(blend(euler(rel[:,:3,:3]),euler(target),smooth(t,9,29)))
        out[key]=out[parent]@frame(rel[:,:3,3],local_r)
    for key in out:
        out[key][:4]=src(key)[:4]
    skin=np.stack([out[key] for key in order],axis=1)@np.linalg.inv(bind)
    return dict(**out,**diag,skin=skin,bind=bind,order=walk['order'],target=walk['target'],
                action='attack',variant='right_cross',loop=False,fps=50.,events=json.dumps(EVENTS),
                travel_cm=advance,entry_walk_tick=31)


def bag_swing(normal_speed, length=1.60, damping=.86, transfer=.22):
    """Stylized suspended target, SI units. Transfer is an artistic calibration.
    Integrate at 500 Hz. Contact drives the first 40 ms, then the bag swings
    independently. Neither the apex nor the return is keyed to the fist.
    """
    if (not np.isfinite([normal_speed, length, damping, transfer]).all() or
            normal_speed <= 0 or length <= 0 or damping < 0 or not 0 < transfer < 1):
        raise ValueError('invalid pendulum parameters')
    theta = np.zeros(N)
    omega = 0.
    impulse = transfer*normal_speed/length
    for i in range(HIT+1, N):
        angle = theta[i-1]
        for j in range(10):
            k = 10*(i-HIT-1)+j
            # Decaying impulse over two frames. Total discrete weight = 1.
            if k < 20:
                omega += impulse*(.82**k)*(.18/(1-.82**20))
            omega -= (9.81/length*np.sin(angle)+damping*omega)/500.
            angle += omega/500.
        theta[i] = angle
    return theta

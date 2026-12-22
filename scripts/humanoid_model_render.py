"""Orthographic mesh renderer. Control uses the original two-chart shader.
V2 reads the second chart from a separate material atlas, in rest space.
"""
import numpy as np
from humanoid_model import axes
import moderngl as gl
from PIL import Image
VS="""#version 330
#ifdef TEMPLE
in vec3 temple0;
out vec3 temple;
#endif
in vec3 pos;
in vec3 normal0;
in vec2 tc;
in vec3 rig;
in float occlusion;
out vec4 alt;
in vec4 patchUv;
uniform mat4 bones[48];
uniform mat3 camera;
uniform vec2 viewport;
uniform vec2 pivot;
uniform float density;
out vec2 st;
out vec3 norm;
out vec3 restn;
out float darkness;
out float dep;
void main() {
    mat4 m=bones[int(rig.x)]*(1.0-rig.z)+bones[int(rig.y)]*rig.z;
    vec3 p=camera*(m*vec4(pos,1.)).xyz;
    vec2 screen=p.xy*vec2(density,-density)+pivot;
    gl_Position=vec4((screen/viewport*2.-1.)*vec2(1.,-1.),-p.z/500.,1.);
#ifdef TEMPLE
    temple=temple0;
#endif
    st=tc;alt=patchUv; norm=mat3(m)*normal0;
    restn=normal0; darkness=occlusion;dep=p.z;
}"""
FS="""#version 330
in vec2 st;
in vec4 alt;
in vec3 norm;
in vec3 restn;
in float darkness;
in float dep;
#ifdef TEMPLE
in vec3 temple;
uniform sampler2D mineral;
uniform vec3 sourceAxis;
layout(location=2) out vec4 control;
layout(location=3) out vec4 coverage;
#endif
uniform sampler2D diffuse;
uniform sampler2D atlas;
uniform int edition;
uniform mat3 camera;
uniform int clay;
layout(location=0) out vec4 rgba;
layout(location=1) out float z;
void main(){
    vec2 wh=vec2(textureSize(diffuse,0));
    vec2 uv=clamp(st/wh,vec2(0.),vec2(1.));
    vec4 ink=texture(diffuse,uv);
    if(ink.a<.25) ink=vec4(.118,.102,.097,1.);
    vec3 n=normalize(norm);
    vec3 v=camera*n;
    vec3 l=normalize(vec3(-.52,-.37,.8));
    float light=dot(n,l);
    float turn=light-dot(normalize(restn),l);
    float edge=clamp(v.z,.0,1.);
    float intensity=(.98+.34*turn+.055*light)*(1.-.19*darkness);
    vec3 second=texture(diffuse,alt.xy/wh).rgb;
    second=(second*.87+vec3(.025,.023,.022))*alt.w*(.89+.31*light);
    if(edition==2){
        vec3 fill=normalize(vec3(.44,.75,.75));
        float base=.92+.26*light+.21*dot(n,fill)+.09*turn;
        second=texture(atlas,alt.xy/vec2(textureSize(atlas,0))).rgb*base;
    }
    ink.rgb=mix(ink.rgb,second,alt.z);
#ifdef TEMPLE
    // A surface may cover much more screen area than in the painted projection.
    // Choose local UV detail continuously. Both coordinates are rigid in rest space.
    float observed=dot(normalize(restn),sourceAxis);
    float fit=max(0.,observed);
    float blend=temple.z*smoothstep(.04+.13*fit,.24+.32*fit,edge-fit);
    // Write both materials and their depth-tested support in one rasterization.
    float risk=step(3.*max(abs(observed),.02),edge)*(1.-alt.z)*temple.z;
    coverage=vec4(float(temple.z>0.),risk,risk*(1.-blend),blend);
    vec3 baseline=ink.rgb*intensity*(.86+.14*smoothstep(.0,.38,edge));
    baseline+=vec3(.035,.03,.02)*smoothstep(.7,1.,light)*smoothstep(.24,.58,ink.r);
    control=vec4(baseline,1.);
    if(blend>0. && clay==0){
        vec2 localUV=(alt.xy+temple.xy)/vec2(textureSize(mineral,0));
        vec3 local=texture(mineral,localUV).rgb;
        vec3 fill=normalize(vec3(.44,.75,.75));
        local*=.92+.26*light+.21*dot(n,fill)+.09*turn;
        ink.rgb=mix(ink.rgb,local,blend);
    }
#endif
    vec3 color=ink.rgb*intensity*(.86+.14*smoothstep(.0,.38,edge));
    color+=vec3(.035,.03,.02)*smoothstep(.7,1.,light)*smoothstep(.24,.58,ink.r);
    if(clay==2) color=vec3(alt.z);
    if(clay==1) color=vec3(.63,.60,.55)*(.48+.46*light+.12*edge);
    rgba=vec4(color,1.);
    // Build-time UV lookup. RGB encodes a texel index and alpha the secondary weight.
    if(clay==3){
        ivec2 size=textureSize(atlas,0);
        ivec2 pick=clamp(ivec2(floor(alt.xy)),ivec2(0),size-1);
        int t=pick.y*size.x+pick.x;
        rgba=vec4(vec3(t&255,(t>>8)&255,(t>>16)&255)/255.,alt.z);
    }
    z=dep;
}"""
Q="""#version 330
in vec2 corner;
out vec2 coord;
void main(){gl_Position=vec4(corner,0.,1.);coord=.5*(corner+1.);}"""
P="""#version 330
in vec2 coord;
uniform sampler2D pigment;
uniform sampler2D heightmap;
uniform int factor;
out vec4 outcolor;
void main(){
    ivec2 origin=ivec2(gl_FragCoord.xy)*factor;
    vec3 rgb=vec3(0.);
    float count=0.;
    float z=-1000.;
    for(int y=0;y<factor;y++)
    for(int x=0;x<factor;x++){
        ivec2 p=origin+ivec2(x,y);
        vec4 a=texelFetch(pigment,p,0);
        rgb+=a.rgb;
        count+=a.a;
        if(a.a>.1) z=max(z,texelFetch(heightmap,p,0).r);
    }
    if(count<.35*float(factor*factor)){outcolor=vec4(0.);return;}
    ivec2 m=origin+ivec2(factor/2);
    int border=0;
    float occ=0.;
    for(int j=0;j<8;j++){
        float a=float(j)*.785398;
        ivec2 d=ivec2(round(vec2(cos(a),sin(a))*float(factor)));
        if(texelFetch(pigment,m+d,0).a<.5)border++;
        for(int k=1;k<=4;k*=2){
            float h=texelFetch(heightmap,m+k*d,0).r-z;
            occ+=smoothstep(2.,11.,h)*(.87+.13*float(k));
        }
    }
    vec3 c=rgb/count*(1.-min(.42,occ*.028));
    c*=border>1?.64:1.;
    outcolor=vec4(c,1.);
}"""
class Scene:
    def __init__(self,a,pic,w=320,h=432,ss=3,atlas=None,context=None):
        self.w=w;self.h=h
        self.ctx=ctx=context or gl.create_standalone_context()
        self.mineral=None
        use_patch='temple' in a
        def variant(code):
            return code.replace('#version 330','#version 330\n#define TEMPLE',1) if use_patch else code
        self.main=p=ctx.program(vertex_shader=variant(VS),fragment_shader=variant(FS))
        v=np.column_stack([a[k]for k in ('v','vn','tex','weights','shade','aux')]).astype('f4')
        fmt='3f 3f 2f 3f 1f 4f'
        attributes=['pos','normal0','tc','rig','occlusion','patchUv']
        if use_patch:
            pixels=a['temple_map']
            if (atlas is None or pixels.dtype!=np.uint8 or pixels.ndim!=3 or pixels.shape[2]!=3
                    or a['temple'].shape!=(len(v),3) or not np.isfinite(a['temple']).all()
                    or np.any((a['temple'][:,2]<0)|(a['temple'][:,2]>1))
                    or a['temple_axis'].shape!=(3,) or not np.isclose(np.linalg.norm(a['temple_axis']),1.)):
                raise ValueError('Invalid temple material')
            v=np.column_stack((v,a['temple'].astype('f4')))
            fmt+=' 3f'
            attributes.append('temple0')
            self.mineral=ctx.texture((pixels.shape[1],pixels.shape[0]),3,pixels.tobytes())
            self.mineral.filter=(gl.NEAREST,gl.NEAREST)
            self.mineral.repeat_x=False
            self.mineral.repeat_y=False
            p['sourceAxis']=tuple(a['temple_axis'])
            p['mineral']=4
        faces=a['tri'].astype('i4')
        if atlas is not None:
            # Split only the vertices on the back UV seams. Preserve geometric topology.
            corner=a['corner_uv']
            rows,cols=np.where((corner!=v[faces,12:14]).any(axis=2))
            split=v[faces[rows,cols]].copy()
            split[:,12:14]=corner[rows,cols]
            faces[rows,cols]=np.arange(len(rows))+len(v)
            v=np.concatenate([v,split])
        self.va=ctx.vertex_array(p,[(ctx.buffer(v.tobytes()),fmt,*attributes)],ctx.buffer(faces.tobytes()))
        self.atlas=None
        self.main['atlas']=3
        self.main['edition']=1 if atlas is None else 2
        if atlas is not None:
            self.atlas=ctx.texture(atlas.size,3,atlas.tobytes())
            self.atlas.filter=(gl.NEAREST,gl.NEAREST)
            self.atlas.repeat_x=False
            self.atlas.repeat_y=False
        self.tex=ctx.texture(pic.size,4,pic.tobytes());self.tex.filter=(gl.NEAREST,gl.NEAREST)
        self.tex.repeat_x=False;self.tex.repeat_y=False
        self.main['diffuse']=0
        self.main['viewport']=(w,h)
        size=(w*ss,h*ss)
        self.color=ctx.texture(size,4)
        self.z=ctx.texture(size,1,dtype='f4')
        targets=[self.color,self.z]
        if use_patch:
            self.control=ctx.texture(size,4)
            targets.extend([self.control,ctx.texture(size,4)])
        self.high=ctx.framebuffer(targets,depth_attachment=ctx.depth_renderbuffer(size))
        self.screen=ctx.framebuffer([ctx.texture((w,h),4)])
        self.post=post=ctx.program(vertex_shader=Q,fragment_shader=P)
        post['pigment']=1;post['heightmap']=2;post['factor']=ss
        self.quad=ctx.simple_vertex_array(post,ctx.buffer(np.array([[-1,-1],[1,-1],[-1,1],[1,1]],dtype='f4').tobytes()),'corner')
    def draw(self,skin,angle,elev,scale,pivot,clay=False,*,paired=False):
        if paired and (clay or self.mineral is None):
            raise ValueError('A paired render requires the temple material and color pass')
        if not 0 < len(skin) <= 48:
            raise ValueError("Renderer accepts one to 48 bones")
        m=np.zeros((48,4,4),dtype='f4');m[:len(skin)]=skin.transpose(0,2,1)
        p=self.main
        p['bones'].write(m.tobytes())
        p['camera'].write(axes(angle,elev).T.astype('f4').tobytes())
        p['density']=scale;p['pivot']=pivot;p['clay']=int(clay)
        self.high.use();self.high.clear();self.tex.use(0)
        self.ctx.enable(gl.DEPTH_TEST)
        if self.atlas is not None:
            self.atlas.use(3)
        if self.mineral is not None:
            self.mineral.use(4)
        self.va.render()

        self.ctx.disable(gl.DEPTH_TEST)
        if clay==3:
            if self.atlas is None:
                raise ValueError('Atlas sample pass requires a secondary atlas')
            return np.frombuffer(self.high.read(attachment=0,components=4),
                                 dtype='u1').reshape(self.high.size[1],self.high.size[0],4)[::-1]
        if clay==2:
            samples=np.frombuffer(self.high.read(attachment=0,components=4),dtype='u1').reshape(-1,4)
            visible=samples[samples[:,3]>0,0]
            if not len(visible):
                raise ValueError('No visible geometry in coverage pass')
            return float(visible.mean()/255.)
        if paired:
            mask=np.frombuffer(self.high.read(attachment=3,components=4),dtype='u1')
            return (self.resolve(self.control),self.resolve(self.color),
                    mask.reshape(self.high.size[1],self.high.size[0],4)[::-1])
        return self.resolve(self.color)

    def resolve(self,texture):
        self.screen.use();self.screen.clear();texture.use(1);self.z.use(2)
        self.quad.render(gl.TRIANGLE_STRIP)
        return Image.frombytes('RGBA',(self.w,self.h),self.screen.read(components=4)).transpose(Image.Transpose.FLIP_TOP_BOTTOM)


    def depth(self):
        w,h = self.high.size
        return np.frombuffer(self.high.read(attachment=1,components=1,dtype='f4'),dtype='f4').reshape(h,w)[::-1].copy()

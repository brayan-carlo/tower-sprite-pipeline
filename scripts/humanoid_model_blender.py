"""Apply fitted charts in a *new* copy of an existing two-UV Blender character.
Launch Blender in background with --disable-autoexec. Arguments after -- are
the model directory, the clip identifier, and a fresh output .blend path.
"""
from pathlib import Path
import json
import sys
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0,str(Path(__file__).resolve().parent))
from humanoid_model import read_npz, digest, save_json


def fingerprint(actor):
    a = actor.animation_data.action
    return [(curve.data_path,curve.array_index,tuple(tuple(pt.co) for pt in curve.keyframe_points))
            for curve in a.fcurves]


def temple_nodes(mat,mesh,model,folder,indices):
    """Reproduce the continuous surface-material transition in the editable Blender copy."""
    layer=model['temple']
    tex=model['temple_map']
    image=bpy.data.images.load(str(folder/'sienes.png'),check_existing=False)
    if list(image.size)!=[tex.shape[1],tex.shape[0]]:
        raise ValueError('Wrong packed mineral dimensions')
    image.name='V2.9 | Grano de la sien'
    image.pack()
    for key,values in (('SienPeso',layer[:,2]),('SienEje',model['vn']@model['temple_axis'])):
        attr=mesh.attributes.new(key,'FLOAT','POINT')
        attr.data.foreach_set('value',np.ascontiguousarray(values,dtype='f4'))
    uv=model['corner_uv'].reshape(-1,2)+layer[indices,:2]
    uv=uv/list(image.size)*[1.,-1.]+[0.,1.]
    mesh.uv_layers.new(name='Sienes').data.foreach_set('uv',uv.astype('f4').ravel())
    tree=mat.node_tree
    primary,=[n for n in tree.nodes if n.type=='MIX_RGB']
    edge,=[link for link in tree.links if link.from_node==primary]
    downstream=edge.to_socket
    def node(kind,x,y,label):
        obj=tree.nodes.new('ShaderNode'+kind)
        obj.label=label
        obj.location=primary.location.x+x,primary.location.y+y
        return obj
    def connect(sock,value):
        if isinstance(value,(int,float)):
            sock.default_value=value
        else:
            tree.links.new(value,sock)
    def op(kind,a,b,x,y):
        shader=node('Math',x,y,kind.lower())
        shader.operation=kind
        connect(shader.inputs[0],a)
        connect(shader.inputs[1],b)
        return shader.outputs[0]
    props=node('Attribute',-1550,-1290,'Dirección de origen')
    props.attribute_name='SienEje'
    fit=op('MAXIMUM',props.outputs['Fac'],0.,-1340,-1290)
    geo=node('NewGeometry',-1550,-850,'Superficie animada')
    dot=node('VectorMath',-1340,-850,'Incidencia visible')
    dot.operation='DOT_PRODUCT'
    connect(dot.inputs[0],geo.outputs['Normal'])
    connect(dot.inputs[1],geo.outputs['Incoming'])
    angle=op('MAXIMUM',dot.outputs['Value'],0.,-1130,-850)
    delta=op('SUBTRACT',angle,fit,-900,-850)
    start=op('ADD',op('MULTIPLY',fit,.13,-1130,-1100),.04,-900,-1100)
    end=op('ADD',op('MULTIPLY',fit,.32,-1130,-1340),.24,-900,-1340)
    ramp=node('MapRange',-666,-850,'Transición continua')
    ramp.interpolation_type='SMOOTHSTEP'
    ramp.clamp=True
    for i,value in enumerate((delta,start,end,0.,1.)):
        connect(ramp.inputs[i],value)
    weight=node('Attribute',-672,-1160,'Máscara de las sienes')
    weight.attribute_name='SienPeso'
    factor=op('MULTIPLY',weight.outputs['Fac'],ramp.outputs[0],-402,-850)
    coords=node('UVMap',-655,-514,'Coordenadas locales')
    coords.uv_map='Sienes'
    surface=node('TexImage',-404,-415,'Grano mineral')
    surface.interpolation='Closest'
    surface.extension='EXTEND'
    surface.image=image
    connect(surface.inputs['Vector'],coords.outputs['UV'])
    blend=node('MixRGB',149,-336,'Corrección de sienes')
    connect(blend.inputs[0],factor)
    connect(blend.inputs[1],primary.outputs[0])
    connect(blend.inputs[2],surface.outputs['Color'])
    tree.links.remove(edge)
    connect(downstream,blend.outputs[0])


def verify_temple(mesh,model):
    if not mesh.uv_layers.get('Sienes'):
        raise ValueError('Missing mineral UV after reopening')
    for key,values in (('SienPeso',model['temple'][:,2]),('SienEje',model['vn']@model['temple_axis'])):
        received=np.empty(len(values),dtype='f4')
        mesh.attributes[key].data.foreach_get('value',received)
        if not np.allclose(values,received,atol=1e-6):
            raise ValueError('Temple material attribute mismatch')
    nodes=mesh.materials[0].node_tree.nodes
    ramp,=[n for n in nodes if n.type=='MAP_RANGE' and n.label=='Transición continua']
    if ramp.interpolation_type!='SMOOTHSTEP' or not ramp.outputs[0].is_linked:
        raise ValueError('Unlinked temple transition')


def replace_mesh(obj, settings, model, folder, order, edition='V2'):
    prior=obj.data
    if not np.array_equal(np.array([g.name for g in obj.vertex_groups]),order):
        raise ValueError('Existing vertex groups must match the action')
    old=read_npz(folder/'actual.npz')
    points=np.empty((len(prior.vertices),3),dtype='f4')
    prior.vertices.foreach_get('co',points.ravel())
    if points.shape!=old['v'].shape or not np.allclose(points*100,old['v'],rtol=0.,atol=.0001):
        raise ValueError('Wrong source mesh')
    mat=prior.materials[0].copy()
    mat.name=edition+' | Original y superficies'
    textures={}
    for node in mat.node_tree.nodes:
        if node.type=='TEX_IMAGE' and node.inputs['Vector'].is_linked:
            source=node.inputs['Vector'].links[0].from_node
            if source.type=='UVMAP':
                textures[source.uv_map]=node
    original=textures[settings['main_uv']].image
    if edition in ('V2.2','V2.3','V2.4','V2.5','V2.6','V2.7','V2.8','V2.9'):
        original=bpy.data.images.load(str(folder/'albedo.png'),check_existing=False)
        original.name=edition+' | Albedo por superficie'
        textures[settings['main_uv']].image=original
    atlas=bpy.data.images.load(str(folder/'materiales.png'),check_existing=False)
    atlas.pack()
    atlas.name=edition+' | Materiales por pieza'
    textures[settings['secondary_uv']].image=atlas
    if not original.packed_file:
        original.pack()
    mesh=bpy.data.meshes.new(edition+' | Malla en reposo')
    mesh.from_pydata((model['v']*.01).tolist(),[],model['tri'].tolist())
    mesh.update()
    obj.vertex_groups.clear()
    obj.data=mesh
    for key in order:
        obj.vertex_groups.new(name=str(key))
    wt=model['weights']
    for i,(a,b,w) in enumerate(wt):
        if a==b or w==0:
            obj.vertex_groups[int(a)].add([i],1.,'REPLACE')
        elif w==1:
            obj.vertex_groups[int(b)].add([i],1.,'REPLACE')
        else:
            obj.vertex_groups[int(a)].add([i],1.-w,'REPLACE')
            obj.vertex_groups[int(b)].add([i],w,'REPLACE')
    mesh.attributes.new(settings['group'],'INT','POINT').data.foreach_set('value',model['group'].astype('i4'))
    ind=np.empty(len(mesh.loops),dtype='i4')
    mesh.loops.foreach_get('vertex_index',ind)
    if not np.array_equal(ind,model['tri'].ravel()):
        raise ValueError('Unexpected Blender loop order')
    for name,uv,size in [(settings['main_uv'],model['tex'][ind],list(original.size)),
                          (settings['secondary_uv'],model['corner_uv'].reshape(-1,2),list(atlas.size))]:
        layer=mesh.uv_layers.new(name=name)
        st=uv/size*[1.,-1.]+[0.,1.]
        layer.data.foreach_set('uv',st.astype('f4').ravel())
    for name,values in [('Mezcla',model['aux'][:,2]),('Tono',model['aux'][:,3]),
                        ('Sombra',1.-.19*model['shade'])]:
        mesh.attributes.new(name,'FLOAT','POINT').data.foreach_set('value',np.ascontiguousarray(values,dtype='f4'))
    if edition=='V2.9':
        temple_nodes(mat,mesh,model,folder,ind)
    mesh.polygons.foreach_set('use_smooth',np.ones(len(mesh.polygons),dtype=bool))
    mesh.materials.append(mat)
    obj['partes_v2']=json.dumps(model['labels'].tolist(),ensure_ascii=False)
    mesh.update()


def meshes_for_pairs(model,profile):
    groups={}
    labels=np.array(model['labels'])
    tri=model['tri']
    settings=profile.get('clearance',{})
    for key,prefix in settings.get('parts',{}).items():
        ids=[i for i,k in enumerate(labels) if k.startswith(tuple(prefix))]
        if not ids:
            raise ValueError('No surface for '+key)
        face=tri[np.isin(model['group'][tri[:,0]],ids)]
        idx,remap=np.unique(face,return_inverse=True)
        groups[key]=(idx,remap.reshape(-1,3).tolist())
    pairs=[(k,n) for k,others in settings.get('pairs',{}).items() for n in others]
    return groups,pairs


def verify(obj,model,clip,profile):
    scene=bpy.context.scene
    if (scene.frame_start!=1 or scene.frame_end!=len(clip['skin']) or
            not np.isclose(scene.render.fps/scene.render.fps_base,float(clip['fps']))):
        raise ValueError('Clock mismatch')
    groups,pairs=meshes_for_pairs(model,profile)
    overlaps={a+' / '+b:[] for a,b in pairs}
    n=len(clip['skin'])*2-1
    floor=[]
    max_error=0.
    check_ids=np.arange(0,len(model['v']),17)
    vertices=np.column_stack((model['v'][check_ids],np.ones(len(check_ids))))
    weights=model['weights'][check_ids]
    for step in range(n):
        scene.frame_set(1+step//2,subframe=.5*(step%2))
        ob=obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        p=np.empty((len(model['v']),3),dtype='f4')
        ob.data.vertices.foreach_get('co',p.ravel())
        p*=100.
        floor.append(float(p[:,2].min()))
        if step%2==0:
            transforms=clip['skin'][step//2]
            def at(k):
                return np.einsum('ijk,ik->ij',transforms[weights[:,k].astype(int),:3],vertices)
            expected=at(0)*(1.-weights[:,2:])+at(1)*weights[:,2:]
            max_error=max(max_error,float(np.linalg.norm(p[check_ids]-expected,axis=1).max()))
        trees={}
        boxes={}
        for key,(idx,_) in groups.items():
            verts=p[idx]
            boxes[key]=(verts.min(0),verts.max(0))
        def tree(k):
            if k not in trees:
                ids,faces=groups[k]
                trees[k]=BVHTree.FromPolygons(p[ids].tolist(),faces,all_triangles=True)
            return trees[k]
        for a,b in pairs:
            if (boxes[a][1]<boxes[b][0]).any() or (boxes[b][1]<boxes[a][0]).any():
                continue
            hits=tree(a).overlap(tree(b))
            if hits:
                overlaps[a+' / '+b].append([1+step*.5,len(hits)])
    return dict(samples=n,frames=len(clip['skin']),bones=len(obj.parent.pose.bones),
                vertices=len(obj.data.vertices),min_z_cm=min(floor),vertex_error_cm=max_error,
                vertices_tested_per_frame=len(check_ids),intersections=overlaps,
                UV=[v.name for v in obj.data.uv_layers],unchanged_action=True)


def main():
    folder,key,target=sys.argv[sys.argv.index('--')+1:]
    folder=Path(folder).resolve()
    target=Path(target).resolve()
    report=target.with_suffix('.json')
    if not bpy.app.background or target.exists() or report.exists() or target.suffix!='.blend':
        raise ValueError('Use background mode and a fresh .blend destination')
    profile=json.loads((folder/'perfil.json').read_text(encoding='utf8'))
    if key not in profile['samples'] or digest(folder/(key+'.npz'))!=profile['inputs'][key][1]:
        raise ValueError('Unknown action or changed control')
    cfg=profile['blender']
    clip=read_npz(folder/(key+'.npz'))
    edition=profile.get('edition','V2')
    if edition not in ('V2','V2.1','V2.2','V2.3','V2.4','V2.5','V2.6','V2.7','V2.8','V2.9'):
        raise ValueError('Unrecognized model edition')
    model=read_npz(folder/(edition.replace('.','').lower()+'.npz'))
    obj=bpy.data.objects[cfg['object']]
    old=fingerprint(obj.parent)
    replace_mesh(obj,cfg,model,folder,clip['order'],edition)
    bpy.context.scene.name=profile['name']+' | '+edition+' | '+key
    bpy.context.scene.frame_set(1)
    target.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(target),compress=True)
    bpy.ops.wm.open_mainfile(filepath=str(target),load_ui=False,use_scripts=False)
    obj=bpy.data.objects[cfg['object']]
    if old!=fingerprint(obj.parent):
        raise ValueError('Action changed')
    images=[n.image for n in obj.data.materials[0].node_tree.nodes if n.type=='TEX_IMAGE']
    if edition=='V2.9':
        verify_temple(obj.data,model)
    if len(images)!=(3 if edition=='V2.9' else 2) or not all(i.packed_file for i in images):
        raise ValueError('Missing packed texture')
    result=verify(obj,model,clip,profile)
    save_json(report,result)
    issues={k:len(v) for k,v in result['intersections'].items() if v}
    print(key,'floor',result['min_z_cm'],'error',result['vertex_error_cm'],'crossings',issues)
    if issues or result['vertex_error_cm']>.01 or result['min_z_cm']<-.01:
        raise ValueError('Inspect the mesh diagnostics')


if __name__=='__main__':
    main()

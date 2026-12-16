"""Disposable GUI: Mirror preview agrees with native Apply and owns no source IDs."""
import os,sys,traceback
from pathlib import Path
from types import SimpleNamespace
import bpy,bmesh
from mathutils import Matrix
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def signature(mesh):
    return ([v.co.copy() for v in mesh.vertices],
            [n.vector.copy() for n in mesh.corner_normals],
            [tuple(e.vertices) for e in mesh.edges],
            [tuple(p.vertices) for p in mesh.polygons],
            [tuple(d.uv) for d in mesh.uv_layers.active.data] if mesh.uv_layers.active else [],
            [tuple((g.group,round(g.weight,5)) for g in v.groups) for v in mesh.vertices],
            [p.material_index for p in mesh.polygons])


def compare(expected,mesh,normal_tolerance=1e-4):
    coords,normals,edges,faces,uv,weights,materials=expected
    assert len(coords)==len(mesh.vertices),(len(coords),len(mesh.vertices))
    assert max((a-v.co).length for a,v in zip(coords,mesh.vertices))<1e-5,'Mirror coordinates differ'
    assert len(normals)==len(mesh.corner_normals)
    assert max((a-n.vector).length for a,n in zip(normals,mesh.corner_normals))<normal_tolerance,'Mirror normals differ'
    assert materials==[p.material_index for p in mesh.polygons]
    assert edges==[tuple(e.vertices) for e in mesh.edges]
    assert faces==[tuple(p.vertices) for p in mesh.polygons]
    actual=[tuple(d.uv) for d in mesh.uv_layers.active.data] if mesh.uv_layers.active else []
    assert len(uv)==len(actual)
    assert weights==[tuple((g.group,round(g.weight,5)) for g in v.groups) for v in mesh.vertices]
    assert all(abs(a-b)<1e-5 for x,y in zip(uv,actual) for a,b in zip(x,y)),'Mirror UVs differ'


def run(source_shear=False, reference_shear=False):
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly
    from modest_bevel.bevel_subdivision import ROLE_LAYER,CAP
    from tests.bevel_fixture import enable_features
    prefs=bpy.context.preferences.addons['modest_bevel'].preferences
    enable_features(prefs)
    ctx=bpy.context
    smooth_group=None
    if globals().get('COMBINED_STACKS'):
        from itertools import permutations
        asset=Path(bpy.utils.system_resource('DATAFILES'))/'assets/nodes/geometry_nodes_essentials.blend'
        with bpy.data.libraries.load(str(asset)) as (data,target):
            target.node_groups=[n for n in data.node_groups if n=='Smooth by Angle']
        smooth_group=target.node_groups[0]
        cases=[(''.join(p),True,(True,False,False),False) for p in permutations('MSN')]
    else:
        cases=(('M',False,(True,False,False),False),
              ('MS',False,(True,True,False),False),('SM',False,(False,True,False),True),
              ('MS',True,(True,False,True),True),('MM',False,(True,True,True),False))
    for order,external,axes,bisect in cases:
        if ctx.object and ctx.object.mode=='EDIT':bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.mesh.primitive_cube_add()
        obj=ctx.object
        # Open half-box with a merge seam and nontrivial UV data.
        bm=bmesh.new();bm.from_mesh(obj.data)
        for v in bm.verts:v.co.x+=1
        bm.normal_update()
        bmesh.ops.delete(bm,geom=[f for f in bm.faces if f.normal.x<-.5],context='FACES_ONLY')
        uv=bm.loops.layers.uv.verify()
        for f in bm.faces:
            for loop in f.loops:loop[uv].uv=(loop.vert.co.x*.3,loop.vert.co.z*.2+.2)
        bm.to_mesh(obj.data);bm.free()
        obj.matrix_world=Matrix.Translation((2,-1,.3))@Matrix.Rotation(.4,4,'Z')@Matrix.Diagonal((1.3,.8,1.1,1))
        if source_shear:
            source_parent=bpy.data.objects.new('Source parent',None);ctx.scene.collection.objects.link(source_parent)
            source_parent.scale=(2,.7,1);obj.parent=source_parent;obj.rotation_euler.z=.6
        obj.vertex_groups.new(name='Side.L');obj.vertex_groups.new(name='Side.R')
        obj.vertex_groups['Side.L'].add([0,1],.6,'REPLACE')
        reference=None
        if external:
            parent=bpy.data.objects.new('Mirror parent',None);ctx.scene.collection.objects.link(parent)
            parent.matrix_world=Matrix.Translation((-.2,.1,.4))@Matrix.Rotation(.3,4,'Y')
            if reference_shear:parent.scale=(2,.7,1)
            reference=bpy.data.objects.new('Mirror reference',None);ctx.scene.collection.objects.link(reference)
            reference.parent=parent;reference.location=(1,.5,-.4);reference.rotation_euler.z=.2
            ctx.view_layer.update()
        for kind in order:
            mod=obj.modifiers.new(kind,{'M':'MIRROR','S':'SUBSURF','N':'NODES'}[kind])
            mod.show_in_editmode=True
            if kind=='S':mod.levels=1
            elif kind=='N':mod.node_group=smooth_group
            else:
                mirror=mod;mirror.use_axis=axes;mirror.use_clip=True;mirror.use_mirror_merge=True
                mirror.use_bisect_axis=tuple(bisect and a for a in axes)
                mirror.use_bisect_flip_axis=(False,True,False)
                mirror.mirror_object=reference
                mirror.use_mirror_u=True;mirror.offset_u=.2;mirror.offset_v=-.1
        before=[(m,m.show_viewport,m.show_in_editmode,m.show_render) for m in obj.modifiers]
        baseline=(len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))
        bpy.ops.object.mode_set(mode='EDIT');ctx.tool_settings.mesh_select_mode=(False,False,True)
        bm=bmesh.from_edit_mesh(obj.data);bm.normal_update()
        for f in bm.faces:f.select_set(f.normal.z>.5)
        bm.select_flush_mode();bmesh.update_edit_mesh(obj.data)
        if order=='M':mirror.show_in_editmode=False
        bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')
        tool=next(iter(poly._sessions.values()))
        tool.shift=.35;tool.inset=.08;tool.segments=3;tool.refresh_shape()
        if order=='M':
            assert tool.subdiv_surface is None
            poly.route_interface(tool,ctx,SimpleNamespace(type='MOUSEMOVE',value='NOTHING',
                mouse_x=tool.region.x+tool.region.width+10,mouse_y=tool.region.y+40))
            mirror.show_in_editmode=True
            poly.route_interface(tool,ctx,SimpleNamespace(type='MOUSEMOVE',value='NOTHING',
                mouse_x=tool.region.x+40,mouse_y=tool.region.y+40))
        assert tool.subdiv_surface is not None,tool.action_hint
        assert not tool.modifier_mask.active and not tool.fallback_preview
        assert [m.type for m in tool.subdivision.obj.modifiers]==[m.type for m in obj.modifiers]
        # Captured native preview data is compared with the actual applied source below.
        def preview():
            with ctx.temp_override(scene=tool.subdivision.scene,view_layer=tool.subdivision.scene.view_layers[0]):
                deps=ctx.evaluated_depsgraph_get();ev=tool.subdivision.obj.evaluated_get(deps)
                mesh=ev.to_mesh(preserve_all_data_layers=True,depsgraph=deps)
                try:
                    assert ROLE_LAYER in mesh.attributes
                    assert any(d.value&CAP for d in mesh.attributes[ROLE_LAYER].data)
                    if not bisect:
                        assert sum(bool(d.value&CAP) for d in mesh.attributes[ROLE_LAYER].data)>=2
                    return signature(mesh)
                finally:ev.to_mesh_clear()
        expected=preview()
        if smooth_group:
            # Native visibility and order changes while the operation stays live.
            smooth=obj.modifiers['N']
            for field in ('show_in_editmode','show_viewport'):
                setattr(smooth,field,False)
                tool.refresh_shape()
                assert not any(m.type=='NODES' for m in tool.subdivision.obj.modifiers)
                setattr(smooth,field,True)
                tool.refresh_shape()
                assert [m.type for m in tool.subdivision.obj.modifiers]==[m.type for m in obj.modifiers]
            obj.modifiers.move(len(obj.modifiers)-1,0)
            tool.refresh_shape()
            assert [m.type for m in tool.subdivision.obj.modifiers]==[m.type for m in obj.modifiers]
            obj.modifiers.move(0,len(obj.modifiers)-1)
            tool.refresh_shape()
            expected=preview()
        # Changes to array options must invalidate the modifier configuration.
        mirror.use_axis=(False,False,True);tool.refresh_shape()
        assert tuple(tool.subdivision.obj.modifiers[len(order)-1 if order=='MM' else order.index('M')].use_axis)==(False,False,True)
        mirror.use_axis=axes;tool.refresh_shape()
        # A reference transform change is rebuilt after ordinary UI handoff too.
        def send(outside):
            x=tool.region.width+10 if outside else 40;y=40
            return tool.modal(ctx,SimpleNamespace(type='MOUSEMOVE',value='NOTHING',
                mouse_x=tool.region.x+x,mouse_y=tool.region.y+y,mouse_region_x=x,mouse_region_y=y,
                ctrl=False,alt=False,shift=False,oskey=False,is_repeat=False,ascii=''))
        send(True)
        assert tool.subdivision.scene is None
        send(False)
        assert tool.subdiv_surface is not None
        # Multiple mirror axes count toward the density guard before evaluation.
        from modest_bevel import bevel_subdivision as evaluation
        maximum=evaluation.MAX_PREVIEW_FACES
        evaluation.MAX_PREVIEW_FACES=1
        try:
            tool.refresh_shape()
            assert tool.fallback_preview and tool.subdivision.scene is None
        finally:
            evaluation.MAX_PREVIEW_FACES=maximum
        tool.refresh_shape()
        assert tool.subdiv_surface is not None and not tool.modifier_mask.active
        if reference:
            reference.location.x+=.25;ctx.view_layer.update();tool.refresh_shape()
            expected=preview()
        poly.before_save(None)
        assert (len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))==baseline
        poly.after_save(None)
        assert tool.subdiv_surface is not None
        tool.finish(ctx,True)
        assert (len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))==baseline
        assert all((m.show_viewport,m.show_in_editmode,m.show_render)==(v,e,r) for m,v,e,r in before)
        obj.update_from_editmode();ctx.view_layer.update()
        deps=ctx.evaluated_depsgraph_get();ev=obj.evaluated_get(deps)
        mesh=ev.to_mesh(preserve_all_data_layers=True,depsgraph=deps)
        try:compare(expected,mesh)
        finally:ev.to_mesh_clear()
    print('COMBINED STACKS PASSED' if smooth_group else 'MIRROR PREVIEW PASSED',flush=True)


def tick():
    try:
        w=bpy.context.window_manager.windows[0];a=next(a for a in w.screen.areas if a.type=='VIEW_3D')
        r=next(r for r in a.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=w,area=a,region=r):run()
        os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
if __name__=='__main__':
    bpy.app.timers.register(tick,first_interval=1)

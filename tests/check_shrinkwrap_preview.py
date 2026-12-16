"""Disposable GUI: native Shrinkwrap modes, target snapshots and safe lifetime."""
import os,sys,traceback
from pathlib import Path
from types import SimpleNamespace
import bpy,bmesh
from mathutils import Matrix
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.check_mirror_preview import signature,compare


def counts():
    return tuple(len(c) for c in (bpy.data.scenes,bpy.data.objects,bpy.data.meshes,bpy.data.actions,bpy.data.shape_keys))


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly,bevel_subdivision as evaluation
    from tests.bevel_fixture import enable_features
    enable_features(bpy.context.preferences.addons['modest_bevel'].preferences)
    ctx=bpy.context
    cases=[('R','NEAREST_SURFACEPOINT',mode,False) for mode in
           ('ON_SURFACE','INSIDE','OUTSIDE','OUTSIDE_SURFACE','ABOVE_SURFACE')]
    cases += [('R','NEAREST_VERTEX','ON_SURFACE',False),('R','TARGET_PROJECT','ON_SURFACE',False),
              ('R','PROJECT','ON_SURFACE',False),('R','PROJECT','ABOVE_SURFACE',True),
              ('MR','NEAREST_SURFACEPOINT','ON_SURFACE',False),('RS','NEAREST_SURFACEPOINT','ON_SURFACE',False),
              ('HRW','NEAREST_SURFACEPOINT','ON_SURFACE',False)]
    for order,method,mode,auxiliary in cases:
        if ctx.object and ctx.object.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.mesh.primitive_cube_add()
        obj=ctx.object
        bm=bmesh.new();bm.from_mesh(obj.data)
        bmesh.ops.subdivide_edges(bm,edges=list(bm.edges),cuts=1,use_grid_fill=True)
        bm.to_mesh(obj.data);bm.free()
        obj.matrix_world=Matrix.Translation((2,-1,.3))@Matrix.Rotation(.4,4,'Z')@Matrix.Diagonal((1.3,.8,1.1,1))
        obj.vertex_groups.new(name='Surface weights')
        obj.vertex_groups['Surface weights'].add(list(range(0,len(obj.data.vertices),2)),.65,'REPLACE')
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=16,radius=1.4)
        target=ctx.object
        target.matrix_world=obj.matrix_world@Matrix.Translation((.15,0,-.1))@Matrix.Rotation(.2,4,'Y')@Matrix.Diagonal((1.1,.9,1.,1))
        for p in target.data.polygons:p.use_smooth=True
        deform=target.modifiers.new('Target deformation','SIMPLE_DEFORM');deform.deform_method='TWIST';deform.angle=.15
        if method=='NEAREST_VERTEX':
            target.shape_key_add(name='Basis');key=target.shape_key_add(name='Target pose')
            for point in key.data:
                if point.co.z>0:point.co.x+=.12
            key.value=.3;key.keyframe_insert(data_path='value',frame=1)
            key.value=.6;key.keyframe_insert(data_path='value',frame=2)
            ctx.scene.frame_set(1)
        alternative=target.copy();alternative.data=target.data.copy();ctx.scene.collection.objects.link(alternative)
        alternative.data.vertices[0].co.z+=.15
        if method=='TARGET_PROJECT':
            tree=bpy.data.node_groups.new('Independent procedural target','GeometryNodeTree')
            tree.interface.new_socket(name='Geometry',in_out='OUTPUT',socket_type='NodeSocketGeometry')
            output=tree.nodes.new('NodeGroupOutput');sphere=tree.nodes.new('GeometryNodeMeshIcoSphere')
            sphere.inputs['Radius'].default_value=1.4;sphere.inputs['Subdivisions'].default_value=2
            tree.links.new(sphere.outputs['Mesh'],output.inputs['Geometry'])
            target.modifiers.new('Procedural target','NODES').node_group=tree
        bpy.ops.object.select_all(action='DESELECT');obj.select_set(True);ctx.view_layer.objects.active=obj
        for code in order:
            mod=obj.modifiers.new(code,{'R':'SHRINKWRAP','M':'MIRROR','S':'SUBSURF','H':'SOLIDIFY','W':'WEIGHTED_NORMAL'}[code])
            mod.show_in_editmode=True
            if code=='R':
                shrink=mod;shrink.target=target;shrink.wrap_method=method;shrink.wrap_mode=mode
                shrink.vertex_group='Surface weights';shrink.invert_vertex_group=auxiliary
                shrink.offset=.04;shrink.project_limit=5
                shrink.use_project_z=method=='PROJECT' and not auxiliary
                shrink.use_positive_direction=shrink.use_negative_direction=True
                if auxiliary:
                    shrink.auxiliary_target=alternative;shrink.cull_face='FRONT';shrink.use_invert_cull=True
                    shrink.subsurf_levels=1
            elif code=='S':mod.levels=1
            elif code=='H':mod.thickness=.12
            elif code=='M':mod.use_axis=(False,True,False)
            else:mod.keep_sharp=True
        ctx.view_layer.update();baseline=counts()
        target_coords=[v.co.copy() for v in target.data.vertices]
        flags=[(m,m.show_viewport,m.show_in_editmode,m.show_render) for m in obj.modifiers]
        bpy.ops.object.mode_set(mode='EDIT');ctx.tool_settings.mesh_select_mode=(False,False,True)
        bm=bmesh.from_edit_mesh(obj.data);bm.normal_update()
        for f in bm.faces:f.smooth=True;f.select_set(f.normal.z>.5)
        bm.select_flush_mode();bmesh.update_edit_mesh(obj.data)
        bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')
        tool=next(iter(poly._sessions.values()));tool.shift=.3;tool.inset=.08;tool.segments=3;tool.refresh_shape()
        assert tool.subdiv_surface is not None,tool.action_hint
        assert not tool.fallback_preview and not tool.modifier_mask.active
        def preview():
            with ctx.temp_override(scene=tool.subdivision.scene,view_layer=tool.subdivision.scene.view_layers[0]):
                deps=ctx.evaluated_depsgraph_get();deps.update();ev=tool.subdivision.obj.evaluated_get(deps)
                mesh=ev.to_mesh(preserve_all_data_layers=True,depsgraph=deps)
                try:return signature(mesh)
                finally:ev.to_mesh_clear()
        expected=preview()
        scratch=next(m for m in tool.subdivision.obj.modifiers if m.type=='SHRINKWRAP')
        scratch.show_viewport=False;tool.subdivision.obj.update_tag(refresh={'DATA'})
        plain=preview()
        scratch.show_viewport=True;tool.subdivision.obj.update_tag(refresh={'DATA'})
        assert max((a-b).length for a,b in zip(expected[0],plain[0]))>1e-4,(method,mode,'No Shrinkwrap effect')
        assert all((v.co-c).length<1e-8 for v,c in zip(target.data.vertices,target_coords))
        def send(key='MOUSEMOVE',value='NOTHING',outside=False,**mods):
            x=tool.region.width+10 if outside else 40;y=40
            event=dict(type=key,value=value,mouse_x=tool.region.x+x,mouse_y=tool.region.y+y,
                mouse_region_x=x,mouse_region_y=y,ctrl=False,alt=False,shift=False,oskey=False,is_repeat=False,ascii='')
            event.update(mods)
            return tool.modal(ctx,SimpleNamespace(**event))
        tool.checkpoint();tool.shift=.45;tool.refresh_shape();tool.checkpoint()
        send('Z','PRESS',ctrl=True);assert abs(tool.shift-.3)<1e-5
        send('Z','PRESS',ctrl=True,shift=True);assert abs(tool.shift-.45)<1e-5
        send(outside=True);assert counts()==baseline
        target.location.y+=.1;target.data.vertices[-1].co.x+=.1
        shrink.target=alternative
        if method=='NEAREST_VERTEX':ctx.scene.frame_set(2)
        ctx.view_layer.update();send()
        assert tool.subdiv_surface is not None
        expected=preview()
        # Blender rejects direct self-target assignment. An indirect source
        # dependency must also get the clean fallback, before target evaluation.
        send(outside=True)
        blocker=alternative.modifiers.new('Source dependency','DATA_TRANSFER');blocker.object=obj
        send();assert tool.fallback_preview
        send(outside=True);alternative.modifiers.remove(blocker);send()
        assert tool.subdiv_surface is not None
        if method=='NEAREST_SURFACEPOINT' and mode=='ON_SURFACE' and order=='R':
            budget=evaluation.MAX_PREVIEW_FACES;evaluation.MAX_PREVIEW_FACES=100
            try:
                tool.refresh_shape()
                assert tool.fallback_preview and 'target' in tool.action_hint.lower()
            finally:evaluation.MAX_PREVIEW_FACES=budget
            tool.refresh_shape();assert tool.subdiv_surface is not None
        if method=='PROJECT' and auxiliary:
            budget=evaluation.MAX_PREVIEW_FACES;evaluation.MAX_PREVIEW_FACES=1000
            old=shrink.subsurf_levels
            try:
                shrink.subsurf_levels=6;tool.refresh_shape()
                assert tool.fallback_preview and 'projection subdivision' in tool.action_hint
            finally:
                evaluation.MAX_PREVIEW_FACES=budget;shrink.subsurf_levels=old
            tool.refresh_shape();assert tool.subdiv_surface is not None
        poly.before_save(None);assert counts()==baseline
        poly.after_save(None)
        tool.finish(ctx,True);assert counts()==baseline
        assert shrink.target==alternative
        assert all((m.show_viewport,m.show_in_editmode,m.show_render)==(v,e,r) for m,v,e,r in flags)
        obj.update_from_editmode();ctx.view_layer.update()
        deps=ctx.evaluated_depsgraph_get();ev=obj.evaluated_get(deps)
        mesh=ev.to_mesh(preserve_all_data_layers=True,depsgraph=deps)
        try:compare(expected,mesh,normal_tolerance=5e-4 if 'W' in order else 1e-4)
        except AssertionError as exc:raise AssertionError((order,method,mode,auxiliary,str(exc))) from exc
        finally:ev.to_mesh_clear()
        if order=='R' and method=='NEAREST_SURFACEPOINT':
            vertices=[v.co.copy() for v in bmesh.from_edit_mesh(obj.data).verts]
            bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')
            tool=next(iter(poly._sessions.values()));tool.shift=.2;tool.refresh_shape()
            tool.finish(ctx,False);assert counts()==baseline
            assert all((v.co-c).length<1e-8 for v,c in zip(bmesh.from_edit_mesh(obj.data).verts,vertices))
    print('SHRINKWRAP PREVIEW PASSED',flush=True)


def tick():
    try:
        w=bpy.context.window_manager.windows[0];a=next(a for a in w.screen.areas if a.type=='VIEW_3D')
        r=next(r for r in a.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=w,area=a,region=r):run()
        os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
bpy.app.timers.register(tick,first_interval=1)

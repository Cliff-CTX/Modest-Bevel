"""Disposable GUI: native Solidify/Array parity, dependency limits and safe lifetime."""
import os,sys,traceback
from pathlib import Path
from types import SimpleNamespace
import bpy,bmesh
from mathutils import Matrix
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.check_mirror_preview import signature,compare


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly,bevel_subdivision as evaluation
    from tests.bevel_fixture import enable_features
    prefs=bpy.context.preferences.addons['modest_bevel'].preferences;enable_features(prefs)
    ctx=bpy.context
    asset=Path(bpy.utils.system_resource('DATAFILES'))/'assets/nodes/geometry_nodes_essentials.blend'
    with bpy.data.libraries.load(str(asset)) as (data,target):
        target.node_groups=[n for n in data.node_groups if n=='Smooth by Angle']
    smooth_group=target.node_groups[0]
    for order,complex_shell,offset in (('H',False,False),('H',True,False),('A',False,False),
              ('A',False,True),('MHSN',False,False),('AHSMN',True,True),('HAM',False,False)):
        if ctx.object and ctx.object.mode=='EDIT':bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.mesh.primitive_cube_add()
        obj=ctx.object
        bm=bmesh.new();bm.from_mesh(obj.data);bm.normal_update()
        bmesh.ops.delete(bm,geom=[f for f in bm.faces if f.normal.z>.5],context='FACES_ONLY')
        uv=bm.loops.layers.uv.verify()
        for f in bm.faces:
            for loop in f.loops:loop[uv].uv=(loop.vert.co.x*.3,loop.vert.co.y*.2)
        bm.to_mesh(obj.data);bm.free()
        obj.matrix_world=Matrix.Translation((2,-1,.3))@Matrix.Rotation(.4,4,'Z')@Matrix.Diagonal((1.3,.8,1.1,1))
        obj.vertex_groups.new(name='Thickness');obj.vertex_groups['Thickness'].add([0,1,2],.4,'REPLACE')
        for index in range(3):obj.data.materials.append(bpy.data.materials.new('Slot '+str(index)))
        ref=None
        if offset:
            ref=bpy.data.objects.new('Array offset',None);ctx.scene.collection.objects.link(ref)
            ref.matrix_world=obj.matrix_world@Matrix.Translation((2.3,.2,0))@Matrix.Rotation(.2,4,'Z')
        for code in order:
            mod=obj.modifiers.new(code,{'H':'SOLIDIFY','A':'ARRAY','M':'MIRROR','S':'SUBSURF','N':'NODES'}[code])
            mod.show_in_editmode=True
            if code=='H':
                mod.solidify_mode='NON_MANIFOLD' if complex_shell else 'EXTRUDE'
                mod.thickness=.12;mod.offset=.3;mod.material_offset=1;mod.material_offset_rim=2
                mod.vertex_group='Thickness';mod.thickness_vertex_group=.3
                mod.use_even_offset=True;mod.use_quality_normals=True
            elif code=='A':
                array=mod;array.count=3;array.use_merge_vertices=True
                array.relative_offset_displace=(1.1,.1,0)
                array.use_constant_offset=True;array.constant_offset_displace=(.2,0,0)
                array.use_object_offset=offset;array.offset_object=ref
                if order=='A' and not offset:
                    array.use_constant_offset=False;array.relative_offset_displace=(1,0,0)
            elif code=='M':mod.use_axis=(False,True,False)
            elif code=='S':mod.levels=1
            else:mod.node_group=smooth_group
        baseline=(len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))
        before=[(m,m.show_viewport,m.show_in_editmode,m.show_render) for m in obj.modifiers]
        bpy.ops.object.mode_set(mode='EDIT');ctx.tool_settings.mesh_select_mode=(False,False,True)
        bm=bmesh.from_edit_mesh(obj.data);bm.normal_update()
        for f in bm.faces:f.select_set(f.normal.x>.5)
        bm.select_flush_mode();bmesh.update_edit_mesh(obj.data)
        bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')
        tool=next(iter(poly._sessions.values()));tool.shift=.3;tool.inset=.08;tool.segments=3;tool.refresh_shape()
        assert tool.subdiv_surface is not None,tool.action_hint
        assert not tool.modifier_mask.active
        def preview():
            with ctx.temp_override(scene=tool.subdivision.scene,view_layer=tool.subdivision.scene.view_layers[0]):
                deps=ctx.evaluated_depsgraph_get();ev=tool.subdivision.obj.evaluated_get(deps)
                mesh=ev.to_mesh(preserve_all_data_layers=True,depsgraph=deps)
                try:return signature(mesh)
                finally:ev.to_mesh_clear()
        def send(outside):
            x=tool.region.width+10 if outside else 40;y=40
            return tool.modal(ctx,SimpleNamespace(type='MOUSEMOVE',value='NOTHING',
                mouse_x=tool.region.x+x,mouse_y=tool.region.y+y,mouse_region_x=x,mouse_region_y=y,
                ctrl=False,alt=False,shift=False,oskey=False,is_repeat=False,ascii=''))
        send(True)
        assert tool.subdivision.scene is None
        if ref:ref.location.x+=.2;ctx.view_layer.update()
        send(False)
        assert tool.subdiv_surface is not None
        if 'A' in order:
            # Fitting modes and cap changes remain live, with bounded evaluation.
            send(True);array.fit_type='FIT_LENGTH';send(False)
            assert tool.subdiv_surface is not None
            send(True);array.fit_type='FIXED_COUNT';send(False)
            assert tool.subdiv_surface is not None
            send(True);array.start_cap=next(o for o in ctx.scene.objects if o.type=='MESH' and o!=obj);send(False)
            assert tool.subdiv_surface is not None
            send(True);array.start_cap=None;send(False)
            assert tool.subdiv_surface is not None
            count=array.count;array.count=100000
            tool.refresh_shape()
            assert tool.fallback_preview and tool.subdivision.scene is None
            array.count=count;tool.refresh_shape()
            assert tool.subdiv_surface is not None
        expected=preview()
        poly.before_save(None)
        assert (len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))==baseline
        poly.after_save(None)
        tool.finish(ctx,True)
        assert (len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))==baseline
        assert all((m.show_viewport,m.show_in_editmode,m.show_render)==(v,e,r) for m,v,e,r in before)
        obj.update_from_editmode();ctx.view_layer.update()
        deps=ctx.evaluated_depsgraph_get();ev=obj.evaluated_get(deps)
        mesh=ev.to_mesh(preserve_all_data_layers=True,depsgraph=deps)
        try:
            try:compare(expected,mesh)
            except AssertionError as exc:
                raise AssertionError((order,complex_shell,offset,str(exc),[(i,tuple(a),tuple(v.co)) for i,(a,v) in enumerate(zip(expected[0],mesh.vertices)) if (a-v.co).length>1e-5][:4])) from exc
        finally:ev.to_mesh_clear()
    print('SOLIDIFY ARRAY PREVIEW PASSED',flush=True)


def tick():
    try:
        w=bpy.context.window_manager.windows[0];a=next(a for a in w.screen.areas if a.type=='VIEW_3D')
        r=next(r for r in a.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=w,area=a,region=r):run()
        os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
bpy.app.timers.register(tick,first_interval=1)

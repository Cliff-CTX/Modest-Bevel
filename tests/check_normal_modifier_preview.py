"""Disposable GUI: native custom-normal preview, target transforms and source preservation."""
import os,sys,traceback
from pathlib import Path
from types import SimpleNamespace
import bpy,bmesh
from mathutils import Matrix
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.check_mirror_preview import signature,compare


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly
    from tests.bevel_fixture import enable_features
    prefs=bpy.context.preferences.addons['modest_bevel'].preferences;enable_features(prefs)
    ctx=bpy.context
    asset=Path(bpy.utils.system_resource('DATAFILES'))/'assets/nodes/geometry_nodes_essentials.blend'
    with bpy.data.libraries.load(str(asset)) as (data,target):
        target.node_groups=[n for n in data.node_groups if n=='Smooth by Angle']
    smooth_group=target.node_groups[0]
    cases=(('W','FACE_AREA',False),('W','CORNER_ANGLE',False),('W','FACE_AREA_WITH_ANGLE',False),
           ('N','RADIAL',False),('N','RADIAL',True),('N','DIRECTIONAL',True),
           ('N','PARALLEL',True),('MWN','DIRECTIONAL',True),('SW','FACE_AREA',False),('HW','FACE_AREA',False),('GW','FACE_AREA',False))
    for order,mode,has_target in cases:
        if ctx.object and ctx.object.mode=='EDIT':bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.mesh.primitive_cube_add()
        obj=ctx.object
        obj.matrix_world=Matrix.Translation((2,-1,.3))@Matrix.Rotation(.4,4,'Z')@Matrix.Diagonal((1.3,.8,1.1,1))
        obj.vertex_groups.new(name='Normals');obj.vertex_groups['Normals'].add([0,1,2],.65,'REPLACE')
        target=None
        if has_target:
            parent=bpy.data.objects.new('Normal target parent',None);ctx.scene.collection.objects.link(parent)
            parent.matrix_world=Matrix.Translation((-.2,.1,.4))@Matrix.Rotation(.3,4,'Y')
            target=bpy.data.objects.new('Normal target',None);ctx.scene.collection.objects.link(target)
            target.parent=parent;target.location=(3,.5,2)
            ctx.view_layer.update()
        for code in order:
            mod=obj.modifiers.new(code,{'W':'WEIGHTED_NORMAL','N':'NORMAL_EDIT','M':'MIRROR','S':'SUBSURF','H':'SOLIDIFY','G':'NODES'}[code])
            mod.show_in_editmode=True
            if code=='W':
                mod.mode=mode if mode in {'FACE_AREA','CORNER_ANGLE','FACE_AREA_WITH_ANGLE'} else 'FACE_AREA'
                mod.weight=65;mod.keep_sharp=True;mod.vertex_group='Normals';mod.use_face_influence=True
            elif code=='N':
                normal=mod;normal.mode='DIRECTIONAL' if mode=='PARALLEL' else mode
                normal.target=target;normal.use_direction_parallel=mode=='PARALLEL'
                normal.offset=(.1,.2,-.1);normal.mix_factor=.65;normal.mix_limit=2.
                normal.vertex_group='Normals';normal.no_polynors_fix=True
            elif code=='S':mod.levels=1
            elif code=='H':mod.thickness=.12;mod.use_quality_normals=True
            elif code=='G':
                mod.node_group=smooth_group
                for socket in smooth_group.interface.items_tree:
                    if socket.item_type=='SOCKET' and socket.in_out=='INPUT' and socket.socket_type=='NodeSocketFloat':
                        getattr(mod.properties.inputs,socket.identifier).value=3.
            else:mod.use_axis=(False,True,False)
        baseline=(len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))
        flags=[(m,m.show_viewport,m.show_in_editmode,m.show_render) for m in obj.modifiers]
        bpy.ops.object.mode_set(mode='EDIT');ctx.tool_settings.mesh_select_mode=(False,False,True)
        bm=bmesh.from_edit_mesh(obj.data);strength=bm.faces.layers.int.new('face_strength')
        for i,f in enumerate(bm.faces):f.smooth=True;f[strength]=i%3;f.select_set(f.normal.z>.5)
        next(iter(bm.edges)).smooth=False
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
        # Prove these cases exercise custom normals rather than an inert modifier.
        scratch=[m for m in tool.subdivision.obj.modifiers if m.type in {'WEIGHTED_NORMAL','NORMAL_EDIT'}]
        for m in scratch:m.show_viewport=False
        tool.subdivision.obj.update_tag(refresh={'DATA'})
        plain=preview()
        for m in scratch:m.show_viewport=True
        tool.subdivision.obj.update_tag(refresh={'DATA'})
        assert len(plain[1])==len(expected[1])
        assert max((a-b).length for a,b in zip(plain[1],expected[1]))>1e-4,(order,mode,'Normal modifier had no effect')
        def send(outside):
            x=tool.region.width+10 if outside else 40;y=40
            return tool.modal(ctx,SimpleNamespace(type='MOUSEMOVE',value='NOTHING',
                mouse_x=tool.region.x+x,mouse_y=tool.region.y+y,mouse_region_x=x,mouse_region_y=y,
                ctrl=False,alt=False,shift=False,oskey=False,is_repeat=False,ascii=''))
        send(True)
        assert tool.subdivision.scene is None
        if target:target.location.y+=.4;ctx.view_layer.update()
        send(False);assert tool.subdiv_surface is not None
        expected=preview()
        poly.before_save(None)
        assert (len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))==baseline
        poly.after_save(None)
        tool.finish(ctx,True)
        assert (len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))==baseline
        assert all((m.show_viewport,m.show_in_editmode,m.show_render)==(v,e,r) for m,v,e,r in flags)
        obj.update_from_editmode();ctx.view_layer.update()
        deps=ctx.evaluated_depsgraph_get();ev=obj.evaluated_get(deps)
        mesh=ev.to_mesh(preserve_all_data_layers=True,depsgraph=deps)
        try:compare(expected,mesh)
        finally:ev.to_mesh_clear()
    print('NORMAL MODIFIER PREVIEW PASSED',flush=True)


def tick():
    try:
        w=bpy.context.window_manager.windows[0];a=next(a for a in w.screen.areas if a.type=='VIEW_3D')
        r=next(r for r in a.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=w,area=a,region=r):run()
        os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
bpy.app.timers.register(tick,first_interval=1)

"""Disposable GUI: Simple Deform modes/axes, groups/origins and native Apply parity."""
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
    cases=[(mode,axis,origin,'D',1.) for mode in ('TWIST','BEND','TAPER','STRETCH')
           for axis in 'XYZ' for origin in (False,True)]
    cases += [(mode,'Z',True,order,-1.) for mode,order in
              (('TWIST','MD'),('BEND','DS'),('TAPER','HD'),('STRETCH','DW'))]
    for mode,axis,external,order,sign in cases:
        bpy.ops.mesh.primitive_cube_add()
        obj=ctx.object
        bm=bmesh.new();bm.from_mesh(obj.data)
        bmesh.ops.subdivide_edges(bm,edges=list(bm.edges),cuts=2,use_grid_fill=True)
        for v in bm.verts:v.co.z*=1.8
        bm.to_mesh(obj.data);bm.free()
        obj.matrix_world=Matrix.Translation((2,-1,.3))@Matrix.Rotation(.4,4,'Z')@Matrix.Diagonal((1.3,.8,1.1,1))
        obj.vertex_groups.new(name='Deformation')
        obj.vertex_groups['Deformation'].add(list(range(0,len(obj.data.vertices),2)),.65,'REPLACE')
        origin=parent=None
        if external:
            parent=bpy.data.objects.new('Deform parent',None);ctx.scene.collection.objects.link(parent)
            parent.matrix_world=Matrix.Translation((.3,.2,-.4))@Matrix.Rotation(.3,4,'Y')
            origin=bpy.data.objects.new('Deform origin',None);ctx.scene.collection.objects.link(origin)
            origin.parent=parent;origin.location=(.2,-.1,.4);origin.rotation_euler.z=.2
            origin.scale=(.9,1.1,1.2);ctx.view_layer.update()
        for code in order:
            mod=obj.modifiers.new(code,{'D':'SIMPLE_DEFORM','M':'MIRROR','S':'SUBSURF','H':'SOLIDIFY','W':'WEIGHTED_NORMAL'}[code])
            mod.show_in_editmode=True
            if code=='D':
                deform=mod;deform.deform_method=mode;deform.deform_axis=axis
                if mode in {'TWIST','BEND'}:deform.angle=sign*.8
                else:deform.factor=sign*.45
                deform.origin=origin;deform.vertex_group='Deformation'
                deform.invert_vertex_group=sign<0
                deform.limits=(.15,.85)
                deform.lock_x=mode in {'TAPER','STRETCH'} and axis!='X'
            elif code=='S':mod.levels=1
            elif code=='H':mod.thickness=.12
            elif code=='M':mod.use_axis=(False,True,False)
            else:mod.keep_sharp=True
        flags=[(m,m.show_viewport,m.show_in_editmode,m.show_render) for m in obj.modifiers]
        baseline=(len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))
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
        scratch=next(m for m in tool.subdivision.obj.modifiers if m.type=='SIMPLE_DEFORM')
        scratch.show_viewport=False;tool.subdivision.obj.update_tag(refresh={'DATA'})
        plain=preview()
        scratch.show_viewport=True;tool.subdivision.obj.update_tag(refresh={'DATA'})
        assert len(plain[0])==len(expected[0])
        assert max((a-b).length for a,b in zip(plain[0],expected[0]))>1e-4,(mode,axis,external,'Deformer had no effect')
        def send(key='MOUSEMOVE',value='NOTHING',outside=False,**mods):
            x=tool.region.width+10 if outside else 40;y=40
            data=dict(type=key,value=value,mouse_x=tool.region.x+x,mouse_y=tool.region.y+y,
                mouse_region_x=x,mouse_region_y=y,ctrl=False,alt=False,shift=False,oskey=False,is_repeat=False,ascii='')
            data.update(mods)
            return tool.modal(ctx,SimpleNamespace(**data))
        # Interactive Undo still edits the source; preview continues filtering it.
        tool.checkpoint();tool.shift=.45;tool.refresh_shape();tool.checkpoint()
        send('Z','PRESS',ctrl=True)
        assert abs(tool.shift-.3)<1e-5 and tool.subdiv_surface is not None
        send('Z','PRESS',ctrl=True,shift=True)
        assert abs(tool.shift-.45)<1e-5 and tool.subdiv_surface is not None
        send(outside=True)
        assert tool.subdivision.scene is None
        if origin:origin.location.y+=.2;ctx.view_layer.update()
        send();assert tool.subdiv_surface is not None
        expected=preview()
        # Limits and axis arrays must be snapshotted, not kept as mutable RNA views.
        deform.limits=(.2,.75);tool.refresh_shape()
        clone=next(m for m in tool.subdivision.obj.modifiers if m.type=='SIMPLE_DEFORM')
        assert abs(clone.limits[0]-.2)<1e-5
        deform.limits=(.15,.85);tool.refresh_shape()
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
        except AssertionError as exc:raise AssertionError((mode,axis,external,order,str(exc))) from exc
        finally:ev.to_mesh_clear()
        bpy.ops.object.mode_set(mode='OBJECT')
        data=obj.data;bpy.data.objects.remove(obj,do_unlink=True);bpy.data.meshes.remove(data)
        if origin:bpy.data.objects.remove(origin,do_unlink=True)
        if parent:bpy.data.objects.remove(parent,do_unlink=True)
    print('SIMPLE DEFORM PREVIEW PASSED: 28 mode/axis/origin/stack cases',flush=True)


def tick():
    try:
        w=bpy.context.window_manager.windows[0];a=next(a for a in w.screen.areas if a.type=='VIEW_3D')
        r=next(r for r in a.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=w,area=a,region=r):run()
        os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
bpy.app.timers.register(tick,first_interval=1)

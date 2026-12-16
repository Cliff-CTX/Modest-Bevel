"""Disposable GUI: fitted Array and cap dependencies match native Apply."""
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
    enable_features(bpy.context.preferences.addons['modest_bevel'].preferences)
    ctx=bpy.context
    for fit,curve_kind,caps,order,object_offset in (
        ('FIT_LENGTH',None,False,'A',False),('FIT_LENGTH',None,True,'SA',True),
        ('FIT_CURVE','POLY',False,'A',False),('FIT_CURVE','BEZIER',True,'AS',False),
        ('FIXED_COUNT',None,True,'A',True),('FIT_LENGTH',None,True,'AA',False)):
        if ctx.object and ctx.object.mode=='EDIT':bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.mesh.primitive_cube_add();obj=ctx.object
        obj.matrix_world=Matrix.Translation((2,-1,.3))@Matrix.Rotation(.4,4,'Z')@Matrix.Diagonal((1.3,.8,1.1,1))
        obj.vertex_groups.new(name='Weights');obj.vertex_groups['Weights'].add([0,1,2],.6,'REPLACE')
        for i in range(3):obj.data.materials.append(bpy.data.materials.new('Slot '+str(i)))
        uv=obj.data.uv_layers.active
        curve=None
        if curve_kind:
            data=bpy.data.curves.new('Fit path','CURVE');data.dimensions='3D'
            spline=data.splines.new(curve_kind)
            if curve_kind=='POLY':
                spline.points.add(2)
                for p,co in zip(spline.points,((0,0,0,1),(4,1,0,1),(7,0,1,1))):p.co=co
            else:
                spline.bezier_points.add(2)
                for p,co in zip(spline.bezier_points,((0,0,0),(4,2,0),(7,0,1))):
                    p.co=co;p.handle_left_type=p.handle_right_type='AUTO'
            curve=bpy.data.objects.new('Fit path',data);ctx.scene.collection.objects.link(curve)
            curve.scale=(1.2,.9,1.1)
        alternative_curve=None
        if curve:
            alternative_curve=curve.copy();alternative_curve.data=curve.data.copy()
            ctx.scene.collection.objects.link(alternative_curve)
            spline=alternative_curve.data.splines[0]
            (spline.points[-1] if curve_kind=='POLY' else spline.bezier_points[-1]).co.x+=1.
        unsupported_curve=None
        if curve:
            data=bpy.data.curves.new('Unsupported NURBS fit path','CURVE')
            spline=data.splines.new('NURBS');spline.points.add(2)
            for point,co in zip(spline.points,((0,0,0,1),(3,1,0,1),(6,0,0,1))):point.co=co
            unsupported_curve=bpy.data.objects.new('Unsupported fit path',data)
            ctx.scene.collection.objects.link(unsupported_curve)
        cap=None
        alternative_cap=None
        if caps:
            bpy.ops.mesh.primitive_cube_add(size=.5);cap=ctx.object
            cap.vertex_groups.new(name='Weights');cap.vertex_groups['Weights'].add([0,2,4],.4,'REPLACE')
            cap.data.polygons[0].material_index=1
            bevel=cap.modifiers.new('Cap bevel','BEVEL');bevel.width=.05;bevel.segments=2
            # Cap object transforms are deliberately unrelated to the Array source.
            cap.location=(8,2,1);cap.rotation_euler.z=.4
            alternative_cap=cap.copy();alternative_cap.data=cap.data.copy()
            ctx.scene.collection.objects.link(alternative_cap)
            alternative_cap.data.vertices[2].co.z+=.2
        offset=None
        if object_offset:
            offset=bpy.data.objects.new('Offset',None);ctx.scene.collection.objects.link(offset)
            offset.matrix_world=obj.matrix_world@Matrix.Translation((.3,.2,0))@Matrix.Rotation(.15,4,'Z')
        bpy.ops.object.select_all(action='DESELECT');obj.select_set(True);ctx.view_layer.objects.active=obj
        for i,kind in enumerate(order):
            mod=obj.modifiers.new(str(i),'ARRAY' if kind=='A' else 'SUBSURF');mod.show_in_editmode=True
            if kind=='S':mod.levels=1
            else:
                array=mod;array.fit_type=fit;array.fit_length=7.;array.count=3;array.curve=curve
                array.relative_offset_displace=(1.1,0,0);array.use_constant_offset=True
                array.constant_offset_displace=(.2,.1,0);array.use_object_offset=object_offset;array.offset_object=offset
                array.use_merge_vertices=True;array.start_cap=cap;array.end_cap=cap
        ctx.view_layer.update()
        flags=[(m,m.show_viewport,m.show_in_editmode,m.show_render) for m in obj.modifiers]
        baseline=(len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes),len(bpy.data.curves))
        bpy.ops.object.mode_set(mode='EDIT');ctx.tool_settings.mesh_select_mode=(False,False,True)
        bm=bmesh.from_edit_mesh(obj.data);bm.normal_update()
        for f in bm.faces:f.smooth=True;f.select_set(f.normal.z>.5)
        bm.select_flush_mode();bmesh.update_edit_mesh(obj.data)
        bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')
        tool=next(iter(poly._sessions.values()));tool.shift=.3;tool.inset=.08;tool.segments=3;tool.refresh_shape()
        assert tool.subdiv_surface is not None,tool.action_hint
        assert not tool.fallback_preview
        def preview():
            with ctx.temp_override(scene=tool.subdivision.scene,view_layer=tool.subdivision.scene.view_layers[0]):
                deps=ctx.evaluated_depsgraph_get();deps.update();ev=tool.subdivision.obj.evaluated_get(deps)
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
        if curve:
            spline=curve.data.splines[0]
            point=spline.points[-1] if curve_kind=='POLY' else spline.bezier_points[-1]
            point.co.x+=1.2
        if cap:
            cap.data.vertices[0].co.z+=.15
            array.end_cap=alternative_cap
        if alternative_curve:array.curve=alternative_curve
        ctx.view_layer.update();send(False)
        assert tool.subdiv_surface is not None
        if unsupported_curve:
            send(True);current=array.curve;array.curve=unsupported_curve;send(False)
            assert tool.fallback_preview and 'NURBS' in tool.action_hint
            send(True);array.curve=current;send(False)
            assert tool.subdiv_surface is not None
        expected=preview()
        # Huge fitted counts must be rejected before native allocation.
        original_fit,original_length=array.fit_type,array.fit_length
        array.fit_type='FIT_LENGTH';array.fit_length=1e8;tool.refresh_shape()
        assert tool.fallback_preview and tool.subdivision.scene is None
        array.fit_type=original_fit;array.fit_length=original_length;tool.refresh_shape()
        assert tool.subdiv_surface is not None
        poly.before_save(None)
        assert (len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes),len(bpy.data.curves))==baseline
        poly.after_save(None)
        tool.finish(ctx,True)
        assert (len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes),len(bpy.data.curves))==baseline
        assert all((m.show_viewport,m.show_in_editmode,m.show_render)==(v,e,r) for m,v,e,r in flags)
        obj.update_from_editmode();ctx.view_layer.update()
        deps=ctx.evaluated_depsgraph_get();ev=obj.evaluated_get(deps)
        mesh=ev.to_mesh(preserve_all_data_layers=True,depsgraph=deps)
        try:compare(expected,mesh)
        except AssertionError as exc:raise AssertionError((fit,curve_kind,caps,order,str(exc))) from exc
        finally:ev.to_mesh_clear()
    print('ARRAY FIT/CAPS PREVIEW PASSED',flush=True)


def tick():
    try:
        w=bpy.context.window_manager.windows[0];a=next(a for a in w.screen.areas if a.type=='VIEW_3D')
        r=next(r for r in a.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=w,area=a,region=r):run()
        os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
bpy.app.timers.register(tick,first_interval=1)

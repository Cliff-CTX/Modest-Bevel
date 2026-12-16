"""Disposable GUI: Lattice preview/native Apply, weights, cage edits and owned-ID lifetime."""
import os,sys,traceback
from pathlib import Path
from types import SimpleNamespace
import bpy,bmesh
from mathutils import Matrix
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.check_mirror_preview import signature,compare


def counts():
    return tuple(len(c) for c in (bpy.data.scenes,bpy.data.objects,bpy.data.meshes,bpy.data.lattices,bpy.data.shape_keys,bpy.data.actions))


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly
    from tests.bevel_fixture import enable_features
    enable_features(bpy.context.preferences.addons['modest_bevel'].preferences)
    ctx=bpy.context
    for order,interpolation,invert,shape,shear in (('L','KEY_LINEAR',False,False,True),
              ('L','KEY_CARDINAL',True,False,True),('L','KEY_BSPLINE',False,True,True),
              ('ML','KEY_BSPLINE',False,False,True),('LS','KEY_LINEAR',False,False,True),
              ('HLW','KEY_BSPLINE',True,False,True),('HLW','KEY_BSPLINE',True,False,False)):
        if ctx.object and ctx.object.mode=='EDIT':bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.mesh.primitive_cube_add()
        obj=ctx.object
        bm=bmesh.new();bm.from_mesh(obj.data)
        bmesh.ops.subdivide_edges(bm,edges=list(bm.edges),cuts=2,use_grid_fill=True)
        for v in bm.verts:v.co.z*=1.6
        bm.to_mesh(obj.data);bm.free()
        obj.matrix_world=Matrix.Translation((2,-1,.3))@Matrix.Rotation(.4,4,'Z')@Matrix.Diagonal((1.3,.8,1.1,1))
        obj.vertex_groups.new(name='Cage influence')
        obj.vertex_groups['Cage influence'].add(list(range(0,len(obj.data.vertices),2)),.65,'REPLACE')
        data=bpy.data.lattices.new('User cage')
        data.points_u=data.points_v=data.points_w=3
        data.interpolation_type_u=data.interpolation_type_v=data.interpolation_type_w=interpolation
        cage=bpy.data.objects.new('User cage',data);ctx.scene.collection.objects.link(cage)
        parent=bpy.data.objects.new('Cage parent',None);ctx.scene.collection.objects.link(parent)
        parent.matrix_world=Matrix.Translation((-.2,.1,.4))@Matrix.Rotation(.3,4,'Y')@Matrix.Diagonal((1.2,.8,1.1,1) if shear else (1,1,1,1))
        cage.parent=parent
        cage.matrix_world=obj.matrix_world@Matrix.Diagonal((4,4,5,1))
        for point in data.points:
            if point.co_deform.z>.1:point.co_deform.x+=.22
            point.co_deform.y+=.08*point.co_deform.x
        if interpolation=='KEY_LINEAR':
            cage.vertex_groups.new(name='Cage points')
            cage.vertex_groups['Cage points'].add(list(range(0,len(data.points),2)),.8,'REPLACE')
            data.vertex_group='Cage points'
        if shape:
            cage.shape_key_add(name='Basis');key=cage.shape_key_add(name='Bulge')
            for point in key.data:
                if point.co.z>.1:point.co.y+=.3
            key.value=.6;key.keyframe_insert(data_path='value',frame=1)
            key.value=.35;key.keyframe_insert(data_path='value',frame=2)
            ctx.scene.frame_set(1)
        alternative=None
        if not shape:
            alternative=cage.copy();alternative.data=cage.data.copy()
            ctx.scene.collection.objects.link(alternative)
            alternative.data.points[-1].co_deform.x+=.1
        for code in order:
            mod=obj.modifiers.new(code,{'L':'LATTICE','M':'MIRROR','S':'SUBSURF','H':'SOLIDIFY','W':'WEIGHTED_NORMAL'}[code])
            mod.show_in_editmode=True
            if code=='L':
                lattice=mod;lattice.object=cage;lattice.vertex_group='Cage influence'
                lattice.invert_vertex_group=invert;lattice.strength=.8
            elif code=='S':mod.levels=1
            elif code=='H':mod.thickness=.12
            elif code=='M':mod.use_axis=(False,True,False)
            else:mod.keep_sharp=True
        ctx.view_layer.update()
        baseline=counts()
        source_points=tuple(tuple(p.co_deform) for p in data.points)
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
        scratch=next(m for m in tool.subdivision.obj.modifiers if m.type=='LATTICE')
        scratch.show_viewport=False;tool.subdivision.obj.update_tag(refresh={'DATA'})
        plain=preview()
        scratch.show_viewport=True;tool.subdivision.obj.update_tag(refresh={'DATA'})
        assert max((a-b).length for a,b in zip(expected[0],plain[0]))>1e-4,'Lattice did not deform preview'
        assert tuple(tuple(p.co_deform) for p in data.points)==source_points
        def send(key='MOUSEMOVE',value='NOTHING',outside=False,**mods):
            x=tool.region.width+10 if outside else 40;y=40
            event=dict(type=key,value=value,mouse_x=tool.region.x+x,mouse_y=tool.region.y+y,
                mouse_region_x=x,mouse_region_y=y,ctrl=False,alt=False,shift=False,oskey=False,is_repeat=False,ascii='')
            event.update(mods)
            return tool.modal(ctx,SimpleNamespace(**event))
        tool.checkpoint();tool.shift=.45;tool.refresh_shape();tool.checkpoint()
        send('Z','PRESS',ctrl=True)
        assert abs(tool.shift-.3)<1e-5 and tool.subdiv_surface is not None
        send('Z','PRESS',ctrl=True,shift=True)
        assert abs(tool.shift-.45)<1e-5 and tool.subdiv_surface is not None
        send(outside=True)
        assert tool.subdivision.scene is None and counts()==baseline,(order,shape,counts(),baseline,[(k.name,k.users) for k in bpy.data.shape_keys])
        cage.location.y+=.15
        if shape:ctx.scene.frame_set(2)
        else:data.points[-1].co_deform.y+=.2
        ctx.view_layer.update();send()
        assert tool.subdiv_surface is not None
        # Unsupported cage modifiers defer cleanly, then recover after removal.
        send(outside=True)
        cage_mod=cage.modifiers.new('Cage deformation','SIMPLE_DEFORM')
        send()
        assert tool.fallback_preview and 'cages with modifiers' in tool.action_hint
        send(outside=True);cage.modifiers.remove(cage_mod)
        if alternative:lattice.object=alternative
        send()
        assert tool.subdiv_surface is not None and not tool.modifier_mask.active
        expected=preview()
        poly.before_save(None)
        assert counts()==baseline
        poly.after_save(None)
        tool.finish(ctx,True)
        assert counts()==baseline
        assert all((m.show_viewport,m.show_in_editmode,m.show_render)==(v,e,r) for m,v,e,r in flags)
        assert lattice.object==(alternative or cage)
        if shape:assert abs(key.value-.35)<1e-5
        obj.update_from_editmode();ctx.view_layer.update()
        deps=ctx.evaluated_depsgraph_get();ev=obj.evaluated_get(deps)
        mesh=ev.to_mesh(preserve_all_data_layers=True,depsgraph=deps)
        try:compare(expected,mesh)
        except AssertionError as exc:raise AssertionError((order,interpolation,invert,shape,str(exc),max((a-v.co).length for a,v in zip(expected[0],mesh.vertices)),sorted(((a-n.vector).length for a,n in zip(expected[1],mesh.corner_normals)),reverse=True)[:5])) from exc
        finally:ev.to_mesh_clear()
        # A fresh canceled bevel must leave the accepted source and cage untouched.
        if order=='L' and not shape:
            vertices=[v.co.copy() for v in bmesh.from_edit_mesh(obj.data).verts]
            bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')
            tool=next(iter(poly._sessions.values()));tool.shift=.2;tool.refresh_shape()
            tool.finish(ctx,False)
            assert counts()==baseline
            assert all((v.co-c).length<1e-8 for v,c in zip(bmesh.from_edit_mesh(obj.data).verts,vertices))
    print('LATTICE PREVIEW PASSED',flush=True)


def tick():
    try:
        w=bpy.context.window_manager.windows[0];a=next(a for a in w.screen.areas if a.type=='VIEW_3D')
        r=next(r for r in a.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=w,area=a,region=r):run()
        os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
bpy.app.timers.register(tick,first_interval=1)

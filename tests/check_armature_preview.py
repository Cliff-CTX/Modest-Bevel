"""Disposable GUI: frozen native Armature poses, weights/envelopes and ordered stacks."""
import os,sys,traceback
from pathlib import Path
from types import SimpleNamespace
import bpy,bmesh
from mathutils import Matrix
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.check_mirror_preview import signature,compare


def counts():
    return tuple(len(c) for c in (bpy.data.scenes,bpy.data.objects,bpy.data.meshes,bpy.data.armatures,bpy.data.actions))


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly
    from tests.bevel_fixture import enable_features
    enable_features(bpy.context.preferences.addons['modest_bevel'].preferences)
    ctx=bpy.context
    for order,volume,envelopes,constraint in (('A',False,False,False),('A',True,False,False),
              ('A',False,True,False),('A',True,False,True),('MA',False,False,False),
              ('AS',True,False,True),('HAW',True,False,False),('AA',True,False,False),('A',False,False,'IK'),('RA',True,False,False)):
        if ctx.object and ctx.object.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
        data=bpy.data.armatures.new('User rig')
        rig=bpy.data.objects.new('User rig',data);ctx.scene.collection.objects.link(rig)
        bpy.ops.object.select_all(action='DESELECT');rig.select_set(True);ctx.view_layer.objects.active=rig
        bpy.ops.object.mode_set(mode='EDIT')
        root=data.edit_bones.new('Root');root.head=(0,0,-2);root.tail=(0,0,0)
        tip=data.edit_bones.new('Tip');tip.head=(0,0,0);tip.tail=(0,0,2);tip.parent=root;tip.use_connect=True
        bpy.ops.object.mode_set(mode='OBJECT')
        for bone in data.bones:bone.head_radius=2;bone.tail_radius=2;bone.envelope_distance=2
        parent=bpy.data.objects.new('Rig parent',None);ctx.scene.collection.objects.link(parent)
        parent.matrix_world=Matrix.Translation((.3,.2,-.4))@Matrix.Rotation(.25,4,'Y')@Matrix.Diagonal((1.1,.9,1.2,1))
        rig.parent=parent
        rig.matrix_world=Matrix.Translation((2,-1,.3))@Matrix.Rotation(.3,4,'Z')
        for pose in rig.pose.bones:pose.rotation_mode='XYZ'
        rig.pose.bones['Root'].rotation_euler=(.1,.1,.2)
        rig.pose.bones['Tip'].rotation_euler=(.5,.1,-.15)
        if constraint:
            control=bpy.data.objects.new('Rig control',None);ctx.scene.collection.objects.link(control)
            control.rotation_euler=(.2,.3,.1)
            if constraint=='IK':
                control.matrix_world=rig.matrix_world@Matrix.Translation((.5,.4,1.8))
                c=rig.pose.bones['Tip'].constraints.new('IK');c.target=control;c.chain_count=2;c.use_stretch=False
            else:
                c=rig.pose.bones['Tip'].constraints.new('COPY_ROTATION');c.target=control
                c.target_space='WORLD';c.owner_space='WORLD'
        rig.pose.bones['Tip'].keyframe_insert(data_path='rotation_euler',frame=1)
        rig.pose.bones['Tip'].rotation_euler.x=.65
        rig.pose.bones['Tip'].keyframe_insert(data_path='rotation_euler',frame=2)
        ctx.scene.frame_set(1)
        bpy.ops.mesh.primitive_cube_add()
        obj=ctx.object
        bm=bmesh.new();bm.from_mesh(obj.data)
        bmesh.ops.subdivide_edges(bm,edges=list(bm.edges),cuts=2,use_grid_fill=True)
        for v in bm.verts:v.co.z*=1.6
        bm.to_mesh(obj.data);bm.free()
        obj.matrix_world=Matrix.Translation((2,-1,.3))@Matrix.Rotation(.4,4,'Z')@Matrix.Diagonal((1.3,.8,1.1,1))
        for name in ('Root','Tip','Influence'):obj.vertex_groups.new(name=name)
        for v in obj.data.vertices:
            weight=max(0,min(1,(v.co.z+1.6)/3.2))
            obj.vertex_groups['Root'].add([v.index],1-weight,'REPLACE')
            obj.vertex_groups['Tip'].add([v.index],weight,'REPLACE')
            obj.vertex_groups['Influence'].add([v.index],.75,'REPLACE')
        for index,code in enumerate(order):
            mod=obj.modifiers.new(code,{'A':'ARMATURE','M':'MIRROR','S':'SUBSURF','H':'SOLIDIFY','W':'WEIGHTED_NORMAL','R':'ARRAY'}[code])
            mod.show_in_editmode=True
            if code=='A':
                arm=mod;arm.object=rig;arm.use_deform_preserve_volume=volume
                arm.use_bone_envelopes=envelopes;arm.use_vertex_groups=not envelopes
                arm.vertex_group='Influence'
                arm.use_multi_modifier=order=='AA' and index>0
                arm.invert_vertex_group=arm.use_multi_modifier
            elif code=='R':
                array=mod;array.fit_type='FIT_LENGTH';array.fit_length=7.
                array.use_relative_offset=False;array.use_constant_offset=True;array.constant_offset_displace=(3,0,0)
            elif code=='S':mod.levels=1
            elif code=='H':mod.thickness=.12
            elif code=='M':mod.use_axis=(False,True,False)
            else:mod.keep_sharp=True
        alternative=rig.copy();alternative.data=rig.data.copy()
        ctx.scene.collection.objects.link(alternative)
        alternative.pose.bones['Root'].rotation_euler.x+=.1
        ctx.view_layer.update();baseline=counts()
        source_pose={p.name:p.matrix.copy() for p in rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones}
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
        if 'R' in order:
            array.fit_length=1e8;tool.refresh_shape()
            assert tool.fallback_preview
            array.fit_length=7.;tool.refresh_shape()
            assert tool.subdiv_surface is not None
        expected=preview()
        scratch=next(m for m in tool.subdivision.obj.modifiers if m.type=='ARMATURE')
        scratch.show_viewport=False;tool.subdivision.obj.update_tag(refresh={'DATA'})
        plain=preview()
        scratch.show_viewport=True;tool.subdivision.obj.update_tag(refresh={'DATA'})
        assert max((a-b).length for a,b in zip(expected[0],plain[0]))>1e-4,'Armature had no effect'
        assert all(p.matrix==source_pose[p.name] for p in rig.evaluated_get(ctx.evaluated_depsgraph_get()).pose.bones)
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
        assert counts()==baseline
        ctx.scene.frame_set(2)
        if constraint=='IK':control.location.x+=.2
        elif constraint:control.rotation_euler.z+=.2
        ctx.view_layer.update();send()
        assert tool.subdiv_surface is not None
        # Unsupported segmented Bendy Bones fail cleanly and recover on return.
        send(outside=True);rig.data.bones['Tip'].bbone_segments=2;send()
        assert tool.fallback_preview and 'Bendy Bone' in tool.action_hint
        send(outside=True);rig.data.bones['Tip'].bbone_segments=1;arm.object=alternative;send()
        assert tool.subdiv_surface is not None
        expected=preview()
        poly.before_save(None);assert counts()==baseline
        poly.after_save(None)
        tool.finish(ctx,True);assert counts()==baseline
        assert arm.object==alternative
        assert all((m.show_viewport,m.show_in_editmode,m.show_render)==(v,e,r) for m,v,e,r in flags)
        obj.update_from_editmode();ctx.view_layer.update()
        deps=ctx.evaluated_depsgraph_get();ev=obj.evaluated_get(deps)
        mesh=ev.to_mesh(preserve_all_data_layers=True,depsgraph=deps)
        # Pose snapshots add float32 matrix operations. Weighted Normal can
        # amplify sub-micron coordinate rounding; keep the geometry check tight,
        # allowing under 0.03 degrees for that combined stack's normal vectors.
        try:compare(expected,mesh,normal_tolerance=5e-4 if 'W' in order else 1e-4)
        except AssertionError as exc:raise AssertionError((order,volume,envelopes,constraint,str(exc),max((a-v.co).length for a,v in zip(expected[0],mesh.vertices)),sorted(((a-n.vector).length for a,n in zip(expected[1],mesh.corner_normals)),reverse=True)[:5])) from exc
        finally:ev.to_mesh_clear()
        if order=='A' and not envelopes:
            vertices=[v.co.copy() for v in bmesh.from_edit_mesh(obj.data).verts]
            bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')
            tool=next(iter(poly._sessions.values()));tool.shift=.2;tool.refresh_shape()
            tool.finish(ctx,False)
            assert counts()==baseline
            assert all((v.co-c).length<1e-8 for v,c in zip(bmesh.from_edit_mesh(obj.data).verts,vertices))
    print('ARMATURE PREVIEW PASSED',flush=True)


def tick():
    try:
        w=bpy.context.window_manager.windows[0];a=next(a for a in w.screen.areas if a.type=='VIEW_3D')
        r=next(r for r in a.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=w,area=a,region=r):run()
        os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
bpy.app.timers.register(tick,first_interval=1)

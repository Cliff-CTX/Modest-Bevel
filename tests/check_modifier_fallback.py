"""Disposable GUI: unsupported modifiers must never mix evaluated source with raw preview."""
import os,sys,traceback
from pathlib import Path
from types import SimpleNamespace
import bpy,bmesh
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly
    from tests.bevel_fixture import enable_features
    prefs=bpy.context.preferences.addons['modest_bevel'].preferences
    enable_features(prefs)
    ctx=bpy.context
    for kind,subdiv in (('BOOLEAN',True),('BEVEL',False),('SMOOTH',False),('NODES',False)):
        if ctx.object and ctx.object.mode=='EDIT':bpy.ops.object.mode_set(mode='OBJECT')
        bpy.ops.mesh.primitive_cube_add()
        obj=ctx.object
        if subdiv:
            sub=obj.modifiers.new('Subdivision','SUBSURF');sub.levels=2;sub.show_in_editmode=True
        mod=obj.modifiers.new('Unsupported test modifier',kind)
        mod.show_in_editmode=True
        if kind=='NODES':
            tree=bpy.data.node_groups.new('Generated geometry test','GeometryNodeTree')
            tree.interface.new_socket(name='Geometry',in_out='OUTPUT',socket_type='NodeSocketGeometry')
            output=tree.nodes.new('NodeGroupOutput');cube=tree.nodes.new('GeometryNodeMeshCube')
            tree.links.new(cube.outputs['Mesh'],output.inputs['Geometry'])
            mod.node_group=tree
        disabled=obj.modifiers.new('Already disabled','SOLIDIFY');disabled.show_in_editmode=False
        before=[(m,m.show_viewport,m.show_in_editmode,m.show_render,m.show_on_cage) for m in obj.modifiers]
        bpy.ops.object.mode_set(mode='EDIT')
        ctx.tool_settings.mesh_select_mode=(False,False,True)
        bm=bmesh.from_edit_mesh(obj.data)
        for f in bm.faces:f.select_set(f.normal.z>.5)
        bm.select_flush_mode();bmesh.update_edit_mesh(obj.data)
        coords=[v.co.copy() for v in bm.verts]
        bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')
        tool=next(iter(poly._sessions.values()))
        tool.shift=.3;tool.refresh_shape()
        assert not mod.show_in_editmode,'Unsupported evaluated source is still drawn against the raw preview'
        assert tool.surface is not None and tool.subdiv_surface is None
        assert 'Base mesh preview' in tool.action_hint
        assert all(m.show_viewport==v and m.show_render==r and m.show_on_cage==c for m,v,e,r,c in before)
        def send(key='MOUSEMOVE',value='NOTHING',outside=False):
            x=tool.region.width+10 if outside else 40;y=40
            return tool.modal(ctx,SimpleNamespace(type=key,value=value,mouse_x=tool.region.x+x,
                mouse_y=tool.region.y+y,mouse_region_x=x,mouse_region_y=y,ctrl=False,alt=False,
                shift=False,oskey=False,is_repeat=False,ascii=''))
        # External UI gets the real modifier settings and ordinary source display.
        send(outside=True)
        assert mod.show_in_editmode
        assert tool.fallback_suspended
        assert not any(f.hide for f in bmesh.from_edit_mesh(obj.data).faces)
        poly.before_save(None);poly.after_save(None)
        assert mod.show_in_editmode and tool.fallback_suspended
        send()
        assert not mod.show_in_editmode and not tool.fallback_suspended
        poly.before_save(None)
        assert all(m.show_in_editmode==e for m,v,e,r,c in before)
        poly.after_save(None)
        assert not mod.show_in_editmode
        if kind=='NODES':
            import tempfile,shutil
            saved=Path(tempfile.gettempdir())/f'modest-fallback-{os.getpid()}.blend'
            bpy.ops.wm.save_as_mainfile(filepath=str(saved),check_existing=False)
            assert not mod.show_in_editmode
            inspection=saved.with_name(saved.stem+"-inspection.blend")
            shutil.copyfile(saved,inspection)
            with bpy.data.libraries.load(str(inspection)) as (data,target):
                target.objects=[obj.name]
            written=target.objects[0]
            assert written.modifiers[mod.name].show_in_editmode, 'Temporary flags leaked into saved file'
            written_mesh=written.data
            bpy.data.objects.remove(written,do_unlink=True)
            bpy.data.meshes.remove(written_mesh)
            saved.unlink();inspection.unlink()
        # Removal via UI must not leave the old temporary visibility behind.
        if subdiv:
            send(outside=True)
            before=[entry for entry in before if entry[0]!=mod]
            obj.modifiers.remove(mod)
            send()
            assert sub.show_in_editmode and tool.subdiv_surface is not None
            assert not tool.modifier_mask.active
        if kind=='BEVEL':
            # Apply must restore flags before materializing any stage/Undo step.
            send('R','PRESS');send('R','RELEASE')
            tool.shift=.2;tool.refresh_shape()
            tool.finish(ctx,True)
        else:
            tool.cleanup()
        for m,v,e,r,c in before:
            try:assert (m.show_viewport,m.show_in_editmode,m.show_render,m.show_on_cage)==(v,e,r,c),(kind,m.name,(m.show_viewport,m.show_in_editmode,m.show_render,m.show_on_cage),(v,e,r,c))
            except ReferenceError:pass
        bm=bmesh.from_edit_mesh(obj.data)
        if kind!='BEVEL':
            assert len(bm.verts)==len(coords) and all((v.co-c).length<1e-8 for v,c in zip(bm.verts,coords))
        assert not any(f.hide for f in bm.faces)
    print('MODIFIER FALLBACK PASSED',flush=True)


def tick():
    try:
        w=bpy.context.window_manager.windows[0];a=next(a for a in w.screen.areas if a.type=='VIEW_3D')
        r=next(r for r in a.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=w,area=a,region=r):run()
        os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
bpy.app.timers.register(tick,first_interval=1)

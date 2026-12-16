"""Disposable GUI: saving must not resume a bevel paused over another editor."""
import os,sys,tempfile,traceback
from pathlib import Path
from types import SimpleNamespace
import bpy,bmesh

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def counts():
    return tuple(len(c) for c in (bpy.data.scenes,bpy.data.objects,bpy.data.meshes))


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly
    from tests.bevel_fixture import enable_features
    enable_features(bpy.context.preferences.addons['modest_bevel'].preferences)
    ctx=bpy.context
    with tempfile.TemporaryDirectory(prefix='modest-paused-save-') as folder:
        for add_unsupported in (True,False):
            if ctx.object and ctx.object.mode=='EDIT':bpy.ops.object.mode_set(mode='OBJECT')
            bpy.ops.mesh.primitive_cube_add()
            obj=ctx.object
            sub=obj.modifiers.new('Subdivision','SUBSURF');sub.levels=1;sub.show_in_editmode=True
            baseline=counts()
            bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.select_mode(type='FACE')
            bm=bmesh.from_edit_mesh(obj.data);bm.normal_update()
            for f in bm.faces:f.select_set(f.normal.z>.5)
            bm.select_flush_mode();bmesh.update_edit_mesh(obj.data)
            bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')
            tool=next(iter(poly._sessions.values()));tool.shift=.3;tool.refresh_shape()

            def send(outside):
                x=tool.region.width+10 if outside else 40;y=40
                return tool.modal(ctx,SimpleNamespace(type='MOUSEMOVE',value='NOTHING',
                    mouse_x=tool.region.x+x,mouse_y=tool.region.y+y,mouse_region_x=x,mouse_region_y=y,
                    ctrl=False,alt=False,shift=False,oskey=False,is_repeat=False,ascii=''))

            send(True)
            if add_unsupported:
                mod=obj.modifiers.new('Added outside viewport','BEVEL');mod.show_in_editmode=True
            flags=[(m,m.show_viewport,m.show_in_editmode,m.show_render) for m in obj.modifiers]
            bpy.ops.wm.save_as_mainfile(filepath=str(Path(folder)/f'paused-{add_unsupported}.blend'),check_existing=False)
            assert all((m.show_viewport,m.show_in_editmode,m.show_render)==(v,e,r) for m,v,e,r in flags), 'Saving changed modifier visibility while paused'
            assert counts()==baseline,('Saving recreated temporary preview data while paused',counts(),baseline)
            resumed=send(False)
            assert tool.fallback_preview==add_unsupported,(add_unsupported,resumed,tool.action_hint)
            if not add_unsupported:assert tool.subdiv_surface is not None
            tool.finish(ctx,False)
            assert counts()==baseline
            assert all((m.show_viewport,m.show_in_editmode,m.show_render)==(v,e,r) for m,v,e,r in flags)
    print('PAUSED PREVIEW SAVE PASSED',flush=True)


def tick():
    try:
        window=bpy.context.window_manager.windows[0]
        area=next(a for a in window.screen.areas if a.type=='VIEW_3D')
        region=next(r for r in area.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=window,area=area,region=region):run()
        os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)


bpy.app.timers.register(tick,first_interval=1)

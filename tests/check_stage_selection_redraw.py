"""Disposable GUI: stage selection and Repeat must repaint without another input."""
import os,sys,time,traceback
from pathlib import Path
from types import SimpleNamespace
import bpy,bmesh
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
phase=0;painted=[];tool=None;observer=None;deadline=0.;step=0;baseline=None


def tick():
    global phase,tool,observer,deadline,step,baseline
    try:
        ctx=bpy.context;window=ctx.window_manager.windows[0]
        area=next(a for a in window.screen.areas if a.type=='VIEW_3D')
        region=next(r for r in area.regions if r.type=='WINDOW')
        with ctx.temp_override(window=window,area=area,region=region):
            if phase==0:
                window.event_simulate(type='ESC',value='PRESS');window.event_simulate(type='ESC',value='RELEASE')
                window.cursor_warp(region.x+100,region.y+100);phase=1;return .3
            def send(key,value='PRESS',shift=False):
                return tool.modal(ctx,SimpleNamespace(type=key,value=value,mouse_x=region.x+100,mouse_y=region.y+100,
                    mouse_region_x=100,mouse_region_y=100,ctrl=False,alt=False,shift=shift,oskey=False,is_repeat=False,ascii=''))
            if phase==1:
                bpy.ops.preferences.addon_enable(module='modest_bevel')
                from modest_bevel import polygon_bevel as poly
                from tests.bevel_fixture import enable_features
                prefs=ctx.preferences.addons['modest_bevel'].preferences;enable_features(prefs)
                prefs.automatic_update_checks=False
                bpy.ops.mesh.primitive_cube_add();bpy.ops.object.mode_set(mode='EDIT')
                bpy.ops.mesh.select_mode(type='FACE')
                bm=bmesh.from_edit_mesh(ctx.object.data);bm.normal_update()
                for f in bm.faces:f.select_set(f.normal.z>.5)
                bm.select_flush_mode();bmesh.update_edit_mesh(ctx.object.data)
                bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT');tool=next(iter(poly._sessions.values()))
                for _ in range(2):
                    tool.shift=.5;tool.refresh_shape();send('R');send('R','RELEASE')
                tool.shift=.5;tool.refresh_shape()
                baseline=tool.settings()
                def record_paint():
                    if bpy.context.region==region:painted.append((tool.stage_selection.cursor,tool.stage_selection.anchor,len(tool.previous_stages)))
                observer=bpy.types.SpaceView3D.draw_handler_add(record_paint,(),'WINDOW','POST_PIXEL')
                region.tag_redraw();deadline=time.monotonic()+1;phase=2;return .2
            expected=[(1,1,2),(2,1,2),(1,1,2),(0,0,2),(0,0,3),(0,0,4)]
            events=[('UP_ARROW',False),('UP_ARROW',True),('DOWN_ARROW',False),('DOWN_ARROW',False),('R',False),('R',False)]
            if phase==2:
                assert painted,'Initial viewport paint missing'
                painted.clear();key,extend=events[step]
                send(key,shift=extend);send(key,'RELEASE',shift=extend)
                assert (tool.stage_selection.cursor,tool.stage_selection.anchor,len(tool.previous_stages))==expected[step]
                if key=='R':assert tool.settings()==baseline,'Repeat did not retain the current settings'
                if tool.stage_selection.active:assert tool.active_stage_surface is not None
                deadline=time.monotonic()+.8;phase=3;return .2
            if phase==3:
                if expected[step] not in painted:
                    assert time.monotonic()<deadline,('Stage changed but the viewport did not repaint',events[step],expected[step],painted)
                    return .1
                step+=1
                if step<len(events):phase=2;return .1
                bpy.types.SpaceView3D.draw_handler_remove(observer,'WINDOW');tool.cleanup()
                print('STAGE SELECTION REDRAW PASSED',flush=True);os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
    return .1


bpy.app.timers.register(tick,first_interval=1)

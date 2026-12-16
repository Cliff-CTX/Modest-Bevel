"""Disposable GUI: independent feedback, UI capture, persistence and source guards."""
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy
import blf
import bmesh
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
errors, draws = [], []

def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly, edge_bevel as edge, bevel_feedback as panel
    from modest_bevel.bevel_viewport import BevelViewport
    from modest_bevel.bevel_ui import source_signature
    from tests.bevel_fixture import enable_features
    prefs = bpy.context.preferences.addons['modest_bevel'].preferences
    assert not prefs.bevel_feedback_panel
    enable_features(prefs)
    prefs.bevel_cursor_value = prefs.bevel_show_gizmo = False
    original_draw = BevelViewport.draw_handles
    def checked_draw(self):
        try:
            original_draw(self)
            if self.feedback_quad is not None:
                draws.append(self.bl_label)
        except Exception:
            errors.append(traceback.format_exc())
    BevelViewport.draw_handles = checked_draw
    context = bpy.context
    bpy.ops.mesh.primitive_cube_add()
    bpy.ops.object.mode_set(mode='EDIT')
    for mode, name, sessions in (((False,False,True),'polygon',poly._sessions),
                                 ((False,True,False),'edge',edge._active),
                                 ((True,False,False),'vertex',edge._active)):
        context.tool_settings.mesh_select_mode = mode
        bpy.ops.mesh.select_all(action='SELECT')
        assert getattr(bpy.ops.mesh,'modestbevel_'+name+'_bevel')('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
        tool = next(iter(sessions.values()))
        def send(key, value='PRESS', point=(100,100), **mods):
            x,y = point
            data = dict(type=key,value=value,mouse_x=tool.region.x+x,mouse_y=tool.region.y+y,
                        mouse_region_x=x,mouse_region_y=y,ctrl=False,alt=False,shift=False,
                        oskey=False,is_repeat=False,ascii='')
            data.update(mods)
            return tool.modal(context,SimpleNamespace(**data))
        prefs.bevel_feedback_panel = False
        assert panel.layout(tool,context) is None
        assert tool.feedback_quad is None
        prefs.bevel_feedback_panel = True
        initial = panel.layout(tool,context)
        assert initial and len(initial.rows)>=4
        before = source_signature(tool)
        history = tuple(tool.history)
        header = (initial.x+30,initial.top-10)
        assert send('LEFTMOUSE',point=header)=={'RUNNING_MODAL'}
        assert tool.feedback_drag
        send('MOUSEMOVE','NOTHING',point=(header[0]+100,header[1]-50))
        send('LEFTMOUSE','RELEASE',point=(header[0]+100,header[1]-50))
        assert tool.feedback_drag is None
        moved = panel.layout(tool,context)
        assert moved.x > initial.x+90
        assert tuple(tool.history)==history and source_signature(tool)==before
        stored = tuple(prefs.bevel_feedback_position)
        header = (moved.x+30,moved.top-10)
        send('LEFTMOUSE',point=header)
        send('MOUSEMOVE','NOTHING',point=(header[0]+60,header[1]-30))
        assert send('ESC')=={'RUNNING_MODAL'}
        assert tuple(prefs.bevel_feedback_position)==stored
        assert tool in sessions.values()
        # Body clicks neither move the panel nor start a modeling drag.
        body = (moved.x+30,moved.top-moved.header-5)
        send('LEFTMOUSE',point=body)
        send('MOUSEMOVE','NOTHING',point=(body[0]+30,body[1]))
        send('LEFTMOUSE','RELEASE',point=body)
        assert tuple(prefs.bevel_feedback_position)==stored and not tool.drag
        send('LEFT_CTRL')
        assert tool.feedback_snap_active
        send('LEFT_CTRL','RELEASE')
        assert not tool.feedback_snap_active
        # Clicking header pauses an active tap-adjustment at its current value.
        send('D',point=(20,20));send('D','RELEASE',point=(20,20))
        send('MOUSEMOVE','NOTHING',point=(40,20))
        value = tool.profile if name=='polygon' else tool.edge_bevel_profile
        current = panel.layout(tool,context)
        header = (current.x+30,current.top-10)
        send('LEFTMOUSE',point=header)
        send('LEFTMOUSE','RELEASE',point=header)
        send('MOUSEMOVE','NOTHING',point=(50,20))
        assert (tool.profile if name=='polygon' else tool.edge_bevel_profile)==value
        # Long expressions and corner anchors remain within the viewport.
        blf.size(0,14)
        assert ' '.join(panel._wrapped('abc def ghi',1000))=='abc def ghi'
        chunks=tuple(panel._wrapped('1234567890'*20,100))
        assert ''.join(chunks)=='1234567890'*20
        assert all(blf.dimensions(0,s)[0]<=100 for s in chunks)
        prefs.bevel_feedback_position=(1,0)
        clamped=panel.layout(tool,context)
        left,right,bottom,top=panel.bevel_readout.viewport_bounds(context)
        assert clamped.x>=left and clamped.x+clamped.width<=right
        assert clamped.top-clamped.height>=bottom and clamped.top<=top
        # A modeling drag released over the panel still reaches its own release.
        send('LEFTMOUSE',point=(20,20))
        send('MOUSEMOVE','NOTHING',point=(30,20))
        send('LEFTMOUSE','RELEASE',point=(clamped.x+20,clamped.top-clamped.header-5))
        assert not tool.drag
        # Panel drags keep capture across neighboring editors and clamp in the source view.
        current=panel.layout(tool,context)
        header=(current.x+30,current.top-10)
        send('LEFTMOUSE',point=header)
        neighbor=next(a for a in context.window.screen.areas if a!=tool.area
                      and any(r.type=='WINDOW' for r in a.regions))
        neighbor_region=next(r for r in neighbor.regions if r.type=='WINDOW')
        with context.temp_override(area=neighbor,region=neighbor_region):
            assert send('MOUSEMOVE','NOTHING',point=(tool.region.width+100,100))=={'RUNNING_MODAL'}
            assert send('LEFTMOUSE','RELEASE',point=(tool.region.width+100,100))=={'RUNNING_MODAL'}
        assert tool.feedback_drag is None
        send('MOUSEMOVE','NOTHING',point=(20,20))
        prefs.bevel_feedback_position=(1,0)
        yield
        assert not errors,errors
        tool.cleanup()
        assert tuple(prefs.bevel_feedback_position)==(1,0)
        # The next tool uses exactly the remembered anchor.
        prefs.bevel_feedback_position=stored
    # Reentry through the panel must not replace the outside-edit guard.
    context.tool_settings.mesh_select_mode=(False,False,True)
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')
    tool=next(iter(poly._sessions.values()))
    send('MOUSEMOVE','NOTHING',point=(tool.region.width+10,100))
    assert tool.interface_paused
    bm=bmesh.from_edit_mesh(context.edit_object.data)
    v=next(iter(bm.verts));v.co.x+=.125
    expected=v.co.copy()
    bmesh.update_edit_mesh(context.edit_object.data)
    current=panel.layout(tool,context)
    assert send('LEFTMOUSE',point=(current.x+20,current.top-10))=={'CANCELLED'}
    assert (v.co-expected).length<1e-8
    assert len(set(draws))==3,draws
    BevelViewport.draw_handles=original_draw
    print('FEEDBACK PANEL PASSED',flush=True)

steps=run()
def tick():
    try:
        window=bpy.context.window_manager.windows[0]
        area=next(a for a in window.screen.areas if a.type=='VIEW_3D')
        region=next(r for r in area.regions if r.type=='WINDOW')
        if not globals().get('ready'):
            globals()['ready']=True
            window.event_simulate(type='ESC',value='PRESS')
            window.event_simulate(type='ESC',value='RELEASE')
            window.cursor_warp(region.x+100,region.y+100)
            return .3
        with bpy.context.temp_override(window=window,area=area,region=region):
            next(steps)
    except StopIteration:
        os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
    return .2
bpy.app.timers.register(tick,first_interval=1)

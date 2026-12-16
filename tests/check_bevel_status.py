"""Disposable GUI: contextual native status hints and safe UI handoff."""
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace
import bpy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly, edge_bevel as edge, bevel_status as status
    from modest_bevel.bevel_bindings import assign
    from tests.bevel_fixture import enable_features
    prefs=bpy.context.preferences.addons['modest_bevel'].preferences
    enable_features(prefs)
    assign(prefs,'profile','P')
    prefs.bevel_snap_modifier='SHIFT'
    ctx=bpy.context
    bpy.ops.mesh.primitive_cube_add()
    bpy.ops.object.mode_set(mode='EDIT')
    for mode,name,sessions in (((False,False,True),'polygon',poly._sessions),
                               ((False,True,False),'edge',edge._active),
                               ((True,False,False),'vertex',edge._active)):
        ctx.tool_settings.mesh_select_mode=mode
        bpy.ops.mesh.select_all(action='SELECT')
        assert getattr(bpy.ops.mesh,'modestbevel_'+name+'_bevel')('INVOKE_DEFAULT')=={'RUNNING_MODAL'}
        tool=next(iter(sessions.values()))
        def send(key,value='PRESS',point=(60,60),**mods):
            x,y=point
            data=dict(type=key,value=value,mouse_x=tool.region.x+x,mouse_y=tool.region.y+y,
                      mouse_region_x=x,mouse_region_y=y,ctrl=False,alt=False,shift=False,
                      oskey=False,is_repeat=False,ascii='')
            data.update(mods)
            return tool.modal(ctx,SimpleNamespace(**data))
        assert status._owner is tool
        assert 'P Profile' in tool.status_message and 'Apply' in tool.status_message
        assert len(tool.status_message)<220,tool.status_message
        if name=='polygon':
            tool.shift=.3;tool.segments=4;tool.refresh_shape()
        else:
            setattr(tool,tool.amount_field(),.1);tool.edge_bevel_segments=4;tool.refresh()
        send('P');send('P','RELEASE')
        assert tool.adjustment.latched
        assert 'P/LMB Confirm' in tool.status_message,tool.status_message
        assert 'Double-P Reset' in tool.status_message and 'Shift Snap' in tool.status_message
        assert len(tool.status_message)<220
        send('LEFTMOUSE');send('LEFTMOUSE','RELEASE')
        assert 'P Profile' in tool.status_message
        # Notices replace shortcut clutter, preserving the essential exit hints.
        if name=='polygon':
            tool.action_hint='Add segments to see the profile'
            tool.header()
            assert 'Add segments' in tool.status_message and 'P Profile' not in tool.status_message
            tool.action_hint=''
        # Yield to unrelated editors, then restore on reentry.
        send('MOUSEMOVE','NOTHING',point=(tool.region.width+10,60))
        assert status._owner is None and tool.status_message is None
        send('MOUSEMOVE','NOTHING')
        assert status._owner is tool and tool.status_message
        # Let native popup UI own the status bar while open.
        tool.popup_open=True
        send('MOUSEMOVE','NOTHING')
        assert status._owner is None
        tool.popup_open=False
        send('MOUSEMOVE','NOTHING')
        assert status._owner is tool
        send('MIDDLEMOUSE')
        assert status._owner is None
        send('MIDDLEMOUSE','RELEASE')
        send('MOUSEMOVE','NOTHING')
        assert status._owner is tool
        # Other sessions must not clear the active session's hints.
        status.clear(object())
        assert status._owner is tool
        # Numeric entry gets its own concise instructions.
        send('P');send('P','RELEASE');send('MOUSEMOVE','NOTHING',point=(70,60))
        send('LEFTMOUSE');send('LEFTMOUSE','RELEASE')
        send('NUMPAD_2')
        assert tool.numeric_entry and 'Typing' in tool.status_message
        send('ESC')
        assert not tool.numeric_entry
        tool.cleanup()
        assert status._owner is None and tool.status_message is None
    print('BEVEL STATUS PASSED',flush=True)


def tick():
    try:
        w=bpy.context.window_manager.windows[0]
        a=next(a for a in w.screen.areas if a.type=='VIEW_3D')
        r=next(r for r in a.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=w,area=a,region=r):run()
        os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
bpy.app.timers.register(tick,first_interval=1)

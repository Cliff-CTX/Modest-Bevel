"""Disposable GUI regression: snapping release order and continued adjustment."""
import math
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy
import bmesh

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly, edge_bevel
    prefs=bpy.context.preferences.addons['modest_bevel'].preferences
    from tests.bevel_fixture import enable_features
    enable_features(prefs)
    prefs.automatic_update_checks=False
    prefs.bevel_controls='PRO'
    prefs.polygon_bevel_drag_direction='MODO'
    bpy.context.scene.tool_settings.snap_angle_increment_3d=math.radians(15)
    bpy.ops.mesh.primitive_cube_add()
    bpy.ops.object.mode_set(mode='EDIT')
    ctx=bpy.context

    def send(key,value='PRESS',x=50,y=50,**mods):
        r=ctx.region
        data=dict(type=key,value=value,mouse_x=r.x+x,mouse_y=r.y+y,
                  mouse_region_x=x,mouse_region_y=y,ctrl=False,alt=False,
                  shift=False,oskey=False,is_repeat=False,ascii='')
        data.update(mods)
        result=tool.modal(ctx,SimpleNamespace(**data))
        assert result in ({'RUNNING_MODAL'},{'PASS_THROUGH'}),(key,result)

    def start(kind='polygon'):
        ctx.tool_settings.mesh_select_mode={'polygon':(False,False,True),
                                           'edge':(False,True,False),'vertex':(True,False,False)}[kind]
        bm=bmesh.from_edit_mesh(ctx.edit_object.data)
        for f in bm.faces:f.select_set(kind!='polygon' or f.normal.z>.5)
        bm.select_flush_mode();bmesh.update_edit_mesh(ctx.edit_object.data)
        assert getattr(bpy.ops.mesh,'modestbevel_'+kind+'_bevel')('INVOKE_DEFAULT')=={'RUNNING_MODAL'}
        return next(iter(poly._sessions.values() if kind=='polygon' else edge_bevel._active.values()))

    shaping={'V':'bend_angle','C':'bend_direction','T':'twist','D':'profile',
             'F':'profile_bias','S':'segment_bias','Z':'mirrored_bias'}
    for key,prop in shaping.items():
        for key_first in (False,True):
            tool=start()
            tool.shift=1.;tool.segments=4
            initial=.023
            setattr(tool,prop,initial);tool.refresh_shape()
            send(key);step=tool.held_adjustment[2]
            send('LEFT_CTRL',ctrl=True)
            send('MOUSEMOVE','NOTHING',x=77,ctrl=True)
            snapped=getattr(tool,prop)
            if key_first:
                send(key,'RELEASE',x=77,ctrl=True)
                send('LEFT_CTRL','RELEASE',x=77)
                assert math.isclose(getattr(tool,prop),snapped,abs_tol=1e-6),(prop,'key first')
            else:
                send('LEFT_CTRL','RELEASE',x=77)
                assert math.isclose(getattr(tool,prop),snapped,abs_tol=1e-6),(prop,'snap release jumped',snapped,getattr(tool,prop))
                send('MOUSEMOVE','NOTHING',x=79)
                assert math.isclose(getattr(tool,prop),snapped+2*step,abs_tol=1e-6),(prop,'continuation')
                send(key,'RELEASE',x=79)
            if key=='V':
                final=tool.bend_angle
                send('Z',ctrl=True)
                assert math.isclose(tool.bend_angle,initial,abs_tol=1e-6),'Undo must cover the whole gesture'
                send('Z',ctrl=True,shift=True)
                assert math.isclose(tool.bend_angle,final,abs_tol=1e-6)
            tool.cleanup()
    print('SHAPING SNAP RELEASE PASSED',flush=True)

    # Mouse inset/extrusion retain their original stroke-reset baseline.
    for prop in ('inset','shift'):
        tool=start();tool.shift=1.;tool.segments=4
        setattr(tool,prop,.023);tool.refresh_shape()
        initial=getattr(tool,prop)
        send('LEFT_CTRL','RELEASE')  # Also safe before any gesture exists.
        send('LEFTMOUSE')
        step=tool.drag[4]*(tool.inset_sensitivity if prop=='inset' else 1)
        x,y=(77,50) if prop=='inset' else (50,77)
        send('LEFT_CTRL',ctrl=True)
        send('MOUSEMOVE','NOTHING',x=x,y=y,ctrl=True)
        snapped=getattr(tool,prop)
        send('LEFT_CTRL','RELEASE',x=x,y=y)
        assert math.isclose(getattr(tool,prop),snapped,abs_tol=1e-6),(prop,'mouse release')
        x,y=(79,50) if prop=='inset' else (50,79)
        send('MOUSEMOVE','NOTHING',x=x,y=y)
        assert math.isclose(getattr(tool,prop),snapped+2*step,abs_tol=1e-6),(prop,'mouse continuation')
        send('LEFTMOUSE','RELEASE',x=x,y=y)
        assert math.isclose(tool.mouse_strokes[-1][1],initial,abs_tol=1e-6),'Reset baseline must cover the whole stroke'
        tool.cleanup()

    for kind in ('edge','vertex'):
        for key in ('D','LEFTMOUSE') + (('RIGHTMOUSE',) if kind=='edge' else ()):
            for key_first in (False,True):
                tool=start(kind)
                tool.amount=.15;tool.refresh()
                send(key)
                x,y=(50,77) if key=='RIGHTMOUSE' else (77,50)
                send('LEFT_CTRL',ctrl=True)
                send('MOUSEMOVE','NOTHING',x=x,y=y,ctrl=True)
                prop=tool.drag['axis'][0]
                assert prop!='edge_bevel_segments'
                snapped=getattr(tool,prop)
                step=.005/ctx.preferences.system.ui_scale if key=='D' else tool.drag['unit']
                if key_first:
                    send(key,'RELEASE',x=x,y=y,ctrl=True)
                    send('LEFT_CTRL','RELEASE',x=x,y=y)
                else:
                    send('LEFT_CTRL','RELEASE',x=x,y=y)
                    assert math.isclose(getattr(tool,prop),snapped,abs_tol=1e-6),(kind,prop,'snap release')
                    x,y=(50,79) if key=='RIGHTMOUSE' else (79,50)
                    send('MOUSEMOVE','NOTHING',x=x,y=y)
                    assert math.isclose(getattr(tool,prop),snapped+2*step,abs_tol=1e-6),(kind,prop,'continuation')
                    snapped=getattr(tool,prop)
                    send(key,'RELEASE',x=x,y=y)
                assert math.isclose(getattr(tool,prop),snapped,abs_tol=1e-6),(kind,prop,'release order')
                tool.cleanup()
    print('MOUSE AND LIVE BEVEL SNAP RELEASE PASSED',flush=True)

    for scope in ('selected','all'):
        for key in ('V','S','LEFTMOUSE'):
            tool=start();tool.shift=.5;tool.segments=4;tool.refresh_shape()
            for _ in range(2):send('R');send('R','RELEASE')
            if scope=='selected':
                send('UP_ARROW');send('UP_ARROW','RELEASE')
                send('UP_ARROW',shift=True);send('UP_ARROW','RELEASE',shift=True)
            else:send('SPACE')
            def value():
                states=tool.selection_snapshot()['effective']
                first,last=tool.walking_scope() or (0,len(states)-1)
                return (sum(s[4][26] for s in states[first:last+1]) if key=='V' else
                        states[first][4][9] if key=='S' else states[first][0])
            initial_states=tool.selection_snapshot()['effective']
            send(key);g=tool.chain_gesture
            step=(math.radians(.5)/g['scale'] if key=='V' else
                  1/150/g['scale'] if key=='S' else g['unit']*prefs.polygon_bevel_inset_sensitivity/100)
            send('LEFT_CTRL',ctrl=True);send('MOUSEMOVE','NOTHING',x=77,ctrl=True)
            snapped=value();states=tool.selection_snapshot()['effective']
            send('LEFT_CTRL','RELEASE',x=77)
            assert tool.selection_snapshot()['effective']==states,(scope,key,'scope release jump')
            send('MOUSEMOVE','NOTHING',x=79)
            assert math.isclose(value(),snapped+2*step,abs_tol=1e-6),(scope,key,'scope continuation',value(),snapped+2*step)
            send(key,'RELEASE',x=79)
            if scope=='all':send('SPACE','RELEASE',x=79)
            final_states=tool.selection_snapshot()['effective']
            send('Z',ctrl=True)
            assert tool.selection_snapshot()['effective']==initial_states,(scope,key,'Undo')
            send('Z',ctrl=True,shift=True)
            assert tool.selection_snapshot()['effective']==final_states,(scope,key,'Redo')
            tool.cleanup()
    print('SCOPED SNAP RELEASE PASSED',flush=True)

    # Snap modifier remapping and tap-latched shaping use the same release rule.
    prefs.bevel_snap_modifier='SHIFT'
    tool=start();tool.shift=1.;tool.segments=4;tool.refresh_shape()
    send('D');step=tool.held_adjustment[2];send('D','RELEASE')
    send('LEFT_SHIFT',shift=True);send('MOUSEMOVE','NOTHING',x=77,shift=True)
    snapped=tool.profile
    send('LEFT_SHIFT','RELEASE',x=77)
    assert math.isclose(tool.profile,snapped,abs_tol=1e-6)
    send('MOUSEMOVE','NOTHING',x=79)
    assert math.isclose(tool.profile,snapped+2*step,abs_tol=1e-6)
    send('LEFT_SHIFT',x=79,shift=True)
    snapped=tool.profile
    send('LEFT_SHIFT','RELEASE',x=79)
    assert math.isclose(tool.profile,snapped,abs_tol=1e-6)
    send('LEFTMOUSE',x=79)
    assert tool.held_adjustment is None
    tool.cleanup()


def tick():
    try:
        window=bpy.context.window_manager.windows[0]
        area=next(a for a in window.screen.areas if a.type=='VIEW_3D')
        region=next(r for r in area.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=window,area=area,region=region):run()
        print('SNAP RELEASE PASSED',flush=True);os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)


bpy.app.timers.register(tick,first_interval=1)

"""Run in a disposable Blender GUI to compare inset/extrusion direction modes."""
import math
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy
from mathutils import Euler, Quaternion, Vector

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly
    prefs = bpy.context.preferences.addons['modest_bevel'].preferences
    from tests.bevel_fixture import enable_features
    enable_features(prefs)
    prefs.automatic_update_checks = False
    prefs.polygon_bevel = True
    prefs.bevel_controls = 'PRO'
    assert prefs.polygon_bevel_drag_direction=='GIZMO'
    bpy.ops.mesh.primitive_plane_add()
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.context.tool_settings.mesh_select_mode=(False,False,True)
    context=bpy.context

    def invoke():
        assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')=={'RUNNING_MODAL'}
        return next(iter(poly._sessions.values()))

    def event(key,value='PRESS',point=(30,40),shift=False,ctrl=False):
        x,y=point
        r=context.region
        result=tool.modal(context,SimpleNamespace(type=key,value=value,mouse_x=r.x+x,mouse_y=r.y+y,
            mouse_region_x=x,mouse_region_y=y,ctrl=ctrl,alt=False,shift=shift,oskey=False,
            is_repeat=False,ascii=''))
        assert 'CANCELLED' not in result
        return result

    prefs.polygon_bevel_drag_direction='GIZMO'
    tool=invoke()
    tool.inset,tool.shift=.1,.2
    tool.refresh_shape()
    baseline=tool.settings()
    for rotation in (Quaternion((1,0,0,0)),Euler((1.1,.2,.5)).to_quaternion(),
                     Euler((math.pi/2,0,0)).to_quaternion()):
        context.region_data.view_rotation=rotation
        context.area.tag_redraw()
        yield
        handles=tool.handles(context)
        assert abs(handles['inset'][1].dot(handles['shift'][1]))<=.8
        for prop in ('inset','shift'):
            direction=handles[prop][1]
            values=[]
            for explicit in (False,True):
                tool.restore_settings(baseline)
                tool.refresh_shape()
                current=tool.handles(context)
                direction=current[prop][1]
                origin=current[prop][0]+direction*35 if explicit else Vector((30,40))
                event('LEFTMOUSE',point=origin)
                event('MOUSEMOVE','NOTHING',origin+direction*30)
                assert tool.handle_drag[0]==prop
                amount=getattr(tool,prop)
                other='shift' if prop=='inset' else 'inset'
                assert math.isclose(getattr(tool,other),baseline[1 if other=='shift' else 0],rel_tol=1e-5)
                # Cross-axis motion cannot change the locked property's amount.
                event('MOUSEMOVE','NOTHING',origin+direction*30+Vector((-direction.y,direction.x))*50)
                assert math.isclose(getattr(tool,prop),amount,abs_tol=1e-5),(prop,explicit,amount,getattr(tool,prop),tool.handle_drag,direction)
                event('LEFTMOUSE','RELEASE',origin+direction*30)
                values.append(amount)
            assert math.isclose(*values,abs_tol=1e-5),(prop,values)
        if rotation==Quaternion((1,0,0,0)):
            assert tool.gizmo_direction_fallback
            assert handles['inset'][1]==Vector((-1,0))
            assert handles['shift'][1]==Vector((0,1))
    # Wait for a clear direction at the diagonal between the two fallback axes.
    context.region_data.view_rotation=Quaternion((1,0,0,0))
    context.area.tag_redraw()
    yield
    tool.restore_settings(baseline)
    tool.refresh_shape()
    event('LEFTMOUSE')
    event('MOUSEMOVE','NOTHING',(50,60))
    assert not tool.handle_drag and tool.settings()==baseline
    # A wandering stroke that returns to its origin cannot arm a double-click.
    event('MOUSEMOVE','NOTHING',(30,40))
    event('LEFTMOUSE','RELEASE',(30,40))
    assert tool.last_click is None
    # Releasing the button before Ctrl must record the snapped stroke.
    tool.mouse_strokes = []
    event('LEFTMOUSE')
    event('MOUSEMOVE','NOTHING',(30,160),ctrl=True)
    event('LEFTMOUSE','RELEASE',(30,160),ctrl=True)
    assert tool.mouse_strokes and tool.mouse_strokes[-1][0]=='shift'
    before = tool.mouse_strokes[-1][1]
    event('LEFTMOUSE')
    event('LEFTMOUSE','RELEASE')
    event('LEFTMOUSE','DOUBLE_CLICK')
    assert tool.shift==before
    event('LEFTMOUSE','RELEASE')
    tool.restore_settings(baseline)
    tool.refresh_shape()
    # Shift-LMB uses a clicked handle on a fresh stage.
    h=tool.handles(context)['inset']
    origin=h[0]+h[1]*35
    event('LEFTMOUSE',point=origin,shift=True)
    assert len(tool.previous_stages)==1 and tool.handle_drag[0]=='inset'
    event('MOUSEMOVE','NOTHING',origin+h[1]*20,shift=True)
    assert tool.inset<0 and tool.shift==0
    event('LEFTMOUSE','RELEASE',origin+h[1]*20,shift=True)
    # All Stages uses the same sign and direction.
    before=[s[-1][0] for s in tool.previous_stages]+[tool.inset]
    event('SPACE')
    origin=Vector((30,40))
    direction=tool.handles(context)['inset'][1]
    event('LEFTMOUSE',point=origin)
    event('MOUSEMOVE','NOTHING',origin+direction*20)
    event('LEFTMOUSE','RELEASE',origin+direction*20)
    event('SPACE','RELEASE')
    after=[s[-1][0] for s in tool.previous_stages]+[tool.inset]
    assert after[0]<before[0] and math.isclose(after[0]-before[0],after[1]-before[1],abs_tol=1e-5)
    # Detailed selection and cage gestures run in check_polygon_stage_selection.py.
    tool.cleanup()
    # Changing out of the legacy immediate mode waits for a new press.
    prefs.polygon_bevel_drag_direction='MODO'
    prefs.polygon_bevel_direction_lock=True
    tool=invoke()
    prefs.polygon_bevel_drag_direction='GIZMO'
    event('MOUSEMOVE','NOTHING',(90,100))
    assert tool.axis is None and tool.drag is None and not tool.has_value
    tool.cleanup()
    yield


steps=run()
def tick():
    try:
        window=bpy.context.window_manager.windows[0]
        area=next(a for a in window.screen.areas if a.type=='VIEW_3D')
        region=next(r for r in area.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=window,area=area,region=region):
            next(steps)
    except StopIteration:
        print('POLYGON DRAG DIRECTIONS PASSED',flush=True)
        os._exit(0)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
    return .3

bpy.app.timers.register(tick,first_interval=1)

"""Disposable GUI: grouped drawing, picking, key lifetime and preserved edit scope."""
import math
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
errors, draws = [], set()


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly, edge_bevel as edge, bevel_gizmo_groups as groups
    from modest_bevel.bevel_viewport import BevelViewport
    from modest_bevel.bevel_gestures import gizmo_scale
    from tests.bevel_fixture import enable_features
    prefs = bpy.context.preferences.addons['modest_bevel'].preferences
    enable_features(prefs)
    prefs.polygon_bevel_drag_direction = 'MODO'
    original_draw = BevelViewport.draw_handles

    def checked_draw(self):
        try:
            original_draw(self)
            current = groups.state(self)
            if current:
                draws.add(current.name)
        except Exception:
            errors.append(traceback.format_exc())
    BevelViewport.draw_handles = checked_draw
    context = bpy.context
    bpy.ops.mesh.primitive_plane_add()
    bpy.ops.object.mode_set(mode='EDIT')
    context.tool_settings.mesh_select_mode = (False, False, True)
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(poly._sessions.values()))
    tool.shift, tool.segments = .4, 5
    tool.refresh_shape()

    def send(key, value='PRESS', point=(30, 40), outside=False, **mods):
        r = tool.region
        x, y = point
        if outside:
            x = r.width+10
        data = dict(type=key, value=value, mouse_x=r.x+x, mouse_y=r.y+y,
                    mouse_region_x=x, mouse_region_y=y, ctrl=False, shift=False,
                    alt=False, oskey=False, is_repeat=False, ascii='')
        data.update(mods)
        result = tool.modal(context, SimpleNamespace(**data))
        assert 'CANCELLED' not in result, (key, result)
        return result

    def tap(key, **mods):
        send(key, **mods)
        send(key, 'RELEASE', **mods)

    def current_layout():
        return groups.layout(tool, context, tool.handles(context), gizmo_scale(context))

    def marker(action):
        group = current_layout()
        control = next(c for c in group.controls if c.action == action)
        point = control.markers[0]
        assert groups.pick(group, point, gizmo_scale(context)) == action
        return point.copy()

    baseline = tool.settings()
    for key, name, action in (('D','PROFILE','profile'),('F','PROFILE','profile_bias'),
                              ('S','SPACING','segment_bias'),('C','SPACING','mirrored_bias'),
                              ('T','TWIST','twist'),('V','BEND','bend_angle'),('Z','BEND','bend_direction')):
        tool.restore_settings(baseline)
        tool.refresh_shape()
        send(key)
        assert groups.state(tool).name == name and groups.state(tool).active == action
        for control in current_layout().controls:
            marker(control.action)
        send(key, 'RELEASE')
        assert tool.adjustment.latched and groups.state(tool).name == name
        yield  # Exercise real POST_PIXEL drawing, including AA and labels.
        capture = os.environ.get('MODEST_GIZMO_CAPTURE_DIR')
        if capture:
            path = Path(capture)
            path.mkdir(parents=True, exist_ok=True)
            bpy.ops.screen.screenshot(filepath=str(path / (action+'.png')))
        send('LEFTMOUSE', point=(15, 15))
        send('LEFTMOUSE', 'RELEASE', point=(15, 15))
        assert groups.state(tool) is None
        assert tool.gizmo_anchor is None

    # Clicking a sibling changes the property while retaining held-key semantics.
    send('V')
    send('MOUSEMOVE', 'NOTHING', point=(70,40))
    angle = tool.bend_angle
    anchor = tool.gizmo_anchor.copy()
    point = marker('bend_direction')
    send('LEFTMOUSE', point=point)
    assert groups.state(tool).active == 'bend_direction'
    assert tool.gizmo_anchor == anchor
    send('MOUSEMOVE', 'NOTHING', point=point+Vector((25,0)))
    direction = tool.bend_direction
    send('LEFTMOUSE', 'RELEASE', point=point+Vector((25,0)))
    assert groups.state(tool) is None and direction != 0 and tool.bend_angle == angle
    send('V','RELEASE')  # Release the old held key after the new mouse gesture.
    assert not tool.gizmo_ignored_releases and poly._sessions
    tap('Z', ctrl=True)
    assert tool.bend_direction == 0 and tool.bend_angle == angle
    tap('Z', ctrl=True, shift=True)
    assert math.isclose(tool.bend_direction, direction)

    # Selected-stage and All Stages handles use the same scope as their keys.
    tap('R')
    tap('UP_ARROW', shift=True)
    selected = tool.walking_scope()
    tap('D')
    assert groups.state(tool).scope.startswith('Stages')
    point = marker('profile_bias')
    send('LEFTMOUSE', point=point)
    send('MOUSEMOVE','NOTHING',point=point+Vector((25,0)))
    send('LEFTMOUSE','RELEASE',point=point+Vector((25,0)))
    assert tool.walking_scope() == selected
    states = tool.selection_snapshot()['effective']
    assert all(s[4][8] > 0 for s in states), states
    tap('DOWN_ARROW')
    assert not tool.stage_selection.active
    send('SPACE')
    tap('S')
    assert groups.state(tool).scope == 'All stages'
    point = marker('mirrored_bias')
    send('LEFTMOUSE', point=point)
    send('MOUSEMOVE','NOTHING',point=point+Vector((25,0)))
    send('LEFTMOUSE','RELEASE',point=point+Vector((25,0)))
    states = tool.selection_snapshot()['effective']
    assert all(s[4][17] > 0 for s in states), states
    send('SPACE','RELEASE')

    # A click on Segments switches to count without firing RMB Apply.
    tap('S')
    point = marker('segments')
    send('LEFTMOUSE', point=point)
    send('LEFTMOUSE','RELEASE', point=point)
    assert poly._sessions and tool.apply_timer is None and groups.state(tool) is None
    # The same control can be dragged, then undone as one change.
    tap('S')
    counts = tool.selected_counts()
    point = marker('segments')
    send('LEFTMOUSE', point=point)
    send('MOUSEMOVE','NOTHING',point=point+Vector((40*gizmo_scale(context),0)))
    send('LEFTMOUSE','RELEASE',point=point+Vector((40*gizmo_scale(context),0)))
    assert tool.segments > counts[0]
    tap('Z', ctrl=True)
    assert tool.segments == counts[0]
    # Captured mouse adjustment survives moving into another editor until release.
    tap('V')
    point = marker('bend_direction')
    send('LEFTMOUSE', point=point)
    send('MOUSEMOVE','NOTHING',outside=True)
    send('LEFTMOUSE','RELEASE',outside=True)
    assert tool.held_adjustment is None and tool.gizmo_mouse_action is None
    tool.cleanup()

    # Group picking uses action bindings, not the physical letter defaults.
    prefs.bevel_key_bend_angle = 'H'
    prefs.bevel_key_bend_direction = 'J'
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(poly._sessions.values()))
    tool.shift, tool.segments = .4, 5
    tool.refresh_shape()
    send('H')
    point = marker('bend_direction')
    send('LEFTMOUSE', point=point)
    send('MOUSEMOVE','NOTHING',point=point+Vector((25,0)))
    send('LEFTMOUSE','RELEASE',point=point+Vector((25,0)))
    send('H','RELEASE')
    assert tool.bend_direction and not tool.gizmo_ignored_releases
    assert tool.shortcut_labels['bend_direction'] == 'J'
    tool.cleanup()

    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.mesh.primitive_cube_add()
    bpy.ops.object.mode_set(mode='EDIT')
    for mode, name in (((False,True,False),'edge'), ((True,False,False),'vertex')):
        context.tool_settings.mesh_select_mode = mode
        bpy.ops.mesh.select_all(action='SELECT')
        assert getattr(bpy.ops.mesh,'modestbevel_'+name+'_bevel')('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
        tool = next(iter(edge._active.values()))
        tool.amount, tool.edge_bevel_segments = .15, 4
        tool.refresh()
        tap('D')
        assert groups.state(tool).actions == ('profile',)
        yield
        point = marker('profile')
        send('LEFTMOUSE', point=point)
        send('MOUSEMOVE','NOTHING',point=point+Vector((20,0)))
        send('LEFTMOUSE','RELEASE',point=point+Vector((20,0)))
        assert groups.state(tool) is None
        send('RIGHTMOUSE')
        assert groups.state(tool).name == 'SPACING'
        if name == 'edge':
            send('MOUSEMOVE','NOTHING',point=(30,80))
            assert groups.state(tool).name == 'BEVEL' and groups.state(tool).active == 'support'
            yield
        send('RIGHTMOUSE','RELEASE',point=(30,80))
        tool.cleanup()
    assert not errors, errors
    assert {'PROFILE','SPACING','TWIST','BEND','BEVEL'} <= draws, draws
    BevelViewport.draw_handles = original_draw
    print('GROUPED GIZMOS PASSED', flush=True)


steps = run()


def tick():
    try:
        window = bpy.context.window_manager.windows[0]
        area = next(a for a in window.screen.areas if a.type == 'VIEW_3D')
        region = next(r for r in area.regions if r.type == 'WINDOW')
        if not globals().get('ready', False):
            globals()['ready'] = True
            window.event_simulate(type='ESC', value='PRESS')
            window.event_simulate(type='ESC', value='RELEASE')
            window.cursor_warp(region.x+100, region.y+100)
            return .3
        with bpy.context.temp_override(window=window, area=area, region=region):
            next(steps)
    except StopIteration:
        os._exit(0)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
    return .2


bpy.app.timers.register(tick, first_interval=1)

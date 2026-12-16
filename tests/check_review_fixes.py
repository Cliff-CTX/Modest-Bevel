"""Disposable GUI regressions for sensitivity, preview transforms and feature lifetime."""
import math
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly, edge_bevel as edge, bevel_gestures as controls
    from modest_bevel.bevel_bindings import translate
    from modest_bevel.bevel_stack_history import shelf
    prefs = bpy.context.preferences.addons['modest_bevel'].preferences
    from tests.bevel_fixture import enable_features
    enable_features(prefs)
    prefs.automatic_update_checks = False
    prefs.polygon_bevel_drag_direction = 'MODO'
    context = bpy.context

    def start(kind='polygon'):
        if context.mode == 'EDIT_MESH':
            bpy.ops.object.mode_set(mode='OBJECT')
        if kind == 'polygon':
            bpy.ops.mesh.primitive_plane_add()
        else:
            bpy.ops.mesh.primitive_cube_add()
        bpy.ops.object.mode_set(mode='EDIT')
        context.tool_settings.mesh_select_mode = {'polygon': (False, False, True),
                                                'edge': (False, True, False),
                                                'vertex': (True, False, False)}[kind]
        assert getattr(bpy.ops.mesh, 'modestbevel_' + kind + '_bevel')('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
        return next(iter(poly._sessions.values() if kind == 'polygon' else edge._active.values()))

    def event(tool, key, value='PRESS', x=40, outside=False, **mods):
        region = tool.region
        mx = region.x + (region.width+10 if outside else x)
        data = dict(type=key, value=value, mouse_x=mx, mouse_y=region.y+40,
                    mouse_region_x=mx-region.x, mouse_region_y=40, ctrl=False,
                    shift=False, alt=False, oskey=False, is_repeat=False, ascii='')
        data.update(mods)
        return tool.modal(context, SimpleNamespace(**data))

    def tap(tool, key, **mods):
        result = event(tool, key, **mods)
        event(tool, key, 'RELEASE', **mods)
        return result

    # Identical screen motion scales linearly for Profile in every supported scope.
    for scope in ('polygon', 'selected', 'all', 'edge', 'vertex'):
        values = []
        for sensitivity in (100, 50, 200):
            prefs.bevel_sensitivity = sensitivity
            tool = start(scope if scope in {'edge', 'vertex'} else 'polygon')
            if scope in {'edge', 'vertex'}:
                tool.amount = .15
                tool.edge_bevel_segments = 4
                tool.refresh()
                initial = tool.edge_bevel_profile
            else:
                tool.shift, tool.segments = .5, 4
                tool.refresh_shape()
                if scope in {'selected', 'all'}:
                    tap(tool, 'R')
                if scope == 'selected':
                    tap(tool, 'UP_ARROW', shift=True)
                elif scope == 'all':
                    event(tool, 'SPACE')
                initial = tool.profile
            event(tool, 'D')
            event(tool, 'MOUSEMOVE', 'NOTHING', x=60)
            event(tool, 'D', 'RELEASE', x=60)
            if scope == 'all':
                event(tool, 'SPACE', 'RELEASE')
            value = tool.edge_bevel_profile if scope in {'edge', 'vertex'} else tool.profile
            values.append(value-initial)
            tool.cleanup()
        assert not math.isclose(values[0], 0, abs_tol=1e-8), scope
        assert math.isclose(values[1]/values[0], .5, rel_tol=1e-5), (scope, values)
        assert math.isclose(values[2]/values[0], 2., rel_tol=1e-5), (scope, values)
        print('SENSITIVITY', scope, values, flush=True)
    prefs.bevel_sensitivity = 100

    # All cached world-space batches must follow external transforms, including prefixes.
    tool = start()
    tool.shift = .3
    tool.refresh_shape()
    tap(tool, 'R')
    tool.shift = .4
    tool.refresh_shape()
    tool.checkpoint()
    state, history, position = tool.settings(), tuple(tool.history), tool.history_pos
    surface, prefix = tool.surface, tool.stage_batches[-1][1]
    assert event(tool, 'MOUSEMOVE', 'NOTHING', outside=True) == {'PASS_THROUGH'}
    tool.obj.location.x += 3
    tool.obj.rotation_euler.y += .2
    tool.obj.scale *= 1.2
    context.view_layer.update()
    assert event(tool, 'MOUSEMOVE', 'NOTHING') == {'RUNNING_MODAL'}
    assert tool.surface is not surface and tool.stage_batches[-1][1] is not prefix
    assert tool.preview_matrix == tool.obj.matrix_world
    assert tool.settings() == state and tuple(tool.history) == history and tool.history_pos == position
    surface = tool.surface
    event(tool, 'MOUSEMOVE', 'NOTHING', outside=True)
    event(tool, 'MOUSEMOVE', 'NOTHING')
    assert tool.surface is surface, 'An unchanged raw preview was needlessly rebuilt'

    # Existing flags, bindings, menus/numeric eligibility and history gesture stay in sync.
    shelf.entries.clear()
    shelf.remember(tool.stack_recipe(context))
    for name in controls.FEATURE_ACTIONS:
        setattr(prefs, 'bevel_enable_' + name, False)
    prefs.bevel_enable_support = prefs.bevel_enable_stack_history = False
    prefs.bevel_history_modifier = 'ALT'
    prefs.bevel_key_twist = 'J'
    tap(tool, 'UP_ARROW')
    assert tool.stage_selection.active
    for name in controls.FEATURE_ACTIONS:
        assert controls.feature_enabled(context, name, tool)
    assert tool.numeric_allowed(context, 'twist', False)
    assert event(tool, 'WHEELDOWNMOUSE', shift=True) == {'RUNNING_MODAL'}
    assert tool.stack_current is not None
    tap(tool, 'ESC')
    assert tool.stack_current is None
    tool.cleanup()
    for kind in ('polygon', 'edge', 'vertex'):
        tool = start(kind)
        assert not tool.numeric_allowed(context, 'twist' if kind == 'polygon' else 'edge_bevel_profile', False)
        assert not tool.key_actions
        assert not controls.feature_enabled(context, 'support', tool)
        assert not controls.feature_enabled(context, 'stack_history', tool)
        prefs.bevel_enable_profile = True
        assert not controls.feature_enabled(context, 'profile', tool), 'A live preference changed an active session'
        prefs.bevel_enable_profile = False
        tool.cleanup()
    # A new enabled session gets the new modifier and binding.
    prefs.bevel_enable_twist = prefs.bevel_enable_stack_history = True
    tool = start()
    e = SimpleNamespace(type='J', value='PRESS', ctrl=False)
    assert translate(tool, e).type == 'T'
    assert tool.history_modifier == 'ALT'
    assert event(tool, 'WHEELDOWNMOUSE', shift=True) == {'PASS_THROUGH'}
    event(tool, 'WHEELDOWNMOUSE', alt=True)
    assert tool.stack_current is not None
    tool.leave_stack_history()
    tool.cleanup()
    print('REVIEW FIXES PASSED', flush=True)


def start():
    try:
        window = bpy.context.window_manager.windows[0]
        area = next(a for a in window.screen.areas if a.type == 'VIEW_3D')
        region = next(r for r in area.regions if r.type == 'WINDOW')
        with bpy.context.temp_override(window=window, area=area, region=region):
            run()
        os._exit(0)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)


bpy.app.timers.register(start, first_interval=1)

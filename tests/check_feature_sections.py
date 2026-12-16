"""Disposable GUI: feature switches preserve recipes and share controls across tools."""
import inspect
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
errors, draws = [], []


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import bevel_gestures as controls, polygon_bevel as poly, edge_bevel as edge
    from modest_bevel.bevel_bindings import translate, assign
    prefs = bpy.context.preferences.addons['modest_bevel'].preferences
    from tests.bevel_fixture import enable_features
    enable_features(prefs)
    prefs.automatic_update_checks = False
    # Fully expand actual Blender panels, including disabled feature contents.
    for module, names in ((controls, ('feature_section', 'draw_features', 'draw_shortcuts',
                                      'draw_appearance_preferences', 'draw_value_preferences')),
                          (edge, ('draw_defaults',))):
        for name in names:
            exec(inspect.getsource(getattr(module, name)).replace('default_closed=True', 'default_closed=False'),
                 module.__dict__)

    class MODESTBEVEL_PT_feature_test(bpy.types.Panel):
        bl_label = 'Feature Sections'
        bl_space_type = 'VIEW_3D'
        bl_region_type = 'UI'
        bl_category = 'Item'

        def draw(self, context):
            try:
                controls.draw_features(self.layout, prefs, context)
                controls.draw_appearance_preferences(self.layout, prefs)
                controls.draw_value_preferences(self.layout, prefs)
                draws.append(True)
            except Exception:
                errors.append(traceback.format_exc())

    bpy.utils.register_class(MODESTBEVEL_PT_feature_test)
    context = bpy.context
    context.area.spaces.active.show_region_ui = True
    bpy.ops.mesh.primitive_plane_add()
    bpy.ops.object.mode_set(mode='EDIT')
    context.tool_settings.mesh_select_mode = (False, False, True)
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(poly._sessions.values()))
    tool.shift, tool.segments, tool.twist, tool.profile = .5, 4, .2, .1
    tool.refresh_shape()
    before = tool.settings()
    for feature in controls.FEATURE_ACTIONS:
        setattr(prefs, 'bevel_enable_' + feature, False)
    prefs.bevel_enable_support = False
    prefs.bevel_enable_snapping = False
    assign(prefs, 'twist', 'J')
    controls.read_shortcuts(tool, prefs)
    assert tool.settings() == before, 'Disabling controls changed the recipe'
    assert not tool.key_actions
    assert 'twist' not in tool.physical_actions
    assert tool.snap_modifier == 'NONE'
    e = SimpleNamespace(type='J', value='PRESS', ctrl=False)
    assert translate(tool, e).type != 'T', 'Disabled remapped shortcut was captured'
    for prop in ('profile', 'twist', 'bend_angle', 'bend_direction', 'profile_bias',
                 'segment_bias', 'mirrored_bias'):
        assert not tool.numeric_allowed(context, prop, False), prop
    assert tool.numeric_allowed(context, 'shift', False)
    assert not tool.numeric_allowed(context, 'shift', True)
    prefs.bevel_sensitivity = 100
    unit = tool.local_units_per_pixel(context)
    prefs.bevel_sensitivity = 50
    assert abs(tool.local_units_per_pixel(context) / unit - .5) < 1e-6
    prefs.bevel_snap_distance, prefs.bevel_snap_factor, prefs.bevel_snap_angle = .25, .2, .1
    assert controls.snapped(context, 'shift', .36) == .25
    assert abs(controls.snapped(context, 'profile_bias', .31) - .4) < 1e-6
    assert abs(controls.snapped(context, 'twist', .16) - .2) < 1e-6
    tool.finish(context, False)

    # Edge and vertex use the same profile toggle and safe core lifecycle.
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.mesh.primitive_cube_add()
    bpy.ops.object.mode_set(mode='EDIT')
    for mode, name in (((False, True, False), 'edge'), ((True, False, False), 'vertex')):
        context.tool_settings.mesh_select_mode = mode
        bpy.ops.mesh.select_all(action='SELECT')
        assert getattr(bpy.ops.mesh, 'modestbevel_' + name + '_bevel')('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
        tool = next(iter(edge._active.values()))
        assert not tool.numeric_allowed(context, 'edge_bevel_profile', False)
        assert not tool.numeric_allowed(context, 'miter_offset', False)
        assert 'shift' not in tool.handles(context)
        assert tool.snap_modifier == 'NONE'
        tool.cleanup()
    context.area.tag_redraw()

    def finish():
        try:
            assert draws and not errors, (draws, errors)
            print('FEATURE SECTIONS PASSED', flush=True)
            os._exit(0)
        except Exception:
            traceback.print_exc()
            sys.stderr.flush()
            os._exit(1)
    bpy.app.timers.register(finish, first_interval=1)


def start():
    try:
        window = bpy.context.window_manager.windows[0]
        area = next(a for a in window.screen.areas if a.type == 'VIEW_3D')
        region = next(r for r in area.regions if r.type == 'WINDOW')
        with bpy.context.temp_override(window=window, area=area, region=region):
            run()
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)


bpy.app.timers.register(start, first_interval=1)

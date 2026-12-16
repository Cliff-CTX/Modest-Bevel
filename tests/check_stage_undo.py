"""Disposable GUI regression: Undo an earlier-stage edit with an empty newest stage."""
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def run(stage_count):
    if 'modest_bevel' not in bpy.context.preferences.addons:
        bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly
    prefs = bpy.context.preferences.addons['modest_bevel'].preferences
    from tests.bevel_fixture import enable_features
    enable_features(prefs)
    prefs.automatic_update_checks = False
    prefs.bevel_controls = 'PRO'
    if bpy.context.mode == 'EDIT_MESH':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.mesh.primitive_plane_add()
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.context.tool_settings.mesh_select_mode = (False, False, True)
    context = bpy.context
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(poly._sessions.values()))

    def send(key, value='PRESS', x=40, **mods):
        r = context.region
        data = dict(type=key, value=value, mouse_x=r.x+x, mouse_y=r.y+40,
            mouse_region_x=x, mouse_region_y=40, ctrl=False, shift=False,
            alt=False, oskey=False, is_repeat=False, ascii='')
        data.update(mods)
        result = tool.modal(context, SimpleNamespace(**data))
        assert 'CANCELLED' not in result, (key, result)

    def tap(key, **mods):
        send(key, **mods)
        send(key, 'RELEASE', **mods)

    def states():
        return poly.resolved_stages([h[-1] for h in tool.previous_stages]+[tool.settings()])

    for i in range(stage_count):
        tool.shift = .5
        tool.segments = 4
        tool.refresh_shape()
        if i < stage_count-1:
            tap('R')
    tap('LEFTMOUSE', shift=True)  # Start a fresh, empty stage.
    tap('UP_ARROW')
    if stage_count > 1:
        tap('UP_ARROW', shift=True)
    assert not tool.has_value and tool.stage_selection.active
    baseline = states()
    selection = tool.walking_scope()
    tap('D')
    send('MOUSEMOVE', 'NOTHING', x=90)
    tap('D', x=90)
    shaped = states()
    assert shaped != baseline and tool.active_stage_outline
    assert tool.active_stage_surface
    if stage_count > 1:
        assert tool.span_surface
    tap('Z', ctrl=True)
    assert states() == baseline, 'One Undo must revert the selected-stage adjustment'
    assert tool.walking_scope() == selection
    assert tool.active_stage_outline, 'Undo lost the selected-stage highlight'
    assert tool.active_stage_surface, 'Undo lost the selected-stage face tint'
    tap('Z', ctrl=True, shift=True)
    assert states() == shaped, 'One Redo must restore the selected-stage adjustment'
    assert tool.active_stage_outline and tool.active_stage_surface
    # Crossing stage boundaries must remain a reversible history traversal.
    for _ in range(12):
        tap('Z', ctrl=True)
    assert not tool.previous_stages and not tool.has_value
    for _ in range(12):
        tap('Z', ctrl=True, shift=True)
    assert states() == shaped, 'Full Undo/Redo changed the stage history'
    tool.cleanup()


def tick():
    try:
        w = bpy.context.window_manager.windows[0]
        a = next(a for a in w.screen.areas if a.type == 'VIEW_3D')
        r = next(r for r in a.regions if r.type == 'WINDOW')
        with bpy.context.temp_override(window=w, area=a, region=r):
            for stage_count in (1, 3):
                run(stage_count)
        print('STAGE UNDO PASSED', flush=True)
        os._exit(0)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)


bpy.app.timers.register(tick, first_interval=1)

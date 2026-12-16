"""Disposable GUI: browse, restore, adopt and undo multi-stage recipes."""
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy
import bmesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly, bevel_numbers
    from modest_bevel.bevel_stack_history import shelf
    prefs = bpy.context.preferences.addons['modest_bevel'].preferences
    from tests.bevel_fixture import enable_features
    enable_features(prefs)
    prefs.automatic_update_checks = False
    prefs.polygon_bevel_drag_direction = 'MODO'
    prefs.bevel_enable_stack_history = True
    shelf.entries.clear()
    context = bpy.context
    bpy.ops.mesh.primitive_plane_add()
    bpy.ops.object.mode_set(mode='EDIT')
    context.tool_settings.mesh_select_mode = (False, False, True)
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(poly._sessions.values()))

    def send(key, value='PRESS', x=40, y=40, **mods):
        region = context.region
        data = dict(type=key, value=value, mouse_x=region.x+x, mouse_y=region.y+y,
                    mouse_region_x=x, mouse_region_y=y, ctrl=False, shift=False,
                    alt=False, oskey=False, is_repeat=False, ascii='')
        data.update(mods)
        result = tool.modal(context, SimpleNamespace(**data))
        assert 'CANCELLED' not in result or key == 'ESC', (key, result)
        return result

    def tap(key, **mods):
        send(key, **mods)
        send(key, 'RELEASE', **mods)

    def down():
        send('WHEELDOWNMOUSE', shift=True)

    def up():
        send('WHEELUPMOUSE', shift=True)

    def shape(amount, count):
        tool.shift, tool.inset, tool.segments = amount, .04, count
        tool.refresh_shape()
        tool.checkpoint()

    # Distinct one-, two-, and three-stage recipes on one source face.
    for i in range(3):
        shape(.3 + i*.1, 3 + i)
        shelf.remember(tool.stack_recipe(context))
        if i < 2:
            tap('R')
    entries = tuple(shelf.entries)
    assert [len(r.stages) for r in entries] == [3, 2, 1]
    assert send('WHEELDOWNMOUSE') == {'PASS_THROUGH'}
    tap('UP_ARROW')
    tap('UP_ARROW', shift=True)
    current = tool.settings()
    current_stages = tool.stack_states()
    current_selection = (tool.stage_selection.cursor, tool.stage_selection.anchor)
    history = tuple(tool.history)
    history_pos = tool.history_pos
    strokes = list(getattr(tool, 'mouse_strokes', []))
    mesh_before = (len(bmesh.from_edit_mesh(tool.mesh).verts), len(bmesh.from_edit_mesh(tool.mesh).faces))

    up()  # Current is the hard top; no wrapping.
    assert tool.stack_current is None
    for expected in (1, 2, 3, 3):
        down()
        assert tool.stack_position == expected
        assert len(tool.stack_states()) == len(entries[expected-1].stages)
        assert not tool.stage_selection.active
        assert tuple(shelf.entries) == entries, 'Browsing changed shelf order'
        assert (len(bmesh.from_edit_mesh(tool.mesh).verts), len(bmesh.from_edit_mesh(tool.mesh).faces)) == mesh_before
    for _ in range(3):
        up()
    assert tool.stack_current is None
    assert tool.settings() == current and tool.stack_states() == current_stages
    assert (tool.stage_selection.cursor, tool.stage_selection.anchor) == current_selection
    assert tuple(tool.history) == history and tool.history_pos == history_pos
    assert getattr(tool, 'mouse_strokes', []) == strokes
    down(); down()
    tap('ESC')
    assert tool.stack_current is None and tool.settings() == current
    assert poly._sessions, 'Esc browsing cancelled the bevel'

    # An edit adopts a recipe: undo edit, then adoption, then redo both.
    down(); down(); down()
    recalled = tool.stack_states()
    tap('T')
    send('MOUSEMOVE', 'NOTHING', x=85)
    tap('T', x=85)
    edited = tool.stack_states()
    assert edited != recalled and tool.stack_current is None
    assert not any(r.key == tool.stack_recipe(context).key for r in shelf.entries)
    assert any(len(r.stages) == 3 for r in shelf.entries), 'Displaced Current not saved'
    tap('Z', ctrl=True)
    assert tool.stack_states() == recalled, 'First Undo must undo only the edit'
    tap('Z', ctrl=True)
    assert tool.stack_states() == current_stages, 'Second Undo must undo adoption'
    assert (tool.stage_selection.cursor, tool.stage_selection.anchor) == current_selection
    tap('Z', ctrl=True, shift=True)
    assert tool.stack_states() == recalled
    tap('Z', ctrl=True, shift=True)
    assert tool.stack_states() == edited

    # Undo during browsing restores Current and acts on it in one press.
    down()
    tap('Z', ctrl=True)
    assert tool.stack_current is None and tool.stack_states() == recalled
    down()
    tap('Z', ctrl=True, shift=True)
    assert tool.stack_current is None and tool.stack_states() == edited

    # Stage removal after adopting a one-stage recipe reaches an empty source,
    # rather than jumping into the displaced Current's unrelated prefix.
    tap('BACK_SPACE')
    assert not tool.stack_states(), 'Backspace did not remove the adopted stage'
    tap('Z', ctrl=True)
    assert tool.stack_states() == edited
    tap('Z', ctrl=True, shift=True)
    assert not tool.stack_states()
    tap('Z', ctrl=True)
    assert tool.stack_states() == edited

    # No wheel browsing while a gesture or number input is active.
    send('T')
    send('MOUSEMOVE', 'NOTHING', x=70)
    down()
    assert tool.stack_current is None
    send('T', 'RELEASE', x=70)
    bevel_numbers.begin(tool, context, 'shift')
    down()
    assert tool.stack_current is None and tool.numeric_entry
    bevel_numbers.close(tool, False)

    # Feature/modifier edits apply next invocation, not halfway through browsing.
    prefs.bevel_history_modifier = 'ALT'
    assert send('WHEELDOWNMOUSE', alt=True) == {'PASS_THROUGH'}
    down()
    assert tool.stack_current is not None
    tap('ESC')
    prefs.bevel_enable_stack_history = False
    down()
    assert tool.stack_current is not None
    tap('ESC')
    prefs.bevel_enable_stack_history = True
    prefs.bevel_history_modifier = 'SHIFT'

    # Apply an untouched historical preview, including its whole prefix.
    down(); down()
    recipe = tool.stack_recipe(context)
    expected = tool.original.copy()
    caps = poly.selected(expected)
    for inset, shift, segments, individual, options, _ in tool.stack_states():
        poly.bevel(expected, caps, inset, shift, individual, segments, options)
    expected_coords = sorted(tuple(round(v,5) for v in vertex.co) for vertex in expected.verts)
    expected.free()
    result = send('RET')
    assert result == {'FINISHED'} and not poly._sessions
    assert shelf.entries[0].key == recipe.key
    bm = bmesh.from_edit_mesh(context.edit_object.data)
    assert sorted(tuple(round(v,5) for v in vertex.co) for vertex in bm.verts) == expected_coords
    assert not any(name.startswith('.modestbevel') for name in bm.faces.layers.int.keys())
    # Native geometry Undo does not erase the Python recipe shelf.
    saved = tuple(shelf.entries)
    bpy.ops.ed.undo()
    assert tuple(shelf.entries) == saved
    # Recalled material names remap existing slots; disabled controls still
    # preserve the saved geometry. Missing names inherit without adding slots.
    if context.mode == 'EDIT_MESH':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.mesh.primitive_plane_add()
    material = bpy.data.materials.new('Recipe Walls')
    context.object.data.materials.append(material)
    bpy.ops.object.mode_set(mode='EDIT')
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(poly._sessions.values()))
    tool.wall_material = 0
    tool.twist = .2
    shape(.4, 4)
    material_recipe = tool.stack_recipe(context)
    shelf.remember(material_recipe)
    tool.finish(context, False)
    count = len(shelf.entries)
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.mesh.primitive_plane_add()
    context.object.data.materials.append(bpy.data.materials.new('Other'))
    context.object.data.materials.append(material)
    bpy.ops.object.mode_set(mode='EDIT')
    prefs.bevel_enable_twist = False
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(poly._sessions.values()))
    down()
    assert tool.wall_material == 1 and tool.twist != 0
    assert not prefs.bevel_enable_twist
    assert len(context.object.material_slots) == 2
    tap('ESC')  # Empty Current restored; no history entry.
    assert not tool.stack_states() and len(shelf.entries) == count
    assert send('ESC') == {'CANCELLED'} and len(shelf.entries) == count
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.mesh.primitive_plane_add()
    bpy.ops.object.mode_set(mode='EDIT')
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(poly._sessions.values()))
    down()
    assert tool.wall_material == -1 and 'material unavailable' in tool.action_hint
    assert not context.object.material_slots
    tool.leave_stack_history()
    tool.cleanup()
    # Resolve selected-span changes exactly once before saving a recipe.
    prefs.bevel_enable_twist = True
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(poly._sessions.values()))
    for i in range(3):
        shape(.3, 5)
        if i < 2:
            tap('R')
    tap('UP_ARROW')
    tap('UP_ARROW', shift=True)
    tool.change_chain(tool.selection_snapshot(), 'profile', .08)
    tool.change_chain(tool.selection_snapshot(), 'segment_bias', .4)
    tool.change_chain(tool.selection_snapshot(), 'mirrored_bias', -.3)
    raw_states = poly.resolved_stages([h[-1] for h in tool.previous_stages]+[tool.settings()])
    recipe = tool.stack_recipe(context)
    decoded, _ = recipe.decode(tool.stack_option_names, [], context.scene.unit_settings.scale_length)
    def positions(states):
        mesh = tool.original.copy()
        caps = poly.selected(mesh)
        for inset, shift, segments, individual, options, _ in states:
            poly.bevel(mesh, caps, inset, shift, individual, segments, options)
        points = sorted(tuple(round(value,5) for value in v.co) for v in mesh.verts)
        mesh.free()
        return points
    assert positions(raw_states) == positions(decoded), 'Span contribution was lost or applied twice'
    expected = positions(raw_states)
    shelf.remember(recipe)
    tool.cleanup()
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(poly._sessions.values()))
    down()
    assert not tool.stage_selection.active and len(tool.stack_states()) == 3
    assert positions(tool.stack_states()) == expected
    assert send('RET') == {'FINISHED'}
    bm = bmesh.from_edit_mesh(context.edit_object.data)
    assert sorted(tuple(round(value,5) for value in v.co) for v in bm.verts) == expected
    print('STACK HISTORY PASSED', flush=True)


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

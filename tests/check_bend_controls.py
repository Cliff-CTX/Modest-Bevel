"""Disposable GUI regression for bend scopes, numbers, reset and shared bindings."""
import math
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
    from modest_bevel import polygon_bevel as poly, edge_bevel, bevel_numbers
    from modest_bevel.bevel_bindings import bindings
    prefs = bpy.context.preferences.addons['modest_bevel'].preferences
    from tests.bevel_fixture import enable_features
    enable_features(prefs)
    prefs.automatic_update_checks = False
    prefs.bevel_controls = 'PRO'
    prefs.bevel_key_profile = 'G'
    prefs.bevel_key_repeat = 'H'
    prefs.bevel_key_previous_stage = 'PAGE_UP'
    prefs.bevel_key_next_stage = 'PAGE_DOWN'
    prefs.bevel_key_apply = 'Q'
    prefs.bevel_key_cancel = 'W'
    prefs.bevel_key_drag = 'BUTTON4MOUSE'
    prefs.bevel_key_segments = 'BUTTON5MOUSE'
    prefs.bevel_extend_modifier = 'CTRL'
    prefs.bevel_fresh_modifier = 'CTRL'
    assert bindings(prefs)['profile'] == 'G'
    assert len(set(bindings(prefs).values())) == len(bindings(prefs))
    bpy.ops.mesh.primitive_plane_add()
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.context.tool_settings.mesh_select_mode = (False, False, True)
    ctx = bpy.context
    bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')
    tool = next(iter(poly._sessions.values()))

    def send(key, value='PRESS', x=40, **mods):
        r = ctx.region
        data = dict(type=key,value=value,mouse_x=r.x+x,mouse_y=r.y+40,
            mouse_region_x=x,mouse_region_y=40,ctrl=False,alt=False,shift=False,
            oskey=False,is_repeat=False,ascii='')
        data.update(mods)
        return tool.modal(ctx, SimpleNamespace(**data))

    def tap(key, **mods):
        result = send(key, **mods)
        send(key, 'RELEASE', **mods)
        return result

    tool.shift = 1.
    tool.refresh_shape()
    assert prefs.polygon_bevel_bend_segments == 8
    for minimum, initial, expected in ((0,1,1),(30,2,24),(5,12,12),(6,3,6)):
        prefs.polygon_bevel_bend_segments = minimum
        tool.segments = initial
        tool.bend_angle = .2
        tool.refresh_shape()
        assert tool.segments == expected
        tool.bend_angle = 0
        tool.refresh_shape()
    prefs.polygon_bevel_bend_segments = 8
    tool.segments = 1
    tap('V')
    send('MOUSEMOVE','NOTHING',x=220)
    tap('V',x=220)
    assert math.isclose(tool.bend_angle, math.pi/2, abs_tol=1e-6)
    assert tool.segments == 8
    # Ctrl-Z stays Undo despite Z also being Center Bias.
    tap('Z',ctrl=True)
    assert not tool.bend_angle and tool.segments == 1
    tap('Z',ctrl=True,shift=True)
    assert math.isclose(tool.bend_angle, math.pi/2, abs_tol=1e-6) and tool.segments == 8
    send('BUTTON5MOUSE',x=200)
    send('MOUSEMOVE','NOTHING',x=74)
    send('BUTTON5MOUSE','RELEASE',x=74)
    assert tool.segments == 1 and tool.bend_angle, 'Manual segment reduction must remain in charge'
    # Double-tap owns the angle and its segment reset.
    tap('V'); tap('V')
    assert not tool.bend_angle and tool.segments == 1
    tap('V'); send('MOUSEMOVE','NOTHING',x=220); tap('V',x=220)
    count = len(tool.previous_stages)
    tap('R')  # The old physical repeat key must no longer repeat.
    assert len(tool.previous_stages) == count
    tap('H')
    assert len(tool.previous_stages) == count+1
    tool.bend_angle = 0.
    tool.shift = 2.
    tool.segments = 1
    tool.refresh_shape()
    send('T')
    send('MOUSEMOVE','NOTHING',x=80)
    local_twist = tool.twist
    send('SPACE',x=80)
    assert tool.chain_gesture and tool.twist == local_twist
    send('MOUSEMOVE','NOTHING',x=120)
    shared = tool.selection_snapshot()['effective']
    assert shared[0][4][poly.Option.TWIST] and tool.twist > local_twist
    send('SPACE','RELEASE',x=120)
    assert tool.held_adjustment and tool.selection_snapshot()['effective'] == shared
    send('MOUSEMOVE','NOTHING',x=160)
    send('T','RELEASE',x=160)
    assert tool.twist > shared[-1][4][poly.Option.TWIST]
    assert tool.selection_snapshot()['effective'][0] == shared[0]
    for _ in range(3):
        tap('Z',ctrl=True)
    assert not tool.twist and not tool.selection_snapshot()['effective'][0][4][poly.Option.TWIST]
    send('V')
    send('SPACE')
    baseline = tool.selection_snapshot()['effective']
    send('MOUSEMOVE','NOTHING',x=110)
    moved = tool.selection_snapshot()['effective']
    delta = math.radians(35)
    assert math.isclose(moved[0][4][26], baseline[0][4][26] + delta/3, abs_tol=1e-6)
    assert math.isclose(moved[1][4][26], baseline[1][4][26] + 2*delta/3, abs_tol=1e-6)
    send('MOUSEMOVE','NOTHING',x=40)
    assert tool.selection_snapshot()['effective'] == baseline
    send('MOUSEMOVE','NOTHING',x=110)
    send('V','RELEASE',x=110)
    assert tool.chain_gesture is None and tool.chain_started is not None
    send('SPACE','RELEASE',x=110)
    assert not tool.held_adjustment and tool.bend_angle
    tap('Z',ctrl=True)
    assert not tool.bend_angle
    tool.bend_direction = .4
    tool.refresh_shape()
    tap('BUTTON4MOUSE',ctrl=True)  # Remapped fresh-stage gesture.
    assert not tool.has_value and not tool.bend_angle
    tap('PAGE_UP')
    tap('PAGE_UP',ctrl=True)
    assert tool.walking_scope() == (0,1)
    tap('T')
    send('SPACE')
    assert tool.chain_adjustment.latched and tool.chain_gesture['selection'] is None
    send('SPACE','RELEASE')
    assert tool.chain_adjustment.latched and tool.chain_gesture['selection'] == (0,1)
    send('MOUSEMOVE','NOTHING',x=90)
    tap('T',x=90)
    assert tool.chain_gesture is None
    tap('Z',ctrl=True)
    before = tool.selection_snapshot()['effective']
    assert before[0][4][27] != before[1][4][27]
    send('V')
    send('MOUSEMOVE','NOTHING',x=110)
    selected = tool.selection_snapshot()['effective']
    assert math.isclose(selected[0][4][26], before[0][4][26]+delta/3, abs_tol=1e-6)
    assert selected[1][4][27] == before[1][4][27] and selected[2] == before[2]
    send('SPACE',x=110)
    send('MOUSEMOVE','NOTHING',x=140)
    send('MOUSEMOVE','NOTHING',x=110)
    send('SPACE','RELEASE',x=110)
    assert tool.selection_snapshot()['effective'] == selected
    send('V','RELEASE',x=110)
    tap('Z',ctrl=True)
    assert tool.selection_snapshot()['effective'] == before
    send('C')
    send('MOUSEMOVE','NOTHING',x=110)
    rotated = tool.selection_snapshot()['effective']
    for old, new in zip(before[:2], rotated[:2]):
        assert new[4][26] == old[4][26]
        assert math.isclose(new[4][27], old[4][27] + delta, abs_tol=1e-6)
    send('C','RELEASE',x=110)
    tap('Z',ctrl=True)
    assert tool.selection_snapshot()['effective'] == before
    bevel_numbers.begin(tool, ctx, 'bend_angle', chain=True)
    send('NUMPAD_9'); send('NUMPAD_0'); send('RET'); send('RET','RELEASE')
    states = tool.selection_snapshot()['effective']
    assert math.isclose(states[0][4][26], math.pi/6, abs_tol=1e-6)
    assert math.isclose(states[1][4][26], math.pi/3, abs_tol=1e-6)
    assert states[0][2] == states[1][2] == 8
    tap('Z',ctrl=True)
    assert tool.selection_snapshot()['effective'] == before
    tap('Z',ctrl=True,shift=True)
    tap('V'); tap('V')
    states = tool.selection_snapshot()['effective']
    assert all(s[4][26] == 0 and s[2] == 1 for s in states[:2])
    tap('PAGE_DOWN'); tap('PAGE_DOWN')
    assert not tool.stage_selection.active
    send('SPACE')
    lengths = [len(h) for h in tool.previous_stages]
    tap('V')
    first_batch = None
    for x in range(60, 221, 20):
        send('MOUSEMOVE','NOTHING',x=x)
        if first_batch is None:
            first_batch = tool.batch
        assert tool.batch is first_batch, 'Rebuilt unseen previews during one event burst'
    tap('V',x=220)
    assert tool.batch is not first_batch, 'Release did not flush the last movement'
    after = [len(h) for h in tool.previous_stages]
    assert after == [n + 1 for n in lengths], (lengths, after)
    states = tool.selection_snapshot()['effective']
    assert math.isclose(sum(s[4][26] for s in states), math.pi/2, abs_tol=1e-6)
    tap('C'); send('MOUSEMOVE','NOTHING',x=220); tap('C',x=220)
    states = tool.selection_snapshot()['effective']
    assert math.isclose(states[0][4][27],math.pi/2,abs_tol=1e-6)
    tap('C'); tap('C')
    assert tool.selection_snapshot()['effective'][0][4][27] == 0
    tap('V'); tap('V')
    states = tool.selection_snapshot()['effective']
    assert all(s[4][26] == 0 and s[2] == 1 for s in states)
    send('SPACE','RELEASE')
    send('SPACE')
    tap('V'); send('MOUSEMOVE','NOTHING',x=220); tap('V',x=220)
    send('SPACE','RELEASE')
    def geometry(mesh):
        return len(mesh.faces),sorted(tuple(round(x,5) for x in v.co) for v in mesh.verts)
    expected_geometry = geometry(tool.base)
    # An empty current stage has no final operator; earlier stages are applied
    # through their own native Undo entries.
    result = tap('Q')
    assert result in ({'FINISHED'}, {'CANCELLED'}), (result,tool.physical_actions,tool.chain_gesture,tool.adjustment.key)
    assert not poly._sessions
    assert len(bmesh.from_edit_mesh(ctx.edit_object.data).faces) > 1
    assert geometry(bmesh.from_edit_mesh(ctx.edit_object.data)) == expected_geometry, 'Bend preview and applied geometry differ'
    assert bmesh.from_edit_mesh(ctx.edit_object.data).faces.layers.int.get(poly.PREVIEW_ORDER_LAYER) is None

    # The same profile binding follows Edge and Vertex tools.
    for mode,name in (((False,True,False),'edge'),((True,False,False),'vertex')):
        ctx.tool_settings.mesh_select_mode = mode
        bpy.ops.mesh.select_all(action='SELECT')
        getattr(bpy.ops.mesh,'modestbevel_'+name+'_bevel')('INVOKE_DEFAULT')
        tool = next(iter(edge_bevel._active.values()))
        tool.edge_bevel_segments = 4
        tool.amount = .05
        tool.refresh()
        before = tool.edge_bevel_profile
        tap('G'); send('MOUSEMOVE','NOTHING',x=70); tap('G',x=70)
        assert tool.edge_bevel_profile != before, name
        assert tap('W') == {'CANCELLED'}
        assert not edge_bevel._active
    bpy.ops.modest_bevel.reset_binding(action='profile')
    assert bindings(prefs)['profile'] == 'D'
    bpy.ops.modest_bevel.reset_binding()
    assert bindings(prefs)['repeat'] == 'R' and bindings(prefs)['cancel'] == 'ESC'


def tick():
    try:
        w = bpy.context.window_manager.windows[0]
        a = next(a for a in w.screen.areas if a.type=='VIEW_3D')
        r = next(r for r in a.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=w,area=a,region=r):
            run()
        print('BEND CONTROLS PASSED',flush=True)
        os._exit(0)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)


bpy.app.timers.register(tick,first_interval=1)

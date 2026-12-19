"""Run in a disposable Blender GUI: UI handoff must preserve every bevel."""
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
    from modest_bevel import polygon_bevel, edge_bevel, bevel_numbers
    from modest_bevel.bevel_ui import source_signature
    prefs = bpy.context.preferences.addons['modest_bevel'].preferences
    from tests.bevel_fixture import enable_features
    enable_features(prefs)
    prefs.automatic_update_checks = False
    prefs.bevel_controls = 'PRO'
    prefs.polygon_bevel = prefs.edge_bevel = prefs.vertex_bevel = True
    bpy.ops.mesh.primitive_cube_add()
    bpy.ops.object.mode_set(mode='EDIT')
    bm = bmesh.from_edit_mesh(bpy.context.edit_object.data)
    skin = bm.verts.layers.skin.new('Skin')
    next(iter(bm.verts))[skin].radius = (.1, .2)
    context = bpy.context
    region = context.region

    for mode, name, sessions in (
            ((False, False, True), 'polygon', polygon_bevel._sessions),
            ((False, True, False), 'edge', edge_bevel._active),
            ((True, False, False), 'vertex', edge_bevel._active)):
        context.tool_settings.mesh_select_mode = mode
        bpy.ops.mesh.select_all(action='SELECT')
        op = getattr(bpy.ops.mesh, 'modestbevel_' + name + '_bevel')
        assert op('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
        tool = next(iter(sessions.values()))
        assert source_signature(tool) is not None

        def send(key, value='PRESS', outside=False, delta=0, **mods):
            x = region.x + (region.width + 10 if outside else region.width // 2 + delta)
            y = region.y + region.height // 2
            event = SimpleNamespace(type=key, value=value, mouse_x=x, mouse_y=y,
                mouse_region_x=x-region.x, mouse_region_y=y-region.y, ctrl=False,
                alt=False, shift=False, oskey=False, is_repeat=False, ascii='')
            for name, value in mods.items():
                setattr(event, name, value)
            return tool.modal(context, event)

        near_right = region.width//2 - 20
        # A custom navigation binding must use the physical key even when
        # its plain counterpart is a shaping action.
        view = context.window_manager.keyconfigs.user.keymaps['3D View']
        custom = view.keymap_items.new('view3d.view_persportho','D','PRESS',ctrl=True,alt=True,head=True)
        try:
            for key, mods in [('MIDDLEMOUSE', {'shift':True}), ('TRACKPADPAN', {}),
                              ('NDOF_MOTION', {}), ('D', {'ctrl':True,'alt':True})]:
                send('LEFTMOUSE',delta=near_right)
                assert tool.drag is not None
                assert send(key, **mods) == {'PASS_THROUGH'}, (name,key)
                assert tool.drag is None and tool in sessions.values()
                send('LEFTMOUSE','RELEASE',delta=near_right)
        finally:
            view.keymap_items.remove(custom)
        send('D')
        assert send('WHEELUPMOUSE') == {'PASS_THROUGH'}
        send('D',is_repeat=True)
        assert tool.adjustment_activity() is None
        send('D','RELEASE')
        assert send('D',shift=True,ctrl=True,alt=True,oskey=True) == {'RUNNING_MODAL'}
        assert tool.adjustment_activity() is None
        assert send('LEFTMOUSE',delta=near_right) == {'RUNNING_MODAL'}
        assert tool.drag is not None
        # Also exercise a changed Blender context, not just out-of-bounds XY.
        neighbor = next(a for a in context.window.screen.areas if a!=tool.area
                        and any(r.type=='WINDOW' for r in a.regions))
        neighbor_region = next(r for r in neighbor.regions if r.type=='WINDOW')
        with context.temp_override(area=neighbor,region=neighbor_region):
            assert send('INBETWEEN_MOUSEMOVE', 'NOTHING', outside=True) == {'RUNNING_MODAL'}
            assert send('MOUSEMOVE', 'NOTHING', outside=True) == {'RUNNING_MODAL'}
        assert tool.drag is not None and tool in sessions.values()
        assert send('LEFTMOUSE','RELEASE',outside=True) == {'RUNNING_MODAL'}
        assert tool.drag is None and tool in sessions.values()
        assert send('INBETWEEN_MOUSEMOVE', 'NOTHING', outside=True) == {'PASS_THROUGH'}
        assert send('MOUSEMOVE', 'NOTHING', outside=True) == {'PASS_THROUGH'}
        # Preferences clicks, typing and Escape belong to that UI, not the bevel.
        for key in ('LEFTMOUSE', 'T', 'NUMPAD_2', 'ESC'):
            assert send(key, outside=True) == {'PASS_THROUGH'}
        assert send('MOUSEMOVE', 'NOTHING') == {'RUNNING_MODAL'}
        assert tool.drag is None
        # Segment/support drags also retain their release outside the viewport.
        assert send('RIGHTMOUSE',delta=near_right) == {'RUNNING_MODAL'}
        assert send('MOUSEMOVE','NOTHING',outside=True) == {'RUNNING_MODAL'}
        assert send('RIGHTMOUSE','RELEASE',outside=True) == {'RUNNING_MODAL'}
        assert tool in sessions.values() and tool.interface_drag_key is None
        assert send('MOUSEMOVE','NOTHING',outside=True) == {'PASS_THROUGH'}
        send('MOUSEMOVE','NOTHING')
        # Held shaping keys capture movement; a released/tap-latched key does not.
        assert send('D',delta=near_right) == {'RUNNING_MODAL'}
        assert send('MOUSEMOVE','NOTHING',outside=True) == {'RUNNING_MODAL'}
        assert tool.interface_drag_key=='D'
        assert send('D','RELEASE',outside=True) == {'RUNNING_MODAL'}
        assert tool.interface_drag_key is None
        assert send('MOUSEMOVE','NOTHING',outside=True) == {'PASS_THROUGH'}
        send('MOUSEMOVE','NOTHING')
        send('D');send('D','RELEASE')
        assert tool.interface_drag_key is None
        assert send('MOUSEMOVE','NOTHING',outside=True) == {'PASS_THROUGH'}
        send('MOUSEMOVE','NOTHING')
        send('LEFTMOUSE',delta=near_right)
        assert tool.interface_drag_key=='LEFTMOUSE'
        assert send('WINDOW_DEACTIVATE') == {'PASS_THROUGH'}
        assert tool.drag is None and tool.interface_drag_key is None
        send('MOUSEMOVE','NOTHING')
        # An unfinished number is reverted when focus leaves the viewport.
        prop = 'inset' if name == 'polygon' else tool.amount_field()
        before = getattr(tool, prop)
        bevel_numbers.begin(tool, context, prop)
        assert tool.numeric_entry
        assert send('WINDOW_DEACTIVATE') == {'PASS_THROUGH'}
        assert tool.numeric_entry is None and getattr(tool, prop) == before
        assert tool in sessions.values()
        send('MOUSEMOVE', 'NOTHING')
        assert send('ESC') == {'CANCELLED'}
        assert not sessions

        assert op('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
        tool = next(iter(sessions.values()))
        shortcut = send('I',ctrl=True) if name=='polygon' else send('D',shift=True)
        assert 'PASS_THROUGH' in shortcut and not sessions, (name,shortcut)

        # A foreign geometry edit must never be replaced by the live snapshot.
        assert op('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
        tool = next(iter(sessions.values()))
        if name == 'polygon':
            tool.shift = .05
            tool.refresh_shape()
            polygon_bevel.before_save(None)
            bm = bmesh.from_edit_mesh(context.edit_object.data)
            assert not any(n.startswith('.modestbevel_mask_') for n in bm.faces.layers.int.keys())
            polygon_bevel.after_save(None)
        else:
            setattr(tool, tool.amount_field(), .05)
            tool.refresh()
        assert send('MOUSEMOVE', 'NOTHING', outside=True) == {'PASS_THROUGH'}
        bm = bmesh.from_edit_mesh(context.edit_object.data)
        bm.verts.new((77, 77, 77))
        bmesh.update_edit_mesh(context.edit_object.data)
        status = send('MOUSEMOVE', 'NOTHING')
        assert status == ({'CANCELLED'} if name == 'polygon' else {'FINISHED'})
        assert not sessions
        bm = bmesh.from_edit_mesh(context.edit_object.data)
        assert any(tuple(v.co) == (77, 77, 77) for v in bm.verts)

        # UV-only changes also invalidate a snapshot, even at unchanged counts.
        bpy.ops.mesh.select_all(action='SELECT')
        result = op('INVOKE_DEFAULT')
        assert result == {'RUNNING_MODAL'}, (name, result,
            [(f.hide, f.select) for f in bmesh.from_edit_mesh(context.edit_object.data).faces])
        tool = next(iter(sessions.values()))
        assert send('MOUSEMOVE', 'NOTHING', outside=True) == {'PASS_THROUGH'}
        bm = bmesh.from_edit_mesh(context.edit_object.data)
        uv = bm.loops.layers.uv.verify()
        next(iter(bm.faces)).loops[0][uv].uv = (.123, .456)
        bmesh.update_edit_mesh(context.edit_object.data)
        assert send('MOUSEMOVE', 'NOTHING') in ({'CANCELLED'}, {'FINISHED'})
        assert not sessions

    # Selected stages share the same held-drag lifetime across the boundary.
    context.tool_settings.mesh_select_mode = (False, False, True)
    bm = bmesh.from_edit_mesh(context.edit_object.data)
    for face in bm.faces:
        face.hide = False
        face.select_set(face.normal.z > .5)
    bm.select_flush_mode()
    bmesh.update_edit_mesh(context.edit_object.data)
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(polygon_bevel._sessions.values()))
    for _ in range(2):
        tool.shift = .1
        tool.segments = 4
        tool.refresh_shape()
        send('R')
        send('R', 'RELEASE')
    tool.shift = .1
    tool.segments = 4
    tool.refresh_shape()
    send('UP_ARROW')
    send('UP_ARROW', 'RELEASE')
    send('D',delta=near_right)
    send('MOUSEMOVE', 'NOTHING', delta=near_right+10)
    assert tool.chain_gesture
    assert send('MOUSEMOVE', 'NOTHING', outside=True) == {'RUNNING_MODAL'}
    assert tool.chain_gesture and tool.interface_drag_key=='D'
    assert send('D','RELEASE',outside=True) == {'RUNNING_MODAL'}
    before = tool.selection_snapshot()['effective']
    assert send('MOUSEMOVE', 'NOTHING', outside=True) == {'PASS_THROUGH'}
    assert tool.chain_gesture is None and tool.chain_adjustment.key is None
    send('MOUSEMOVE', 'NOTHING', delta=150)
    assert tool.selection_snapshot()['effective'] == before
    tool.cleanup()

    # All Stages captures its shaping key, then relinquishes UI after release.
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(polygon_bevel._sessions.values()))
    tool.shift = .1
    tool.segments = 4
    tool.refresh_shape()
    send('R')
    send('R', 'RELEASE')
    send('SPACE')
    send('D',delta=near_right)
    send('MOUSEMOVE', 'NOTHING', delta=near_right+10)
    assert send('MOUSEMOVE', 'NOTHING', outside=True) == {'RUNNING_MODAL'}
    send('D','RELEASE',outside=True)
    before = tool.selection_snapshot()['effective']
    send('MOUSEMOVE', 'NOTHING', outside=True)
    assert tool.chain_started is None and tool.chain_gesture is None
    send('MOUSEMOVE', 'NOTHING', delta=150)
    assert tool.selection_snapshot()['effective'] == before
    tool.cleanup()

    # Deleting masked topology must not leave the surviving source hidden.
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(polygon_bevel._sessions.values()))
    tool.shift = .1
    tool.refresh_shape()
    send('MOUSEMOVE', 'NOTHING', outside=True)
    bm = bmesh.from_edit_mesh(context.edit_object.data)
    bmesh.ops.delete(bm, geom=[next(iter(bm.faces))], context='FACES')
    bmesh.update_edit_mesh(context.edit_object.data)
    assert send('MOUSEMOVE', 'NOTHING') == {'CANCELLED'}
    assert not polygon_bevel._sessions
    bm = bmesh.from_edit_mesh(context.edit_object.data)
    assert not any(f.hide for f in bm.faces)
    assert not any(name.startswith('.modestbevel_mask_') for name in bm.faces.layers.int.keys())


def tick():
    try:
        window = bpy.context.window_manager.windows[0]
        area = next(a for a in window.screen.areas if a.type == 'VIEW_3D')
        region = next(r for r in area.regions if r.type == 'WINDOW')
        with bpy.context.temp_override(window=window, area=area, region=region):
            run()
        print('BEVEL INTERFACE PASSED', flush=True)
        os._exit(0)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)


bpy.app.timers.register(tick, first_interval=1)

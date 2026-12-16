"""Fresh factory GUI smoke test using only the actual handoff ZIP."""
import os
import sys
import tempfile
import traceback
import tomllib
from pathlib import Path
from zipfile import ZipFile

import bpy
import bmesh

archive = Path(sys.argv[sys.argv.index('--')+1]).resolve()
temporary = tempfile.TemporaryDirectory(prefix='modest-bevel-package-')
package = Path(temporary.name) / 'modest_bevel'
package.mkdir()
with ZipFile(archive) as source:
    assert source.testzip() is None
    assert 'Modest-Bevel-Manual.txt' in source.namelist()
    assert 'LICENSE.txt' in source.namelist()
    manifest=tomllib.loads(source.read('blender_manifest.toml').decode('utf8'))
    assert manifest['license']==['SPDX:GPL-3.0-or-later']
    assert not any(name.startswith(('tests/', 'docs/', '.scratch/')) for name in source.namelist())
    source.extractall(package)
sys.path.insert(0, temporary.name)
phase = 0


def tick():
    global phase
    try:
        window = bpy.context.window_manager.windows[0]
        area = next(a for a in window.screen.areas if a.type == 'VIEW_3D')
        region = next(r for r in area.regions if r.type == 'WINDOW')
        if phase == 0:
            window.event_simulate(type='ESC', value='PRESS')
            window.event_simulate(type='ESC', value='RELEASE')
            phase = 1
            return .3
        with bpy.context.temp_override(window=window, area=area, region=region):
            if phase == 1:
                bpy.ops.preferences.addon_enable(module='modest_bevel')
                import modest_bevel
                from modest_bevel import bevel_gestures as controls
                assert Path(modest_bevel.__file__).parent == package
                assert modest_bevel.update_ui.VERSION == manifest['version']
                guide = modest_bevel.help_ui.help_path()
                assert guide == package / 'Modest-Bevel-Manual.txt'
                assert guide.read_text(encoding='utf8').startswith('MODEST BEVEL - QUICKSTART')
                bpy.ops.modest_bevel.open_help.get_rna_type()  # Registered, even with all optional features off.
                prefs = bpy.context.preferences.addons['modest_bevel'].preferences
                prefs.automatic_update_checks = False
                for name in (*controls.FEATURE_ACTIONS, 'support', 'stack_history'):
                    assert not getattr(prefs, 'bevel_enable_' + name), name
                assert prefs.polygon_bevel and prefs.edge_bevel and prefs.vertex_bevel
                assert prefs.bevel_default_shortcut and prefs.bevel_show_gizmo
                bpy.ops.mesh.primitive_plane_add()
                bpy.ops.object.mode_set(mode='EDIT')
                bpy.context.tool_settings.mesh_select_mode = (False, False, True)
                window.cursor_warp(region.x+100, region.y+100)
                window.event_simulate(type='B', value='PRESS', x=region.x+100, y=region.y+100)
                window.event_simulate(type='B', value='RELEASE', x=region.x+100, y=region.y+100)
                phase = 2
                return .4
            from modest_bevel import polygon_bevel as poly, bevel_gestures as controls
            from modest_bevel.bevel_stack_history import shelf
            prefs = bpy.context.preferences.addons['modest_bevel'].preferences
            assert len(poly._sessions) == 1, 'Default B did not launch Polygon Bevel'
            tool = next(iter(poly._sessions.values()))
            assert not tool.key_actions
            assert tool.snap_modifier == 'CTRL'
            tool.inset, tool.shift = .05, .2
            tool.refresh_shape()
            assert tool.finish(bpy.context, True) == {'FINISHED'}
            assert not shelf.entries, 'Disabled history saved a recipe'
            bm = bmesh.from_edit_mesh(bpy.context.edit_object.data)
            assert len(bm.faces) > 1
            assert not any(f.hide for f in bm.faces)
            # Build up from the basic configuration, without saved developer prefs.
            for name in (*controls.FEATURE_ACTIONS, 'support', 'stack_history'):
                setattr(prefs, 'bevel_enable_' + name, True)
            assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
            tool = next(iter(poly._sessions.values()))
            assert tool.key_actions['D'] == 'profile' and tool.key_actions['V'] == 'bend_angle'
            tool.shift, tool.segments, tool.profile, tool.twist, tool.bend_angle = .3, 4, .01, .1, .3
            tool.refresh_shape()
            assert tool.finish(bpy.context, True) == {'FINISHED'}
            assert len(shelf.entries) == 1
            assert not any(s.name.startswith('.Modest Bevel Preview') for s in bpy.data.scenes)
            print('BETA PACKAGE PASSED', bpy.app.version_string, flush=True)
            modest_bevel = sys.modules['modest_bevel']
            modest_bevel.unregister()
        temporary.cleanup()
        os._exit(0)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        temporary.cleanup()
        os._exit(1)


bpy.app.timers.register(tick, first_interval=1)

"""Disposable GUI smoke check of expanded controls and native keymap rows."""
import inspect
import os
import sys
import traceback
from pathlib import Path

import bpy

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
draws = []
errors = []


def tick():
    try:
        bpy.ops.preferences.addon_enable(module='modest_bevel')
        from modest_bevel import bevel_gestures as controls
        prefs = bpy.context.preferences.addons['modest_bevel'].preferences
        prefs.automatic_update_checks = False
        prefs.bevel_default_shortcut = True
        scope = controls.__dict__.copy()
        exec(inspect.getsource(controls.draw_shortcuts).replace('default_closed=True','default_closed=False'),scope)
        drawer = scope['draw_shortcuts']

        class MODESTBEVEL_PT_test_controls(bpy.types.Panel):
            bl_label = 'Modest Bevel Controls'
            bl_space_type = 'VIEW_3D'
            bl_region_type = 'UI'
            bl_category = 'Item'

            def draw(self,context):
                try:
                    drawer(self.layout,prefs,context)
                    draws.append(True)
                except Exception:
                    errors.append(traceback.format_exc())

        bpy.utils.register_class(MODESTBEVEL_PT_test_controls)
        window = bpy.context.window_manager.windows[0]
        area = next(a for a in window.screen.areas if a.type=='VIEW_3D')
        area.spaces.active.show_region_ui = True
        area.tag_redraw()

        def finish():
            try:
                assert draws and not errors, (len(draws),errors)
                print('CONTROLS UI PASSED',flush=True)
                os._exit(0)
            except Exception:
                traceback.print_exc()
                sys.stderr.flush()
                os._exit(1)
        bpy.app.timers.register(finish,first_interval=1)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)


bpy.app.timers.register(tick,first_interval=1)

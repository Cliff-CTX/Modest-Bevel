# SPDX-License-Identifier: GPL-3.0-or-later
"""Open the bundled offline quickstart without changing the Blender workspace."""
from pathlib import Path

import bpy


def help_path():
    directory = Path(__file__).resolve().parent
    # Installed extensions contain the assembled guide; development reads the
    # canonical quickstart directly so edits appear without another build.
    for path in (directory / 'Modest-Bevel-Manual.txt',
                 directory.parent / 'Modest-Bevel-Quickstart.txt'):
        if path.is_file():
            return path


class MODESTBEVEL_OT_open_help(bpy.types.Operator):
    bl_idname = 'modest_bevel.open_help'
    bl_label = 'Modest Bevel Help'
    bl_description = 'Open the offline quickstart and manual in your default text viewer'
    bl_options = {'INTERNAL'}

    def execute(self, context):
        path = help_path()
        if path is None:
            self.report({'ERROR'}, 'Quickstart file missing; reinstall the complete Modest Bevel ZIP')
            return {'CANCELLED'}
        return bpy.ops.wm.path_open(filepath=str(path))


def draw(layout):
    layout.separator()
    row = layout.row()
    row.alignment = 'LEFT'
    row.operator(MODESTBEVEL_OT_open_help.bl_idname, text='Help', icon='HELP')


def register():
    bpy.utils.register_class(MODESTBEVEL_OT_open_help)


def unregister():
    bpy.utils.unregister_class(MODESTBEVEL_OT_open_help)

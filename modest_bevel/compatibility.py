# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep existing Modest bevel keymap entries usable after the extraction."""
import bpy


_registered = []


def legacy_operator(old_name, target_name, label):
    @classmethod
    def poll(cls, context):
        return getattr(bpy.ops.mesh, target_name).poll()

    def invoke(self, context, event):
        result = getattr(bpy.ops.mesh, target_name)('INVOKE_DEFAULT')
        return {'FINISHED'} if 'RUNNING_MODAL' in result else result

    return type('MODESTBEVEL_OT_legacy_' + old_name, (bpy.types.Operator,), {
        'bl_idname': 'mesh.' + old_name,
        'bl_label': label,
        'bl_description': 'Compatibility entry for an existing Modest bevel shortcut',
        'poll': poll,
        'invoke': invoke,
    })


def register():
    for suffix,label in (('bevel','Modest Bevel'), ('polygon_bevel','Modest Polygon Bevel'),
                         ('edge_bevel','Modest Edge Bevel'), ('vertex_bevel','Modest Vertex Bevel')):
        old_name = 'modest_' + suffix
        try:
            getattr(bpy.ops.mesh, old_name).get_rna_type()
        except (RuntimeError, KeyError):
            cls = legacy_operator(old_name, 'modestbevel_' + suffix, label)
            bpy.utils.register_class(cls)
            _registered.append(cls)


def unregister():
    for cls in reversed(_registered):
        bpy.utils.unregister_class(cls)
    _registered.clear()

# SPDX-License-Identifier: GPL-3.0-or-later
"""Vertex-only native bevel with Modest's shared live controls."""
import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty
from mathutils import Vector
from . import edge_bevel


class VertexDefaults:
    vertex_bevel: BoolProperty(name='Enable Modo Vertex Bevel', default=False)
    vertex_bevel_segments: IntProperty(name='Segments', default=1, min=1, max=64)
    vertex_bevel_profile: FloatProperty(name='Profile', default=.5, min=0, max=1)


class VertexSettings:
    amount: FloatProperty(name='Inset', subtype='DISTANCE', min=0, precision=4)
    edge_bevel_segments: IntProperty(name='Segments', default=1, min=1, max=64)
    edge_bevel_profile: FloatProperty(name='Profile', default=.5, min=0, max=1)
    clamp_overlap: BoolProperty(name='Clamp Overlap', default=True)
    material: IntProperty(name='Material Slot', default=-1, min=-1,
                          description='Use -1 to inherit neighboring materials')

    def state(self):
        return tuple(getattr(self, name) for name in VertexSettings.__annotations__)

    def restore(self, state):
        for name, value in zip(VertexSettings.__annotations__, state):
            setattr(self, name, value)

    def draw(self, context):
        self.layout.use_property_split = True
        for name in VertexSettings.__annotations__:
            if not edge_bevel.property_enabled(context,name,self):
                continue
            self.layout.prop(self, name)


class MODESTBEVEL_OT_vertex_bevel(edge_bevel.LiveBevel, VertexSettings, bpy.types.Operator):
    bl_idname = 'mesh.modestbevel_vertex_bevel'
    bl_label = 'Modo Vertex Bevel'
    bl_description = 'Bevel selected vertices with a live inset and adjustable rounding'
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}
    supports_strips = False
    settings_operator = 'modestbevel_vertex_bevel_settings'
    profile_preference = 'vertex_bevel_profile'
    selection_name = 'vertices'

    @classmethod
    def poll(cls, context):
        addon = context.preferences.addons.get(__package__)
        return bool(addon and addon.preferences.vertex_bevel and context.area and
                    context.area.type == 'VIEW_3D' and context.mode == 'EDIT_MESH' and
                    context.tool_settings.mesh_select_mode[0] and bpy.ops.mesh.bevel.poll())

    def amount_field(self):
        return 'amount'

    def configure(self, prefs):
        self.edge_bevel_segments = prefs.vertex_bevel_segments
        self.edge_bevel_profile = prefs.vertex_bevel_profile
        self.clamp_overlap = True
        self.material = -1

    def selected_anchor(self, bm):
        for v in bm.verts:
            if v.select and not v.hide:
                tangent = ((v.link_edges[0].other_vert(v).co-v.co).normalized()
                           if v.link_edges else Vector((1,0,0)))
                return v.co.copy(), v.normal.copy(), tangent

    def handles(self, context):
        handles = super().handles(context)
        return {'inset': handles['inset']} if handles else {}

    def valid_material(self, context):
        if any(self.material >= len(obj.material_slots)
               for obj in context.objects_in_mode_unique_data if obj.data.total_vert_sel):
            self.report({'WARNING'}, 'Choose an existing material slot or -1')
            return False
        return True

    def apply_geometry(self, context):
        return bpy.ops.mesh.bevel('EXEC_DEFAULT', False, affect='VERTICES', offset_type='OFFSET',
                                  offset=self.amount, segments=self.edge_bevel_segments,
                                  profile_type='SUPERELLIPSE', profile=self.edge_bevel_profile,
                                  clamp_overlap=self.clamp_overlap, material=self.material)


class MODESTBEVEL_OT_vertex_bevel_settings(edge_bevel.LiveBevelPopup, VertexSettings, bpy.types.Operator):
    bl_idname = 'mesh.modestbevel_vertex_bevel_settings'
    bl_label = 'Modo Vertex Bevel'
    bl_options = {'INTERNAL'}


def menu(self, context):
    if MODESTBEVEL_OT_vertex_bevel.poll(context):
        self.layout.operator(MODESTBEVEL_OT_vertex_bevel.bl_idname)


def register():
    bpy.utils.register_class(MODESTBEVEL_OT_vertex_bevel)
    bpy.utils.register_class(MODESTBEVEL_OT_vertex_bevel_settings)
    bpy.types.VIEW3D_MT_edit_mesh_vertices.append(menu)


def unregister():
    bpy.types.VIEW3D_MT_edit_mesh_vertices.remove(menu)
    bpy.utils.unregister_class(MODESTBEVEL_OT_vertex_bevel_settings)
    bpy.utils.unregister_class(MODESTBEVEL_OT_vertex_bevel)

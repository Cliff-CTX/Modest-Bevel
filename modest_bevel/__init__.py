# SPDX-License-Identifier: GPL-3.0-or-later
"""Standalone Modo-inspired polygon, edge and vertex bevel tools."""

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty
from . import bevel_gestures, polygon_bevel, edge_bevel, vertex_bevel, update_ui, compatibility, help_ui, bevel_feedback


class MODESTBEVEL_Preferences(bevel_feedback.FeedbackPreferences, update_ui.UpdatePreferences, vertex_bevel.VertexDefaults, bevel_gestures.ModalShortcutPrefs,
                             edge_bevel.EdgeBevelDefaults, bpy.types.AddonPreferences):
    bl_idname = __package__

    polygon_bevel_bend_segments: IntProperty(
        name='Automatic Bend Segments', default=8, min=0, max=24,
        description='Minimum segments when a bend starts. Set to 0 to keep the existing count')

    bevel_cursor_value: BoolProperty(name='Show Value Near Cursor', default=True,
            description='Follow the pointer with the current bevel value during adjustments')
    polygon_bevel: BoolProperty(name='Modo Polygon Bevel (Beta)', default=True, update=polygon_bevel.on_preference_changed,
            description='Face menu: drag signed inset and extrusion on selected faces')
    polygon_bevel_direction_lock: BoolProperty(name='Direction Lock and Click to Switch', default=False,
            description='Start the polygon bevel with the alternate axis-lock gesture')
    polygon_bevel_drag_direction: EnumProperty(name='Drag Direction', default='GIZMO', items=[
            ('MODO','Modo Behavior','Horizontal inset/outset and vertical extrusion'),
            ('GIZMO','Follow Gizmo','Lock to a displayed handle direction, then follow it')])
    polygon_bevel_hidden_opacity: FloatProperty(name='Hidden Bevel Edges',
            subtype='PERCENTAGE', min=0, max=100, default=19.63360977, precision=0, update=bevel_gestures.redraw_gizmos,
            description='Opacity of occluded bevel lines. The active cap outline stays fully visible')
    polygon_bevel_span_color: FloatVectorProperty(name='Selected Span Color', subtype='COLOR', size=3,
            default=(0.25540197, 0.41063398, 0.61027873), min=0, max=1, update=bevel_gestures.redraw_gizmos,
            description='Outline color of the selected bevel stages')
    polygon_bevel_active_stage_color: FloatVectorProperty(name='Active Stage Color', subtype='COLOR', size=3,
            default=(0.38132614, 0.61720681, 0.92158198), min=0, max=1, update=bevel_gestures.redraw_gizmos,
            description='Outline color of the stage at the selection cursor')
    polygon_bevel_wire_color: FloatVectorProperty(name='Visible Edges', subtype='COLOR', size=3, default=(1, 0.65837497, 0.15896088), min=0, max=1, update=bevel_gestures.redraw_gizmos)
    polygon_bevel_wire_opacity: FloatProperty(name='Visible Edge Opacity', subtype='FACTOR', default=1, min=0, max=1, update=bevel_gestures.redraw_gizmos)
    polygon_bevel_hidden_color: FloatVectorProperty(name='Occluded Edges', subtype='COLOR', size=3, default=(1, 0.65837497, 0.15896088), min=0, max=1, update=bevel_gestures.redraw_gizmos)
    polygon_bevel_cap_hidden_color: FloatVectorProperty(name='Occluded Cap', subtype='COLOR', size=3, default=(1, 0.84687364, 0), min=0, max=1, update=bevel_gestures.redraw_gizmos)
    polygon_bevel_cap_hidden_opacity: FloatProperty(name='Occluded Cap Opacity', subtype='FACTOR', default=1, min=0, max=1, update=bevel_gestures.redraw_gizmos)
    polygon_bevel_cap_width: FloatProperty(name='Extra Cap Thickness', default=2, min=0, max=16, subtype='PIXEL', update=bevel_gestures.redraw_gizmos)
    polygon_bevel_span_width: FloatProperty(name='Extra Span Thickness', default=1, min=0, max=16, subtype='PIXEL', update=bevel_gestures.redraw_gizmos)
    polygon_bevel_active_stage_width: FloatProperty(name='Extra Active Stage Thickness', default=2, min=0, max=16, subtype='PIXEL', update=bevel_gestures.redraw_gizmos)
    polygon_bevel_span_opacity: FloatProperty(name='Span Opacity', subtype='FACTOR', default=1, min=0, max=1, update=bevel_gestures.redraw_gizmos)
    polygon_bevel_active_stage_opacity: FloatProperty(name='Active Stage Opacity', subtype='FACTOR', default=1, min=0, max=1, update=bevel_gestures.redraw_gizmos)
    polygon_bevel_stage_face_opacity: FloatProperty(name='Selected Face Tint', subtype='FACTOR', default=0.25, min=0, max=1, update=bevel_gestures.redraw_gizmos,
            description='Translucent face highlight for arrow-selected stages; uses the span and active-stage colors')
    polygon_bevel_stage_face_hidden_opacity: FloatProperty(name='Occluded Face Tint', subtype='FACTOR', default=0.1, min=0, max=1, update=bevel_gestures.redraw_gizmos)
    polygon_bevel_use_matcap: BoolProperty(name='Follow Viewport MatCap', default=True, update=bevel_gestures.redraw_gizmos)
    polygon_bevel_use_subdivision: BoolProperty(name='Modifier Preview', default=True, update=bevel_gestures.redraw_gizmos,
            description='Preview supported native modifier stacks while beveling. Higher subdivision levels take longer to update')
    polygon_bevel_subdivision_limit: IntProperty(name='Preview Level Limit', default=3, min=1, max=11, soft_max=4,
            update=bevel_gestures.redraw_gizmos,
            description='Maximum subdivision level for the temporary preview. The actual modifier and applied result keep their own levels')
    polygon_bevel_fast_stage_preview: BoolProperty(name='Adaptive Stage Preview', default=True,
            description='For slow Subdivision-only previews, use level 1 during polygon drags. Restore preview quality on release')
    polygon_bevel_clean_overlap: BoolProperty(name='Clean Overlap Preview', default=True, update=bevel_gestures.redraw_gizmos,
            description='Stabilize coincident preview surfaces, favoring newer stages and the cap. Geometry and wire depth stay unchanged')
    polygon_bevel_overlap_strength: FloatProperty(name='Overlap Separation', default=1., min=.25, max=8., precision=2,
            update=bevel_gestures.redraw_gizmos,
            description='Strength of the visual overlap cleanup; increase if near-coincident faces still show stripes')
    polygon_bevel_surface_tint: FloatVectorProperty(name='Surface Tint', subtype='COLOR', size=3, default=(0.82292318, 0.82292318, 0.82292318), min=0, max=1, update=bevel_gestures.redraw_gizmos)
    polygon_bevel_surface_brightness: FloatProperty(name='Surface Brightness', default=1, min=0, max=4, update=bevel_gestures.redraw_gizmos)
    polygon_bevel_use_blender_width: BoolProperty(name='Use Blender Line Width', default=True, update=bevel_gestures.redraw_gizmos,
            description='Follow Preferences > Interface > Display > Line Width for bevel preview edges')
    polygon_bevel_line_width: FloatProperty(name='Bevel Line Thickness', default=1.5, min=0.5,
            max=12, precision=1, subtype='PIXEL', update=bevel_gestures.redraw_gizmos, description='Width of orange bevel preview edges in pixels')
    polygon_bevel_inset_sensitivity: FloatProperty(name='Inset Drag Sensitivity',
            subtype='PERCENTAGE', default=65, min=1, max=200, precision=0,
            description='Horizontal inset and outset per pixel. 100% is the original beta speed')
    edge_bevel: BoolProperty(name='Enable Modo Edge Bevel (Beta)', default=True)
    vertex_bevel: BoolProperty(name='Enable Modo Vertex Bevel', default=True)

    def draw(self, context):
        layout = self.layout
        layout.label(text=f"Modest Bevel {update_ui.VERSION}")
        bevel_gestures.draw_features(layout, self, context)

        bevel_gestures.draw_appearance_preferences(layout, self)
        bevel_gestures.draw_value_preferences(layout, self)
        bevel_feedback.draw_preferences(layout, self)

        main = next((addon for addon in context.preferences.addons if addon.module=='modest' or addon.module.endswith('.modest')), None)
        if main and getattr(main.preferences,'bevel_default_shortcut',False) and self.bevel_default_shortcut:
            layout.label(text='An older Modest version also owns B. Disable its bevel shortcut.', icon='INFO')
        update_ui.draw(layout,context)
        help_ui.draw(layout)


def register():
    bpy.utils.register_class(MODESTBEVEL_Preferences)
    registered = []
    try:
        for module in (bevel_gestures, polygon_bevel, vertex_bevel, edge_bevel, compatibility, update_ui, help_ui):
            module.register()
            registered.append(module)
    except Exception:
        for module in reversed(registered):
            module.unregister()
        bpy.utils.unregister_class(MODESTBEVEL_Preferences)
        raise


def unregister():
    for module in (help_ui, update_ui, compatibility, edge_bevel, vertex_bevel, polygon_bevel, bevel_gestures):
        module.unregister()
    bpy.utils.unregister_class(MODESTBEVEL_Preferences)

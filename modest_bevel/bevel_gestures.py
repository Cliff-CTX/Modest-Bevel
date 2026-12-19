# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared screen-space controls for the bevel tools."""

from bpy.props import EnumProperty, StringProperty, FloatProperty, FloatVectorProperty

import bpy
from bpy.props import BoolProperty
from . import bevel_bindings

ACTION_KEYS = {**bevel_bindings.SHAPING, 'all_stages':'SPACE'}
ACTION_LABELS = bevel_bindings.LABELS
DEFAULT_LAYOUT = 'DTFSCV_'
_ALLOWED = set('ABCDEFGHIJKLMNOPQRSTUVWXYZ') | {f'F{i}' for i in range(1,25)} | {
    'LEFTMOUSE','RIGHTMOUSE','BUTTON4MOUSE','BUTTON5MOUSE','BUTTON6MOUSE','BUTTON7MOUSE',
    'SPACE','RET','ESC','TAB','DEL','BACK_SPACE','HOME','END','INSERT','PAGE_UP','PAGE_DOWN',
    'UP_ARROW','DOWN_ARROW','LEFT_ARROW','RIGHT_ARROW','COMMA','PERIOD','SEMI_COLON',
    'QUOTE','ACCENT_GRAVE','MINUS','EQUAL','BACK_SLASH','LEFT_BRACKET','RIGHT_BRACKET'}
KEY_ITEMS = [(item.identifier,item.name,item.description,item.value)
             for item in bpy.types.Event.bl_rna.properties['type'].enum_items if item.identifier in _ALLOWED]
_KEY_CODES = {key:code for key,_,_,code in KEY_ITEMS}
_CODE_KEYS = {code:key for key,_,_,code in KEY_ITEMS}


def action_preference(action):
    def get(prefs):
        key = bevel_bindings.bindings(prefs)[action]
        return _KEY_CODES.get(key, _KEY_CODES[bevel_bindings.DEFAULTS[action]])

    def set_key(prefs, value):
        bevel_bindings.assign(prefs, action, _CODE_KEYS[value])

    return EnumProperty(name=ACTION_LABELS[action], items=KEY_ITEMS, get=get, set=set_key,
        description='One binding includes tap, hold and double-tap reset where applicable. Occupied bindings swap. Shared across bevel tools')


# Shared feature ownership for preferences, panels and gesture routing.
FEATURE_ACTIONS = {
    'profile': ('profile','profile_bias','segment_bias','mirrored_bias'),
    'twist': ('twist',), 'bend': ('bend_angle','bend_direction'),
    'stage_selection': ('previous_stage','next_stage'), 'all_stages': ('all_stages',),
}


def feature_enabled(context, feature, tool=None):
    if tool is not None and hasattr(tool, 'enabled_features'):
        return tool.enabled_features[feature]
    return getattr(context.preferences.addons[__package__].preferences, 'bevel_enable_'+feature)


def property_enabled(context, prop, tool=None):
    feature = next((name for name, actions in FEATURE_ACTIONS.items() if prop in actions), None)
    if prop == 'edge_bevel_profile':
        feature = 'profile'
    elif prop == 'miter_offset':
        feature = 'support'
    return feature is None or feature_enabled(context,feature,tool)


class OperationSections:
    # Popup disclosures are presentation state, never modeling history.
    show_profile_options: BoolProperty(default=False, options={'SKIP_SAVE','HIDDEN'})
    show_geometry_options: BoolProperty(default=False, options={'SKIP_SAVE','HIDDEN'})
    show_surface_options: BoolProperty(default=False, options={'SKIP_SAVE','HIDDEN'})

    def remember_layout(self):
        self._section_layout = (self.show_profile_options,self.show_geometry_options,self.show_surface_options)

    def layout_changed(self):
        previous = self._section_layout
        self.remember_layout()
        return previous != self._section_layout


def operation_section(layout, owner, prop, title):
    # Operator popups do not have a Panel region for UILayout.panel(). Native
    # disclosure buttons work here without replacing Blender's popup handling.
    opened = getattr(owner,prop)
    row = layout.row()
    row.use_property_split = False
    row.prop(owner,prop,text=title,icon='TRIA_DOWN' if opened else 'TRIA_RIGHT',emboss=False)
    if opened:
        body = layout.box()
        body.use_property_split = True
        return body


def redraw_gizmos(self, context):
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


class ModalShortcutPrefs:
    bevel_gizmo_scale: FloatProperty(name='Size', subtype='PERCENTAGE', default=100, min=25, max=300, update=redraw_gizmos,
        description='Size of the bevel handles and their matching hit areas')
    bevel_gizmo_width: FloatProperty(name='Stem Thickness', default=1.4, min=.5, max=6, update=redraw_gizmos,
        description='Handle stem width at 100% gizmo size')
    bevel_gizmo_opacity: FloatProperty(name='Opacity', subtype='FACTOR', default=1, min=.1, max=1, update=redraw_gizmos)
    bevel_gizmo_inset_color: FloatVectorProperty(name='Inset / Amount', subtype='COLOR', size=3,
        default=(1, 0.30054384, 0.20155632), min=0, max=1, update=redraw_gizmos)
    bevel_gizmo_shift_color: FloatVectorProperty(name='Extrusion / Support Edge', subtype='COLOR', size=3,
        default=(0.30054384, 0.40197781, 1), min=0, max=1, update=redraw_gizmos)
    bevel_gizmo_length: FloatProperty(name='Stem Length', default=54, min=12, max=200, subtype='PIXEL', update=redraw_gizmos)
    bevel_gizmo_tip_scale: FloatProperty(name='Tip Size', default=100, min=25, max=300, subtype='PERCENTAGE', update=redraw_gizmos)
    bevel_gizmo_cube_highlight: FloatProperty(name='Cube Highlight', subtype='FACTOR', default=0.28820702, min=0, max=1, update=redraw_gizmos)
    bevel_gizmo_cube_shadow: FloatProperty(name='Cube Shadow Brightness', subtype='FACTOR', default=0.47591498, min=0, max=1, update=redraw_gizmos)
    bevel_readout_font_size: FloatProperty(name='Text Size', default=12, min=7, max=48, subtype='PIXEL', update=redraw_gizmos)
    bevel_readout_text_color: FloatVectorProperty(name='Text Color', size=4, subtype='COLOR', default=(1,1,1,1), min=0, max=1, update=redraw_gizmos)
    bevel_readout_background: FloatVectorProperty(name='Background', size=4, subtype='COLOR', default=(.055,.055,.055,.9), min=0, max=1, update=redraw_gizmos)
    bevel_readout_padding_x: FloatProperty(name='Horizontal Padding', default=6, min=0, max=40, subtype='PIXEL', update=redraw_gizmos)
    bevel_readout_padding_y: FloatProperty(name='Vertical Padding', default=4.5, min=0, max=40, subtype='PIXEL', update=redraw_gizmos)
    bevel_readout_offset_x: FloatProperty(name='Cursor Offset X', default=16, min=-200, max=200, subtype='PIXEL', update=redraw_gizmos)
    bevel_readout_offset_y: FloatProperty(name='Cursor Offset Y', default=14, min=-200, max=200, subtype='PIXEL', update=redraw_gizmos)
    bevel_readout_margin: FloatProperty(name='Viewport Margin', default=3, min=0, max=60, subtype='PIXEL', update=redraw_gizmos)
    bevel_numeric_units: EnumProperty(name='Numeric Units', default='BOTH', items=[
        ('METRIC','Metric','Accept metric distance suffixes'),
        ('IMPERIAL','Imperial','Accept imperial distance suffixes'),
        ('BOTH','Both','Accept either system, including mixed-unit expressions')])
    # Keep legacy saved values readable; levels no longer gate tools.
    bevel_controls: EnumProperty(default='PRO', options={'HIDDEN'}, items=[
        ('BASIC','Basic',''),('STANDARD','Standard',''),('PRO','Pro','')])
    bevel_sensitivity: FloatProperty(name='Global Drag Sensitivity', subtype='PERCENTAGE',
        default=100, min=1, max=400, description='Scale continuous bevel drags; segment counts keep their discrete steps')
    bevel_enable_snapping: BoolProperty(name='Increment Snapping', default=True)
    bevel_snap_distance: FloatProperty(name='Distance Increment', subtype='DISTANCE', default=0, min=0,
        description='Zero follows the viewport grid increment')
    bevel_snap_angle: FloatProperty(name='Angle Increment', subtype='ANGLE', default=0, min=0,
        description='Zero follows Blender rotation snap increment')
    bevel_snap_factor: FloatProperty(name='Bias / Profile Increment', default=.1, min=.001, max=1)
    bevel_enable_stack_history: BoolProperty(name='Stack History', default=False,
        description='Remember six polygon bevel recipes for this Blender session; browse with modifier + wheel')
    bevel_history_modifier: EnumProperty(name='Browse Modifier', default='SHIFT', items=[
        ('SHIFT','Shift',''),('CTRL','Ctrl',''),('ALT','Alt','')],
        description='Hold while scrolling: down into stack history, up toward Current. Only while Polygon Bevel is idle')
    bevel_show_gizmo: BoolProperty(name='Gizmo', default=True, update=redraw_gizmos)
    bevel_show_shaping_gizmos: BoolProperty(name='Additional Shaping Gizmos', default=False, update=redraw_gizmos,
        description='Show used Profile, Twist and Bend controls beside the main gizmo; turning this off keeps the original handles')
    bevel_key_layout: StringProperty(default=DEFAULT_LAYOUT, options={'HIDDEN'})
    bevel_bindings: StringProperty(default='', options={'HIDDEN'})
    bevel_extend_modifier: EnumProperty(name='Extend Stage Selection', default='SHIFT', items=[('SHIFT','Shift',''),('CTRL','Ctrl',''),('ALT','Alt','')])
    bevel_fresh_modifier: EnumProperty(name='Start Fresh Stage', default='SHIFT', items=[('SHIFT','Shift','Hold while clicking the inset/extrude gesture'),('CTRL','Ctrl','Hold while clicking the inset/extrude gesture')])
    bevel_snap_modifier: EnumProperty(name='Snap Modifier', default='CTRL', items=[
        ('CTRL','Ctrl','Hold during an adjustment to snap'),
        ('SHIFT','Shift','Press after starting a drag to snap. Shift-click starts a Polygon stage'),
        ('ALT','Alt','Press after starting a drag to snap. Alt-mouse from idle remains navigation')])


for feature in (*FEATURE_ACTIONS, 'support'):
    ModalShortcutPrefs.__annotations__['bevel_enable_'+feature] = BoolProperty(
        name=feature.replace('_',' ').title(), default=False,
        description='Enable controls and shortcuts globally. Existing geometry is preserved. Takes effect on the next bevel')


for action in bevel_bindings.DEFAULTS:
    ModalShortcutPrefs.__annotations__['bevel_key_' + action] = action_preference(action)


def read_shortcuts(tool, prefs):
    tool.enabled_features = {name: getattr(prefs,'bevel_enable_'+name)
                             for name in (*FEATURE_ACTIONS, 'support', 'stack_history')}
    disabled = {action for feature, actions in FEATURE_ACTIONS.items()
                if not tool.enabled_features[feature] for action in actions}
    tool.physical_actions = {a:k for a,k in bevel_bindings.bindings(prefs).items() if a not in disabled}
    tool.action_keys = ACTION_KEYS.copy()
    tool.key_actions = {key:action for action,key in ACTION_KEYS.items() if action != 'all_stages' and action not in disabled}
    tool.shortcut_labels = {name:bevel_bindings.key_label(key) for name,key in bevel_bindings.bindings(prefs).items()}
    tool.snap_modifier = prefs.bevel_snap_modifier if prefs.bevel_enable_snapping else 'NONE'
    tool.extend_modifier = prefs.bevel_extend_modifier
    tool.fresh_modifier = prefs.bevel_fresh_modifier
    tool.history_modifier = prefs.bevel_history_modifier


def snap_state(modifier, event):
    if modifier == 'NONE':
        return False, False
    changed = event.type in ('LEFT_' + modifier, 'RIGHT_' + modifier)
    return changed, event.value == 'PRESS' if changed else getattr(event, modifier.lower())


def gizmo_scale(context):
    prefs = context.preferences.addons[__package__].preferences
    return context.preferences.system.ui_scale * prefs.bevel_gizmo_scale / 100


def gizmo_hidden(tool):
    # All handles yield during an adjustment; completed functions return at idle.
    return bool(not bpy.context.preferences.addons[__package__].preferences.bevel_show_gizmo
                or getattr(tool,'axis',None) or tool.popup_open or tool.numeric_entry
                or tool.adjustment_activity())


def draw_appearance_preferences(layout, prefs):
    header, body = layout.panel('modestbevel_bevel_appearance', default_closed=True)
    header.label(text='Appearance')
    if body is None:
        return
    groups = (
        ('Polygon Surface', ('polygon_bevel_use_subdivision','polygon_bevel_subdivision_limit','polygon_bevel_fast_stage_preview','polygon_bevel_use_matcap','polygon_bevel_surface_tint','polygon_bevel_surface_brightness',
            'polygon_bevel_clean_overlap','polygon_bevel_overlap_strength')),
        ('Polygon Lines & Occlusion', ('polygon_bevel_wire_color','polygon_bevel_wire_opacity',
            'polygon_bevel_hidden_color','polygon_bevel_hidden_opacity',
            'polygon_bevel_cap_hidden_color','polygon_bevel_cap_hidden_opacity',
            'polygon_bevel_use_blender_width','polygon_bevel_line_width','polygon_bevel_cap_width')),
        ('Gizmo', ('bevel_show_shaping_gizmos',) + tuple('bevel_gizmo_'+name for name in ('scale','length','tip_scale','width','opacity','inset_color','shift_color','cube_highlight','cube_shadow'))),
    )
    for title,names in groups:
        section, contents = body.panel('modestbevel_bevel_appearance_'+title, default_closed=True)
        if title == 'Gizmo':
            section.prop(prefs,'bevel_show_gizmo',text='')
        section.label(text=title)
        if contents is not None:
            if title == 'Gizmo':
                contents.enabled = prefs.bevel_show_gizmo
            for name in names:
                row = contents.row()
                if name == 'polygon_bevel_line_width':
                    row.enabled = not prefs.polygon_bevel_use_blender_width
                elif name == 'polygon_bevel_overlap_strength':
                    row.enabled = prefs.polygon_bevel_clean_overlap
                elif name in {'polygon_bevel_subdivision_limit','polygon_bevel_fast_stage_preview'}:
                    row.enabled = prefs.polygon_bevel_use_subdivision
                row.prop(prefs,name)


def draw_value_preferences(layout, prefs):
    header, body = layout.panel('modestbevel_value_settings', default_closed=True)
    header.label(text='Numbers & Value Display')
    if body is None:
        return
    body.prop(prefs, 'bevel_numeric_units')
    body.prop(prefs, 'bevel_cursor_value')
    header, bubble = body.panel('modestbevel_value_appearance', default_closed=True)
    header.label(text='Value Bubble Appearance')
    if bubble is not None:
        for name in ('font_size','text_color','background','padding_x','padding_y','offset_x','offset_y','margin'):
            bubble.prop(prefs,'bevel_readout_'+name)


class MODESTBEVEL_OT_reset_binding(bpy.types.Operator):
    bl_idname = 'modest_bevel.reset_binding'
    bl_label = 'Reset Binding'
    bl_options = {'INTERNAL'}
    action: StringProperty()

    def execute(self, context):
        prefs = context.preferences.addons[__package__].preferences
        if self.action:
            bevel_bindings.assign(prefs,self.action,bevel_bindings.DEFAULTS[self.action])
        else:
            import json
            prefs.bevel_bindings = json.dumps(bevel_bindings.DEFAULTS)
            prefs.bevel_snap_modifier = 'CTRL'
            prefs.bevel_extend_modifier = 'SHIFT'
            prefs.bevel_fresh_modifier = 'SHIFT'
        return {'FINISHED'}


def draw_bindings(layout, prefs, actions):
    for action in actions:
        row = layout.row(align=True)
        row.prop(prefs,'bevel_key_'+action)
        row.operator('modest_bevel.reset_binding',text='',icon='FILE_REFRESH').action = action


def feature_section(layout, prefs, feature, title):
    header, body = layout.panel('modestbevel_feature_'+feature, default_closed=True)
    header.prop(prefs,'bevel_enable_'+feature,text='')
    header.label(text=title)
    if body is not None:
        body.enabled = getattr(prefs,'bevel_enable_'+feature)
    return body


def draw_shortcuts(layout, prefs, context):
    # Core controls have no off switch: they define the tool's safe lifetime.
    header, body = layout.panel('modestbevel_core', default_closed=True)
    header.label(text='Core Bevel')
    if body is None:
        return
    head, launch = body.panel('modestbevel_launch_controls', default_closed=True)
    head.label(text='Launch · Blender Keymap')
    if launch is not None:
        import rna_keymap_ui
        launch.prop(prefs,'bevel_default_shortcut')
        kc = context.window_manager.keyconfigs.user
        km = kc.keymaps.get('Mesh')
        ids = {'mesh.modestbevel_bevel','mesh.modest_bevel','mesh.modestbevel_polygon_bevel',
               'mesh.modestbevel_edge_bevel','mesh.modestbevel_vertex_bevel'}
        found = [item for item in km.keymap_items if item.idname in ids] if km else []
        for item in found:
            rna_keymap_ui.draw_kmi([],kc,km,item,launch,0)
        if not found:
            launch.label(text='Assign Modest Bevel in Keymap or Keymapper.')
    from . import edge_bevel
    for feature,title in (('polygon','Polygon Bevel'),('edge','Edge Bevel'),('vertex','Vertex Bevel')):
        head, settings = body.panel('modestbevel_'+feature+'_defaults', default_closed=True)
        head.prop(prefs,feature+'_bevel',text='')
        head.label(text=title)
        if settings is not None:
            settings.enabled = getattr(prefs,feature+'_bevel')
            if feature == 'polygon':
                settings.label(text='Signed inset and extrusion on faces.')
            elif feature == 'edge':
                edge_bevel.draw_defaults(settings,prefs)
            else:
                settings.prop(prefs,'vertex_bevel_segments')
    body.prop(prefs,'polygon_bevel_drag_direction')
    if prefs.polygon_bevel_drag_direction == 'MODO':
        body.prop(prefs,'polygon_bevel_direction_lock')
    head, settings = body.panel('modestbevel_global_adjustments', default_closed=True)
    head.label(text='Global Sensitivity & Snapping')
    if settings is not None:
        settings.prop(prefs,'bevel_sensitivity')
        settings.prop(prefs,'polygon_bevel_inset_sensitivity')
        settings.prop(prefs,'bevel_enable_snapping')
        snap = settings.column()
        snap.enabled = prefs.bevel_enable_snapping
        for name in ('bevel_snap_modifier','bevel_snap_distance','bevel_snap_angle','bevel_snap_factor'):
            snap.prop(prefs,name)
        snap.label(text='Zero distance / angle follows Blender increments.')
    head, controls = body.panel('modestbevel_core_bindings', default_closed=True)
    head.label(text='Shortcuts')
    if controls is not None:
        draw_bindings(controls,prefs,('drag','segments','repeat','remove_latest','apply','cancel'))
        controls.prop(prefs,'bevel_fresh_modifier')
        controls.label(text='Launch also applies. MMB navigates. Ctrl-Z / Shift-Ctrl-Z undo / redo.')
        controls.operator('modest_bevel.reset_binding',text='Restore Control Defaults',icon='FILE_REFRESH')


def draw_features(layout, prefs, context):
    layout.label(text='Enable features globally. Open a section for settings and shortcuts.')
    layout.label(text='Feature and shortcut changes take effect on the next bevel.')
    draw_shortcuts(layout,prefs,context)
    for feature,title in (('profile','Profile & Spacing'),('twist','Twist'),('bend','Bend'),
                          ('support','Support Edge'),('stage_selection','Stage Selection'),('all_stages','All Stages')):
        body = feature_section(layout,prefs,feature,title)
        if body is None:
            continue
        draw_bindings(body,prefs,FEATURE_ACTIONS.get(feature,()))
        if feature in {'profile','twist','bend'}:
            body.label(text='Tap to engage · Hold to drag · Double-tap to reset')
            body.label(text='Uses Core Bevel sensitivity and snapping.')
        if feature == 'profile':
            body.prop(prefs,'edge_bevel_profile',text='Edge Profile Default')
            body.prop(prefs,'vertex_bevel_profile',text='Vertex Profile Default')
        elif feature == 'bend':
            body.prop(prefs, 'polygon_bevel_bend_segments')
            body.label(text='0 keeps the existing segment count.')
        elif feature == 'support':
            body.label(text='Edge Bevel · Vertical drag with the Segments button')
            body.prop(prefs,'bevel_key_segments')
            body.prop(prefs,'edge_bevel_end_cap')
            body.label(text='Uses Core Bevel sensitivity and snapping.')
        elif feature == 'stage_selection':
            body.prop(prefs,'bevel_extend_modifier')
            for name in ('span_color','span_opacity','span_width','active_stage_color',
                         'active_stage_opacity','active_stage_width','stage_face_opacity','stage_face_hidden_opacity'):
                body.prop(prefs,'polygon_bevel_'+name)
        elif feature == 'all_stages':
            body.label(text='Hold while adjusting · Modifier + double-tap resets all stages')
    body = feature_section(layout,prefs,'stack_history','Stack History')
    if body is not None:
        body.prop(prefs,'bevel_history_modifier')
        body.label(text='Wheel down: older stacks · Wheel up: toward Current')
        body.label(text='Six recipes + Current · Preview while idle · Esc returns to Current')
        body.label(text='Editing or applying saves the displaced Current stack.')
        body.label(text='History lasts until Blender closes; it is separate from mesh Undo.')



def register():
    bpy.utils.register_class(MODESTBEVEL_OT_reset_binding)


def unregister():
    bpy.utils.unregister_class(MODESTBEVEL_OT_reset_binding)


def segment_steps(pixels, ui_scale):
    return int(pixels / (18 * ui_scale))


def stroke_axis(dx, dy, threshold):
    if max(abs(dx), abs(dy)) < max(3, threshold):
        return None
    return 'X' if abs(dx) >= abs(dy) else 'Y'


def snapped(context, prop, value):
    prefs = context.preferences.addons[__package__].preferences
    if prop in {'twist','span_twist','bend_angle','bend_direction'}:
        step = prefs.bevel_snap_angle or context.scene.tool_settings.snap_angle_increment_3d
    elif prop.startswith('cage_') or prop in {'profile_bias', 'segment_bias', 'mirrored_bias', 'span_segment_bias', 'span_bias', 'span_profile_bias','edge_bevel_profile'}:
        step = prefs.bevel_snap_factor
    elif prop == 'percent':
        step = 1
    else:
        overlay = context.space_data.overlay
        step = prefs.bevel_snap_distance or overlay.grid_scale_unit / max(1, overlay.grid_subdivisions)
    return round(value / step) * step if step > 0 else value


def launch_pressed(context, event):
    km = context.window_manager.keyconfigs.user.keymaps.get('Mesh')
    return bool(km and any(item.active and item.idname in {
        'mesh.modestbevel_bevel', 'mesh.modest_bevel','mesh.modest_polygon_bevel','mesh.modest_edge_bevel','mesh.modest_vertex_bevel', 'mesh.modestbevel_polygon_bevel'} and item.type == getattr(event,'original_type',event.type)
        and item.value in {'ANY', event.value} and item.key_modifier == 'NONE'
        and (item.any or all(getattr(item, mod) in {-1, getattr(event, mod)}
                             for mod in ('ctrl','shift','alt','oskey'))) for item in km.keymap_items))


def bound_command(context, event, map_name, commands=None, *, value='PRESS'):
    km = context.window_manager.keyconfigs.user.keymaps.get(map_name)
    if km:
        return next((item for item in km.keymap_items if item.active and
                     (commands is None or item.idname in commands) and item.type == getattr(event,'original_type',event.type)
                     and item.value in {'ANY', value} and item.key_modifier == 'NONE'
                     and (item.any or all(getattr(item, mod) in {-1, getattr(event, mod)}
                                         for mod in ('ctrl','shift','alt','oskey')))), None)


_FRAME = {'view3d.view_selected', 'view3d.view_all'}
_NAVIGATION = _FRAME | {
    'view3d.rotate', 'view3d.move', 'view3d.zoom', 'view3d.dolly',
    'view3d.view_orbit', 'view3d.view_pan', 'view3d.view_roll',
    'view3d.view_axis', 'view3d.view_persportho', 'view3d.view_camera',
    'view3d.view_center_cursor', 'view3d.view_center_pick', 'view3d.zoom_border',
}


def only_modifier(event, modifier):
    return all(getattr(event, name) == (modifier.lower() == name)
               for name in ('shift', 'ctrl', 'alt', 'oskey'))


def route_shortcut(tool, context, event, *, polygon):
    # Numeric entry and stack history have first refusal. Always deliver
    # adjustment releases even if the user pressed Snap during the drag.
    key = event.type
    physical = getattr(event, 'original_type', key)
    if (physical in {'MIDDLEMOUSE', 'MOUSEROTATE', 'MOUSESMARTZOOM', 'NDOF_MOTION'}
            or physical.startswith(('WHEEL', 'TRACKPAD'))):
        tool.interrupt_adjustment()
        return {'PASS_THROUGH'}
    if (event.value not in {'PRESS', 'DOUBLE_CLICK'} or physical.startswith('TIMER')
            or physical.endswith(('_SHIFT', '_CTRL', '_ALT', 'OSKEY'))
            or bevel_bindings.undo_requested(event)):
        return None
    modified = event.ctrl or event.shift or event.alt or event.oskey
    if event.is_repeat and key in tool.key_actions:
        # A held key can keep repeating after navigation ended the stroke.
        return {'RUNNING_MODAL'}
    if modified and polygon:
        if key == 'LEFTMOUSE' and only_modifier(event, tool.fresh_modifier):
            return None
        if (key in {'UP_ARROW', 'DOWN_ARROW'} and tool.enabled_features['stage_selection']
                and only_modifier(event, tool.extend_modifier)):
            return None
    if not modified:
        if key in {'LEFTMOUSE', 'RIGHTMOUSE', 'RET', 'ESC'}:
            return None
        if key in tool.key_actions and (polygon or key == tool.action_keys['profile']):
            return None
        if polygon and key in {'I', 'R', 'BACK_SPACE', 'SPACE', 'UP_ARROW', 'DOWN_ARROW'}:
            return None
    if modified and (launch_pressed(context, event)
                     or bound_command(context, event, 'Screen', {'screen.redo_last'})):
        return None
    binding = bound_command(context, event, '3D View', _NAVIGATION, value=event.value)
    if binding:
        tool.interrupt_adjustment()
        if polygon and binding.idname in _FRAME and tool.masked:
            tool.frame_source(binding)
            return {'RUNNING_MODAL'}
        return {'PASS_THROUGH'}
    if not modified:
        return None
    mesh = bound_command(context, event, 'Mesh', value=event.value)
    if not event.is_repeat and mesh and mesh.idname.startswith(('mesh.', 'transform.')):
        result = tool.finish(context, True) if polygon else tool.finish()
        return result | {'PASS_THROUGH'}
    return {'RUNNING_MODAL'}

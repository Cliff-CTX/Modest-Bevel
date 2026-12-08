"""Shared screen-space controls for the bevel tools."""

from bpy.props import EnumProperty, StringProperty, FloatProperty, FloatVectorProperty

# Shared modeling actions. A tool opts into the actions it implements.
ACTION_KEYS = {'profile': 'D', 'twist': 'T', 'profile_bias': 'F', 'segment_bias': 'S', 'mirrored_bias':'C', 'profile_mode':'V', 'all_stages':'SPACE'}
ACTION_LABELS = {'segment_bias':'Segment Spacing', 'mirrored_bias':'Center Bias', 'profile':'Profile', 'profile_bias':'Profile Bias', 'twist':'Twist', 'profile_mode':'Toggle Profile Mode', 'all_stages':'Hold for All Stages'}
LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ_'
# Keep the letter's stable integer ID even if the available choices change.
KEY_ITEMS = [(key, key, '', i) for i,key in enumerate(LETTERS) if key not in 'BIQRXY']
KEY_ITEMS[-1] = ('SPACE','Space','',LETTERS.index('_'))
DEFAULT_LAYOUT = ''.join('_' if k=='SPACE' else k for k in ACTION_KEYS.values())


def action_preference(action):
    index = tuple(ACTION_KEYS).index(action)

    def layout(prefs):
        keys = list(prefs.bevel_key_layout)
        # Older layouts may already use a newly introduced action's default key.
        for default in DEFAULT_LAYOUT[len(keys):]:
            keys.append(default if default not in keys else next(LETTERS[i] for _,_,_,i in KEY_ITEMS if LETTERS[i] not in keys))
        return keys

    def get(prefs):
        return LETTERS.index(layout(prefs)[index])

    def set_key(prefs, value):
        keys = layout(prefs)
        key = LETTERS[value]
        if key in keys:
            keys[keys.index(key)] = keys[index]
        keys[index] = key
        prefs.bevel_key_layout = ''.join(keys)

    return EnumProperty(name=ACTION_LABELS[action], items=KEY_ITEMS,
                        get=get, set=set_key, default=ACTION_KEYS[action],
                        description=('Hold while making a Polygon Bevel gesture to edit all stages' if action == 'all_stages' else
                                     'Tap to switch between Per Stage and Span Cage' if action == 'profile_mode' else
                                     'Tap, then move and click to confirm, or hold and move. Double-tap to reset. Choosing an occupied action key swaps the two'))


def control_level(context):
    return context.preferences.addons[__package__].preferences.bevel_controls


def draw_level(layout, context, hint=''):
    layout.separator(type='LINE')
    if hint:
        layout.label(text=hint, icon='INFO')
    layout.prop(context.preferences.addons[__package__].preferences, 'bevel_controls')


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
        default=(1., .065, .035), min=0, max=1, update=redraw_gizmos)
    bevel_gizmo_shift_color: FloatVectorProperty(name='Extrusion / Support Edge', subtype='COLOR', size=3,
        default=(.09, .32, 1.), min=0, max=1, update=redraw_gizmos)
    bevel_gizmo_length: FloatProperty(name='Stem Length', default=54, min=12, max=200, subtype='PIXEL', update=redraw_gizmos)
    bevel_gizmo_tip_scale: FloatProperty(name='Tip Size', default=100, min=25, max=300, subtype='PERCENTAGE', update=redraw_gizmos)
    bevel_gizmo_cube_highlight: FloatProperty(name='Cube Highlight', subtype='FACTOR', default=.12, min=0, max=1, update=redraw_gizmos)
    bevel_gizmo_cube_shadow: FloatProperty(name='Cube Shadow Brightness', subtype='FACTOR', default=.67, min=0, max=1, update=redraw_gizmos)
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
    bevel_controls: EnumProperty(name='Controls', default='BASIC', items=[
        ('BASIC','Basic','Inset, extrude, repeat and adjust segments'),
        ('STANDARD','Standard','Add shaping, selected spans and native geometry options'),
        ('PRO','Pro','Include Span Cage and All Stages')])
    bevel_key_layout: StringProperty(default=DEFAULT_LAYOUT, options={'HIDDEN'})
    bevel_snap_modifier: EnumProperty(name='Snap Modifier', default='CTRL', items=[
        ('CTRL','Ctrl','Hold during an adjustment to snap'),
        ('SHIFT','Shift','Press after starting a drag to snap. Shift-click starts a Polygon stage'),
        ('ALT','Alt','Press after starting a drag to snap. Alt-mouse from idle remains navigation')])


for action in ACTION_KEYS:
    ModalShortcutPrefs.__annotations__['bevel_key_' + action] = action_preference(action)


def read_shortcuts(tool, prefs):
    tool.action_keys = {action:getattr(prefs,'bevel_key_' + action) for action in ACTION_KEYS}
    tool.key_actions = {key:action for action,key in tool.action_keys.items() if action != 'all_stages'}
    tool.snap_modifier = prefs.bevel_snap_modifier


def snap_state(modifier, event):
    changed = event.type in ('LEFT_' + modifier, 'RIGHT_' + modifier)
    return changed, event.value == 'PRESS' if changed else getattr(event, modifier.lower())


def gizmo_scale(context):
    prefs = context.preferences.addons[__package__].preferences
    return context.preferences.system.ui_scale * prefs.bevel_gizmo_scale / 100


def gizmo_hidden(tool):
    return bool(getattr(tool,'axis',None) or tool.popup_open or tool.numeric_entry
                or tool.drag or getattr(tool,'segment_drag',None)
                or getattr(tool,'held_adjustment',None) or getattr(tool,'chain_gesture',None))


def draw_appearance_preferences(layout, prefs):
    header, body = layout.panel('modestbevel_bevel_appearance', default_closed=True)
    header.label(text='Appearance')
    if body is None:
        return
    groups = (
        ('Polygon Preview', ('polygon_bevel_wire_color','polygon_bevel_wire_opacity',
            'polygon_bevel_hidden_color','polygon_bevel_hidden_opacity',
            'polygon_bevel_cap_hidden_color','polygon_bevel_cap_hidden_opacity',
            'polygon_bevel_use_blender_width','polygon_bevel_line_width','polygon_bevel_cap_width',
            'polygon_bevel_use_matcap','polygon_bevel_surface_tint','polygon_bevel_surface_brightness')),
        ('Stage Selection', ('polygon_bevel_span_color','polygon_bevel_span_opacity','polygon_bevel_span_width',
            'polygon_bevel_active_stage_color','polygon_bevel_active_stage_opacity','polygon_bevel_active_stage_width')),
        ('Gizmo', tuple('bevel_gizmo_'+name for name in ('scale','length','tip_scale','width','opacity','inset_color','shift_color','cube_highlight','cube_shadow'))),
        ('Value Bubble', tuple('bevel_readout_'+name for name in ('font_size','text_color','background','padding_x','padding_y','offset_x','offset_y','margin'))),
    )
    for title,names in groups:
        section, contents = body.panel('modestbevel_bevel_appearance_'+title, default_closed=True)
        section.label(text=title)
        if contents is not None:
            for name in names:
                row = contents.row()
                if name == 'polygon_bevel_line_width':
                    row.enabled = not prefs.polygon_bevel_use_blender_width
                row.prop(prefs,name)


def draw_shortcuts(layout, prefs, context):
    header, body = layout.panel('modestbevel_bevel_modal_shortcuts', default_closed=True)
    header.label(text='Modal Shortcuts')
    if body:
        body.label(text='Tap Profile Mode to switch. Tap or hold other keys to adjust, double-tap to reset.')
        for action in ACTION_LABELS:
            if prefs.bevel_controls == 'BASIC' and action != 'profile':
                continue
            if prefs.bevel_controls != 'PRO' and action in {'all_stages','profile_mode'}:
                continue
            body.prop(prefs, 'bevel_key_' + action)
        assigned = {getattr(prefs, 'bevel_key_' + action) for action in ACTION_KEYS}
        maps = context.window_manager.keyconfigs.user.keymaps
        for map_name, operators in (('Mesh', {'mesh.modestbevel_bevel', 'mesh.modest_bevel','mesh.modest_polygon_bevel','mesh.modest_edge_bevel','mesh.modest_vertex_bevel','mesh.modestbevel_polygon_bevel','mesh.modestbevel_edge_bevel','mesh.modestbevel_vertex_bevel'}),
                                    ('Screen', {'screen.redo_last'})):
            km = maps.get(map_name)
            if km:
                for item in km.keymap_items:
                    if (item.active and item.idname in operators and item.type in assigned
                            and item.key_modifier == 'NONE' and (item.any or not any(
                                (item.ctrl,item.shift,item.alt,item.oskey)))):
                        body.label(text=f'{item.type} also runs {item.name}.', icon='ERROR')
        body.prop(prefs, 'bevel_snap_modifier')
        body.label(text='After adjusting a control, type on the numpad for numbers and arithmetic.')
        if prefs.bevel_snap_modifier == 'SHIFT':
            body.label(text='Press Shift after starting a drag. Shift-click starts a fresh polygon stage.')
        elif prefs.bevel_snap_modifier == 'ALT':
            body.label(text='Press Alt after starting a drag. Alt-mouse from idle navigates.')
        body.label(text='Changes take effect on the next bevel. Occupied action keys swap.')


def segment_steps(pixels, ui_scale):
    return int(pixels / (18 * ui_scale))


def stroke_axis(dx, dy, threshold):
    if max(abs(dx), abs(dy)) < max(3, threshold):
        return None
    return 'X' if abs(dx) >= abs(dy) else 'Y'


def snapped(context, prop, value):
    if prop in {'twist','span_twist','cage_twist'}:
        step = context.scene.tool_settings.snap_angle_increment_3d
    elif prop.startswith('cage_') or prop in {'profile_bias', 'segment_bias', 'mirrored_bias', 'span_segment_bias', 'span_bias', 'span_profile_bias','edge_bevel_profile'}:
        step = .1
    elif prop == 'percent':
        step = 1
    else:
        overlay = context.space_data.overlay
        step = overlay.grid_scale_unit / max(1, overlay.grid_subdivisions)
    return round(value / step) * step if step > 0 else value


def launch_pressed(context, event):
    km = context.window_manager.keyconfigs.user.keymaps.get('Mesh')
    return bool(km and any(item.active and item.idname in {
        'mesh.modestbevel_bevel', 'mesh.modest_bevel','mesh.modest_polygon_bevel','mesh.modest_edge_bevel','mesh.modest_vertex_bevel', 'mesh.modestbevel_polygon_bevel'} and item.type == event.type
        and item.value in {'ANY', event.value} and item.key_modifier == 'NONE'
        and (item.any or all(getattr(item, mod) in {-1, getattr(event, mod)}
                             for mod in ('ctrl','shift','alt','oskey'))) for item in km.keymap_items))


def bound_command(context, event, map_name, commands=None):
    km = context.window_manager.keyconfigs.user.keymaps.get(map_name)
    if km:
        return next((item for item in km.keymap_items if item.active and
                     (commands is None or item.idname in commands) and item.type == event.type
                     and item.value in {'ANY', 'PRESS'} and item.key_modifier == 'NONE'
                     and (item.any or all(getattr(item, mod) in {-1, getattr(event, mod)}
                                         for mod in ('ctrl','shift','alt','oskey')))), None)

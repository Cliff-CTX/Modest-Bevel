# SPDX-License-Identifier: GPL-3.0-or-later
"""Small POST_PIXEL value label shared by the three bevels."""
from math import degrees

import blf
import bpy
import gpu
from gpu_extras.batch import batch_for_shader
from . import bevel_numbers


def scope_label(tool):
    polygon = getattr(tool, 'supports_polygon_directions', False)
    if getattr(tool, 'chain_started', None) is not None:
        return 'All stages'
    if polygon and tool.stage_selection.active:
        first, last = tool.stage_selection.bounds(len(tool.previous_stages)+1)
        return f'Stages {first+1}-{last+1}'
    return 'Current stage' if polygon else 'Selected ' + tool.selection_name


def viewport_bounds(context):
    """Drawable bounds excluding visible sidebars, headers and shelves."""
    region = context.region
    left, right, bottom, top = 0, region.width, 0, region.height
    for panel in context.area.regions:
        if panel.type in {'TOOLS', 'UI'} and panel.width > 1:
            if panel.alignment == 'LEFT':
                left = max(left, panel.x + panel.width - region.x)
            elif panel.alignment == 'RIGHT':
                right = min(right, panel.x - region.x)
        elif panel.type in {'HEADER', 'TOOL_HEADER', 'ASSET_SHELF', 'ASSET_SHELF_HEADER'} and panel.height > 1:
            if panel.alignment == 'TOP':
                top = min(top, panel.y - region.y)
            elif panel.alignment == 'BOTTOM':
                bottom = max(bottom, panel.y + panel.height - region.y)
    return left, right, bottom, top


def update(tool, context, event):
    previous = getattr(tool, 'cursor_readout', None)
    prefs = context.preferences.addons[__package__].preferences
    current = None
    typing = getattr(tool, 'numeric_entry', None)
    if typing:
        # Keep the typing bubble anchored even when the pointer crosses another region.
        current = (previous if previous and previous[0] != 'STACK_HISTORY' else
                   (typing['prop'], event.mouse_x-tool.region.x, event.mouse_y-tool.region.y))
    elif prefs.bevel_cursor_value and not tool.popup_open and event.type != 'WINDOW_DEACTIVATE':
        prop = tool.readout_property()
        if getattr(tool,'stack_readout','') and (getattr(tool,'stack_current',None) is not None
                or event.type in {'WHEELUPMOUSE','WHEELDOWNMOUSE'}):
            prop = 'STACK_HISTORY'
        if prop:
            current = (prop, event.mouse_x - tool.region.x, event.mouse_y - tool.region.y)
    if current != previous:
        tool.cursor_readout = current
        tool.region.tag_redraw()


def label(tool, context, prop):
    if prop == 'STACK_HISTORY':
        return tool.stack_readout
    if getattr(tool, 'numeric_entry', None):
        return bevel_numbers.label(tool)
    field = tool.properties.bl_rna.properties[prop]
    value = getattr(tool, prop)
    gesture = getattr(tool, 'chain_gesture', None)
    selected_change = bool(gesture and gesture.get('selection'))
    if selected_change:
        value = gesture['delta']
    units = context.scene.unit_settings
    if prop == 'segments' and getattr(tool, 'drag_counts', None):
        counts = tool.last_drag_counts
        lo, hi = min(counts), max(counts)
        number = str(lo) if lo == hi else f'{lo}–{hi}'
    elif field.subtype == 'DISTANCE' and units.system != 'NONE':
        number = bpy.utils.units.to_string(units.system, 'LENGTH', value * units.scale_length, precision=4)
    elif field.subtype == 'ANGLE':
        number = f'{value:.3g} rad' if units.system_rotation == 'RADIANS' else f'{degrees(value):.1f}°'
    elif prop == 'percent':
        return f'Amount  {value:.4g}%'
    else:
        number = f'{value:.4g}'
    return f'{field.name}{" change" if selected_change else ""}  {number}'


def draw(tool, context):
    entry = getattr(tool, 'cursor_readout', None)
    typing = getattr(tool, 'numeric_entry', None)
    if not entry or tool.popup_open or (not typing and not context.preferences.addons[__package__].preferences.bevel_cursor_value):
        return
    prop, mx, my = entry
    text = label(tool, context, prop)
    prefs = context.preferences.addons[__package__].preferences
    scale = context.preferences.system.ui_scale
    blf.size(0, round(prefs.bevel_readout_font_size * scale))
    tw, _ = blf.dimensions(0, text)
    _, th = blf.dimensions(0, 'Hg')
    width, height = tw + 2*prefs.bevel_readout_padding_x * scale, th + 2*prefs.bevel_readout_padding_y * scale
    left, right, bottom, top = viewport_bounds(context)
    pad = prefs.bevel_readout_margin * scale
    x = round(max(left + pad, min(mx + prefs.bevel_readout_offset_x*scale, right - width - pad)))
    y = round(max(bottom + pad, min(my + prefs.bevel_readout_offset_y*scale, top - height - pad)))
    if getattr(tool, 'readout_quad', None) is None:
        tool.readout_shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        tool.readout_quad = batch_for_shader(tool.readout_shader, 'TRI_FAN',
            {'pos': [(0,0,0),(1,0,0),(1,1,0),(0,1,0)]})
    previous = gpu.state.blend_get()
    try:
        gpu.state.blend_set('ALPHA')
        with gpu.matrix.push_pop():
            gpu.matrix.translate((x,y,0))
            gpu.matrix.scale((width,height,1))
            tool.readout_shader.bind()
            tool.readout_shader.uniform_float('color', prefs.bevel_readout_background)
            tool.readout_quad.draw(tool.readout_shader)
        blf.color(0, *prefs.bevel_readout_text_color)
        blf.position(0, x + prefs.bevel_readout_padding_x*scale, y + (prefs.bevel_readout_padding_y+.5)*scale, 0)
        blf.draw(0, text)
    finally:
        gpu.state.blend_set(previous)

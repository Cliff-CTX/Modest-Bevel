# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional read-only feedback panel, independent of cursor bubbles and gizmos."""
from dataclasses import dataclass

import blf
import bpy
import gpu
from bpy.props import BoolProperty, FloatProperty, FloatVectorProperty
from gpu_extras.batch import batch_for_shader

from . import bevel_numbers, bevel_readout
from .bevel_gestures import redraw_gizmos, snap_state
from .bevel_ui import source_signature, route_interface


class FeedbackPreferences:
    bevel_feedback_panel: BoolProperty(name='Feedback Panel', default=False, update=redraw_gizmos,
        description='Show a separate movable panel with the current value, scope, snapping and notices')
    bevel_feedback_position: FloatVectorProperty(name='Feedback Position', size=2, default=(.04, .82),
        min=0, max=1, options={'HIDDEN'}, update=redraw_gizmos,
        description='Remember the panel header position relative to the available viewport')
    bevel_feedback_width: FloatProperty(name='Panel Width', default=320, min=200, max=640,
        subtype='PIXEL', update=redraw_gizmos)


def draw_preferences(layout, prefs):
    header, body = layout.panel('modestbevel_feedback_panel', default_closed=True)
    header.prop(prefs, 'bevel_feedback_panel', text='')
    header.label(text='Feedback Panel')
    if body is not None:
        body.enabled = prefs.bevel_feedback_panel
        body.prop(prefs, 'bevel_feedback_width')
        body.label(text='Drag its header in the viewport; position is remembered.')
        body.label(text='Uses the value bubble text size and colors.')


def initialize(tool):
    tool.feedback_drag = None
    tool.feedback_snap_active = False
    tool.feedback_signature = None
    tool.feedback_shader = tool.feedback_quad = None


def cleanup(tool):
    tool.feedback_drag = None
    tool.feedback_shader = tool.feedback_quad = None


def current_property(tool):
    typing = tool.numeric_entry
    if typing:
        return typing['prop']
    prop = tool.readout_property()
    if prop:
        return prop
    chain = getattr(tool, 'chain_gesture', None)
    if chain and chain['prop']:
        return chain['prop']
    held = getattr(tool, 'held_adjustment', None)
    if held:
        return tool.adjusted_property(held[0])
    if getattr(tool, 'segment_drag', None) is not None:
        return 'segments'
    drag = getattr(tool, 'drag', None)
    if isinstance(drag, dict) and drag['axis']:
        return drag['axis'][0]
    target = tool.numeric_target
    return target[0] if target and target[1] == bevel_numbers.scope(tool) else None


def lines(tool, context):
    prop = current_property(tool)
    rows = [tool.bl_label, 'Scope: ' + bevel_readout.scope_label(tool)]
    if prop:
        rows.append(bevel_readout.label(tool, context, prop))
    elif getattr(tool, 'supports_polygon_directions', False):
        rows.extend(bevel_readout.label(tool, context, name) for name in ('inset', 'shift', 'segments'))
    else:
        rows.extend(bevel_readout.label(tool, context, name) for name in (tool.amount_field(), 'edge_bevel_segments'))
    modifier = tool.snap_modifier
    rows.append('Snap: disabled' if modifier == 'NONE' else
                f'Snap: {modifier.title()} - {"on" if tool.feedback_snap_active else "off"}')
    if getattr(tool, 'stack_current', None) is not None:
        rows.append(f'Stack History: {tool.stack_position}/{len(tool.stack_entries)}')
    notice = getattr(tool, 'action_hint', '')
    if not notice and hasattr(tool, 'adjustment_hint'):
        notice = tool.adjustment_hint(prop)
    support = getattr(tool, 'support_note', '')
    for text in dict.fromkeys((notice, support)):
        if text:
            rows.append('Note: ' + text.strip())
    return tuple(rows)


def update(tool, context, event):
    prefs = context.preferences.addons[__package__].preferences
    if not prefs.bevel_feedback_panel:
        return
    tool.feedback_snap_active = False if event.type == 'WINDOW_DEACTIVATE' else snap_state(tool.snap_modifier, event)[1]
    signature = lines(tool, context)
    if signature != tool.feedback_signature:
        tool.feedback_signature = signature
        tool.region.tag_redraw()


@dataclass(frozen=True)
class Panel:
    x: float
    top: float
    width: float
    height: float
    header: float
    line_height: float
    rows: tuple

    def contains(self, x, y):
        return self.x <= x <= self.x+self.width and self.top-self.height <= y <= self.top

    def on_header(self, x, y):
        return self.x <= x <= self.x+self.width and self.top-self.header <= y <= self.top


def _wrapped(text, width):
    line = ''
    for word in text.split():
        candidate = line + (' ' if line else '') + word
        if blf.dimensions(0, candidate)[0] <= width:
            line = candidate
            continue
        if line:
            yield line
            line = ''
        # Typed expressions need not contain spaces.
        for character in word:
            if line and blf.dimensions(0, line+character)[0] > width:
                yield line
                line = ''
            line += character
    if line:
        yield line


def layout(tool, context):
    prefs = context.preferences.addons[__package__].preferences
    if not prefs.bevel_feedback_panel or tool.popup_open:
        return None
    scale = context.preferences.system.ui_scale
    left, right, bottom, top = bevel_readout.viewport_bounds(context)
    margin, padding = 6*scale, 9*scale
    width = max(1., min(prefs.bevel_feedback_width*scale, right-left-2*margin))
    font = max(7, round(prefs.bevel_readout_font_size*scale))
    blf.size(0, font)
    line_height = font+6*scale
    header = line_height+6*scale
    rows = tuple(part for text in lines(tool, context) for part in _wrapped(text, max(1, width-2*padding)))
    max_rows = max(0, int((top-bottom-2*margin-header-padding)/line_height))
    if len(rows) > max_rows:
        rows = (*rows[:max(0, max_rows-1)], '...') if max_rows else ()
    height = header+padding+len(rows)*line_height
    drag = tool.feedback_drag
    position = drag['position'] if drag else prefs.bevel_feedback_position
    x = max(left+margin, min(left+position[0]*(right-left), right-width-margin))
    y = max(bottom+height+margin, min(bottom+position[1]*(top-bottom), top-margin))
    return Panel(x, y, width, height, header, line_height, rows)


def _rectangle(tool, x, y, width, height, color):
    with gpu.matrix.push_pop():
        gpu.matrix.translate((x, y, 0))
        gpu.matrix.scale((width, height, 1))
        tool.feedback_shader.bind()
        tool.feedback_shader.uniform_float('color', color)
        tool.feedback_quad.draw(tool.feedback_shader)


def draw(tool, context):
    panel = layout(tool, context)
    if panel is None:
        return
    prefs = context.preferences.addons[__package__].preferences
    scale = context.preferences.system.ui_scale
    if tool.feedback_quad is None:
        tool.feedback_shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        tool.feedback_quad = batch_for_shader(tool.feedback_shader, 'TRI_FAN',
            {'pos': [(0,0,0), (1,0,0), (1,1,0), (0,1,0)]})
    blend, depth, mask = gpu.state.blend_get(), gpu.state.depth_test_get(), gpu.state.depth_mask_get()
    try:
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('NONE')
        gpu.state.depth_mask_set(False)
        color = tuple(prefs.bevel_readout_background)
        _rectangle(tool, panel.x, panel.top-panel.height, panel.width, panel.height, color)
        header_color = (*(min(1., c*1.35+.03) for c in color[:3]), color[3])
        _rectangle(tool, panel.x, panel.top-panel.header, panel.width, panel.header, header_color)
        blf.color(0, *prefs.bevel_readout_text_color)
        blf.position(0, panel.x+9*scale, panel.top-panel.header+7*scale, 0)
        blf.draw(0, 'Feedback  :: drag')
        y = panel.top-panel.header-panel.line_height
        for text in panel.rows:
            blf.position(0, panel.x+9*scale, y, 0)
            blf.draw(0, text)
            y -= panel.line_height
    finally:
        gpu.state.blend_set(blend)
        gpu.state.depth_test_set(depth)
        gpu.state.depth_mask_set(mask)


def _commit_position(tool, context):
    if tool.feedback_drag:
        context.preferences.addons[__package__].preferences.bevel_feedback_position = tool.feedback_drag['position']
    tool.feedback_drag = None
    tool.region.tag_redraw()


def pause(tool, context):
    _commit_position(tool, context)


def input_event(tool, context, event):
    """Consume panel UI before modeling or gizmo input sees its mouse events."""
    prefs = context.preferences.addons[__package__].preferences
    if not prefs.bevel_feedback_panel:
        tool.feedback_drag = None
        return
    physical = getattr(event, 'original_type', event.type)
    drag = tool.feedback_drag
    if drag:
        if event.type == 'WINDOW_DEACTIVATE' or context.window != tool.window:
            _commit_position(tool, context)
            return
        if event.type == 'ESC' and event.value == 'PRESS':
            tool.feedback_drag = None
            tool.region.tag_redraw()
            routed = route_interface(tool, context, event)
            return routed if routed and routed & {'FINISHED','CANCELLED'} else {'RUNNING_MODAL'}
        if event.type == 'MOUSEMOVE' or (physical == 'LEFTMOUSE' and event.value == 'RELEASE'):
            with context.temp_override(window=tool.window, area=tool.area, region=tool.region):
                panel = layout(tool, context)
                left, right, bottom, top = bevel_readout.viewport_bounds(context)
                x = event.mouse_x-tool.region.x-drag['offset'][0]
                y = event.mouse_y-tool.region.y-drag['offset'][1]
                margin = 6*context.preferences.system.ui_scale
                x = max(left+margin, min(x, right-panel.width-margin))
                y = max(bottom+panel.height+margin, min(y, top-margin))
                if drag['movable']:
                    drag['position'] = ((x-left)/max(1, right-left), (y-bottom)/max(1, top-bottom))
            tool.region.tag_redraw()
            if physical == 'LEFTMOUSE' and event.value == 'RELEASE':
                _commit_position(tool, context)
                routed = route_interface(tool, context, event)
                if routed and routed & {'FINISHED','CANCELLED'}:
                    return routed
            return {'RUNNING_MODAL'}
        return {'RUNNING_MODAL'}
    if (context.window != tool.window or context.area != tool.area or tool.popup_open or tool.numeric_entry
            or physical != 'LEFTMOUSE' or event.value != 'PRESS'
            or event.ctrl or event.alt or event.shift or event.oskey):
        return
    panel = layout(tool, context)
    x, y = event.mouse_x-tool.region.x, event.mouse_y-tool.region.y
    if panel is None or not panel.contains(x, y):
        return
    # Validate outside edits before replacing the interface guard.
    routed = route_interface(tool, context, event)
    if routed and routed & {'FINISHED', 'CANCELLED'}:
        return routed
    tool.pause_interaction(context)
    tool.interface_guard = source_signature(tool)
    tool.interface_paused = True
    tool.interface_drag_key = None
    tool.feedback_drag = {'offset': (x-panel.x, y-panel.top),
                          'position': tuple(prefs.bevel_feedback_position),
                          'movable': panel.on_header(x, y)}
    return {'RUNNING_MODAL'}

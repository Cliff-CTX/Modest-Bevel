# SPDX-License-Identifier: GPL-3.0-or-later
"""Grouped screen-space feedback and picking for the existing bevel gestures.

Groups describe the action; their handles still use the tool's horizontal drag
adapters. Drawing and picking share the same paths and markers.
"""
from dataclasses import dataclass
from math import cos, sin, pi, tanh

import blf
import gpu
from mathutils import Vector
from bpy_extras.view3d_utils import location_3d_to_region_2d
from gpu_extras.batch import batch_for_shader

from .bevel_lines import bind_lines
from .bevel_readout import scope_label


GROUPS = {
    'profile': ('PROFILE', ('profile', 'profile_bias')),
    'profile_bias': ('PROFILE', ('profile', 'profile_bias')),
    'segment_bias': ('SPACING', ('segment_bias', 'mirrored_bias', 'segments')),
    'mirrored_bias': ('SPACING', ('segment_bias', 'mirrored_bias', 'segments')),
    'segments': ('SPACING', ('segment_bias', 'mirrored_bias', 'segments')),
    'bend_angle': ('BEND', ('bend_angle', 'bend_direction')),
    'bend_direction': ('BEND', ('bend_angle', 'bend_direction')),
    'twist': ('TWIST', ('twist',)),
}
LABELS = {'profile': 'Profile', 'profile_bias': 'Peak', 'segment_bias': 'Spacing',
          'mirrored_bias': 'Center', 'segments': 'Segments', 'twist': 'Twist',
          'bend_angle': 'Angle', 'bend_direction': 'Direction'}
ALIASES = {'edge_bevel_profile': 'profile', 'edge_bevel_segments': 'segments',
           'miter_offset': 'support', 'amount': 'inset', 'percent': 'inset',
           'span_profile': 'profile', 'span_profile_bias': 'profile_bias',
           'span_segment_bias': 'segment_bias', 'span_bias': 'mirrored_bias',
           'span_twist': 'twist'}


@dataclass(frozen=True)
class GroupState:
    name: str
    active: str
    actions: tuple
    scope: str


@dataclass
class Control:
    action: str
    paths: tuple
    markers: tuple
    label: Vector


@dataclass
class GroupLayout:
    state: GroupState
    center: Vector
    radius: float
    controls: tuple


def visible(tool, prefs):
    return prefs.bevel_show_gizmo and not tool.popup_open and not tool.numeric_entry


def state(tool):
    action = None
    chain = getattr(tool, 'chain_gesture', None)
    held = getattr(tool, 'held_adjustment', None)
    drag = getattr(tool, 'drag', None)
    if chain:
        action = tool.key_actions.get(chain['key'], chain['prop'])
    elif held:
        action = tool.key_actions.get(held[0])
    elif getattr(tool, 'segment_drag', None) is not None:
        action = 'segments'
    elif isinstance(drag, dict):
        action = drag['axis'][0] if drag['axis'] else ('segments' if drag['key'] == 'RIGHTMOUSE' else 'bevel')
    elif drag:
        handle = getattr(tool, 'handle_drag', None)
        axis = getattr(tool, 'axis', None) or getattr(tool, 'stroke_axis', None)
        action = handle[0] if handle else {'Inset': 'inset', 'Shift': 'shift'}.get(axis, 'bevel')
    if not action:
        return None
    action = ALIASES.get(action, action)
    polygon = getattr(tool, 'supports_polygon_directions', False)
    scope = scope_label(tool)
    name, actions = GROUPS.get(action, ('BEVEL', ('inset', 'shift' if polygon else 'support')))
    if not polygon:
        actions = tuple(a for a in actions if a in {'profile', 'segments', 'inset'} or
                        (a == 'support' and tool.supports_strips and tool.enabled_features['support']))
    elif name == 'SPACING' and not tool.enabled_features['profile']:
        actions = ('segments',)
    return GroupState(name, action, actions, scope)


def value(tool, action):
    prop = {'profile': 'edge_bevel_profile', 'segments': 'edge_bevel_segments'}.get(action, action)
    if getattr(tool, 'supports_polygon_directions', False):
        prop = action
        if tool.stage_selection.active:
            selected = tool.selection_view()
            if action == 'segments':
                return selected[2]
            if action in tool.stack_option_names:
                return selected[4][tool.stack_option_names.index(action)]
    return getattr(tool, prop, 0.)


def layout(tool, context, handles, scale):
    current = state(tool)
    if current is None or not handles:
        return None
    origin = next(iter(handles.values()))[0].copy()
    anchor = getattr(tool, 'gizmo_anchor', None)
    if anchor is not None and current.name != 'BEVEL':
        origin = location_3d_to_region_2d(tool.region, context.region_data, tool.obj.matrix_world @ anchor)
        if origin is None:
            return None
    prefs = context.preferences.addons[__package__].preferences
    radius = max(28., prefs.bevel_gizmo_length*.85)*scale
    margin_x = min(radius*1.5+65*scale, tool.region.width/2)
    margin_y = min(radius+36*scale, tool.region.height/2)
    center = Vector((max(margin_x, min(origin.x, tool.region.width-margin_x)),
                     max(margin_y, min(origin.y, tool.region.height-margin_y))))
    def point(x, y):
        return center + Vector((x*radius, y*radius))
    def circle(r=1., start=0., sweep=2*pi):
        return tuple(point(r*cos(start+sweep*i/48), r*sin(start+sweep*i/48)) for i in range(49))
    controls = []
    if current.name == 'TWIST':
        angle = value(tool, 'twist')
        marker = point(cos(angle), sin(angle))
        controls.append(Control('twist', (circle(),), (marker,), point(1.15, .12)))
    elif current.name == 'BEND':
        direction, angle = value(tool, 'bend_direction'), value(tool, 'bend_angle')
        turn = max(-2*pi, min(2*pi, angle))
        marker = point(.65*cos(turn), .65*sin(turn))
        paths = (circle(.65, 0., pi), circle(.65, 0., turn)) if abs(turn) > .001 else (circle(.65, 0., pi),)
        controls.append(Control('bend_angle', paths, (marker,), point(-.8, -.3)))
        marker = point(cos(direction), sin(direction))
        controls.append(Control('bend_direction', (circle(), (center, marker)), (marker,), point(.8, -1.2)))
    elif current.name == 'PROFILE':
        polygon = getattr(tool, 'supports_polygon_directions', False)
        amount = value(tool, 'profile')
        if polygon:
            amount /= max(abs(tool.shift), abs(tool.inset), .001)
        else:
            amount = (amount-.5)*2
        bulge = (.0 if polygon else .3) + .6*tanh(amount)
        curve = tuple(point(bulge*sin(pi*i/24), -1+2*i/24) for i in range(25))
        marker = point(bulge+.4, 0)
        controls.append(Control('profile', (curve, (point(bulge, 0), marker)), (marker,), point(.65, -.28)))
        if 'profile_bias' in current.actions:
            marker = point(-.65, .9*value(tool, 'profile_bias'))
            controls.append(Control('profile_bias', ((point(-.65, -1), point(-.65, 1)),),
                                    (marker,), point(-1.3, -1.28)))
    elif current.name == 'SPACING':
        spacing = 4**(-value(tool, 'segment_bias'))
        center_bias = 4**value(tool, 'mirrored_bias')
        count = max(1, min(16, int(value(tool, 'segments'))))
        def spread(t):
            return t/(t+(1-t)*spacing)
        def mirrored(t):
            x = 2*t-1
            radius = abs(x)/(abs(x)+(1-abs(x))*center_bias)
            return .5*(1+(radius if x >= 0 else -radius))
        for action, y, distribution in (('segment_bias', .45, spread), ('mirrored_bias', -.45, mirrored)):
            paths = [(point(-1, y), point(1, y))]
            for i in range(count+1):
                x = 2*distribution(i/count)-1
                paths.append((point(x, y-.1), point(x, y+.1)))
            bias = value(tool, action)
            extent = .55-.35*tanh(bias)
            markers = ((point(-extent, y), point(extent, y)) if action == 'mirrored_bias' else
                       (point(.6*tanh(bias), y),))
            controls.append(Control(action, tuple(paths), markers, point(-1.05, y-.3)))
        x = 1.4
        controls.append(Control('segments', ((point(x, -.75), point(x, .75)),),
                                (point(x, 0),), point(.85, -1.3)))
    return GroupLayout(current, center, radius, tuple(c for c in controls if c.action in current.actions))


def pick(group, mouse, scale, tip_scale=1., stem_width=1.4):
    markers = [((mouse-marker).length, control.action) for control in group.controls for marker in control.markers]
    if markers and min(markers)[0] <= max(10, 6*tip_scale)*scale:
        return min(markers)[1]
    candidates = []
    for control in group.controls:
        for path in control.paths:
            for a, b in zip(path, path[1:]):
                vector = b-a
                t = max(0., min(1., (mouse-a).dot(vector)/max(vector.length_squared, 1e-12)))
                candidates.append(((mouse-a-vector*t).length, control.action))
    return min(candidates)[1] if candidates and min(candidates)[0] <= max(6, stem_width*.8+3)*scale else None


def _polygon(tool, points, color):
    positions = [(*point, 0) for i in range(1, len(points)-1) for point in (points[0], points[i], points[i+1])]
    tool.surface_shader.bind()
    batch_for_shader(tool.surface_shader, 'TRIS', {'pos': positions, 'color': [color]*len(positions)}).draw(tool.surface_shader)


def _label(tool, text, position, prefs, scale):
    blf.size(0, max(8, round(prefs.bevel_readout_font_size*.85*scale)))
    width, height = blf.dimensions(0, text)
    x, y = position
    pad = 3*scale
    x = max(pad, min(x, tool.region.width-width-pad))
    y = max(pad, min(y, tool.region.height-height-pad))
    _polygon(tool, (Vector((x-pad, y-pad)), Vector((x+width+pad, y-pad)),
                    Vector((x+width+pad, y+height+pad)), Vector((x-pad, y+height+pad))), prefs.bevel_readout_background)
    blf.color(0, *prefs.bevel_readout_text_color)
    blf.position(0, x, y, 0)
    blf.draw(0, text)


def draw(tool, context, group, scale):
    prefs = context.preferences.addons[__package__].preferences
    blend, depth, mask = gpu.state.blend_get(), gpu.state.depth_test_get(), gpu.state.depth_mask_get()
    try:
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('NONE')
        gpu.state.depth_mask_set(False)
        if getattr(tool, 'gizmo_line_shader', None) is None:
            tool.gizmo_line_shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        for index, control in enumerate(group.controls):
            active = control.action == group.state.active
            base = prefs.bevel_gizmo_inset_color if index % 2 == 0 else prefs.bevel_gizmo_shift_color
            color = (*(c+(1-c)*.4 if active else c for c in base), prefs.bevel_gizmo_opacity*(1 if active else .65))
            shader = tool.gizmo_line_shader
            bind_lines(shader, gpu.state.viewport_get()[2:], prefs.bevel_gizmo_width*scale*(1.6 if active else 1),
                       context.preferences.system.use_edit_mode_smooth_wire)
            shader.uniform_float('color', color)
            positions = [(*point, 0) for path in control.paths for a, b in zip(path, path[1:]) for point in (a, b)]
            if positions:
                batch_for_shader(shader, 'LINES', {'pos': positions}).draw(shader)
            for marker in control.markers:
                r = (5 if active else 4)*scale*prefs.bevel_gizmo_tip_scale/100
                points = tuple(marker + Vector((cos(i*pi/2), sin(i*pi/2)))*r for i in range(4))
                _polygon(tool, points, color)
            key = tool.shortcut_labels.get(control.action, '')
            _label(tool, f'{key} {LABELS[control.action]}', control.label, prefs, scale)
        title = group.state.name.title() + ' | ' + group.state.scope
        _label(tool, title, group.center+Vector((-group.radius, group.radius+12*scale)), prefs, scale)
    finally:
        gpu.state.blend_set(blend)
        gpu.state.depth_test_set(depth)
        gpu.state.depth_mask_set(mask)


class GizmoEvent:
    def __init__(self, source, key):
        self.source, self.type = source, key
        self.original_type = getattr(source, 'original_type', source.type)

    def __getattr__(self, name):
        return getattr(self.source, name)


def input_event(tool, context, event, scale):
    """Route a picked control through existing shaping/segment adapters."""
    physical = getattr(event, 'original_type', event.type)
    ignored = tool.gizmo_ignored_releases
    if physical in ignored and event.value == 'RELEASE':
        ignored.remove(physical)
        return event, {'RUNNING_MODAL'}
    bridge = tool.gizmo_mouse_action
    if bridge and physical == 'LEFTMOUSE' and event.value == 'RELEASE':
        tool.gizmo_mouse_action = None
        if bridge == 'RIGHTMOUSE':
            chain = getattr(tool, 'chain_gesture', None)
            moved = chain['moved'] if chain else getattr(tool, 'segment_moved', False)
            if not moved:
                # Picking a slice-count control is never a right-click Apply.
                if chain:
                    tool.end_chain_gesture()
                tool.segment_drag = None
                tool.drag = None
                tool.checkpoint()
                if getattr(tool, 'supports_polygon_directions', False):
                    tool.header()
                else:
                    tool.update_header()
                return event, {'RUNNING_MODAL'}
        return GizmoEvent(event, bridge), None
    prefs = context.preferences.addons[__package__].preferences
    if (not visible(tool, prefs) or physical != 'LEFTMOUSE' or event.value != 'PRESS'
            or event.ctrl or event.alt or event.shift or event.oskey):
        return event, None
    group = layout(tool, context, tool.handles(context), scale)
    if group is None or group.state.name == 'BEVEL':
        return event, None
    action = pick(group, Vector((event.mouse_x-tool.region.x, event.mouse_y-tool.region.y)), scale,
                  prefs.bevel_gizmo_tip_scale/100, prefs.bevel_gizmo_width)
    if action is None:
        return event, None
    tool.end_gizmo_adjustment()
    key = 'RIGHTMOUSE' if action == 'segments' else tool.action_keys[action]
    tool.gizmo_mouse_action = key
    return GizmoEvent(event, key), None

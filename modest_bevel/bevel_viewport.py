# SPDX-License-Identifier: GPL-3.0-or-later
"""Viewport handles and distance conversion shared by all bevel operators."""
import bpy
import gpu
from mathutils import Vector
from bpy_extras.view3d_utils import location_3d_to_region_2d, region_2d_to_location_3d
from gpu_extras.batch import batch_for_shader
from . import bevel_readout, bevel_feedback
from . import bevel_gizmo_groups as groups
from .bevel_bindings import DEFAULTS
from .bevel_gestures import gizmo_scale, gizmo_hidden


def tip_polygons(name, direction, tip, scale):
    """The screen-space polygons used for both drawing and picking a handle tip."""
    if name == 'inset':
        x = Vector((4, -1.3)) * scale
        y = Vector((-2.5, -1.8)) * scale
        z = Vector((0, 4)) * scale
        corner = tip + x + y + z
        return (
            (corner, corner-2*x, corner-2*x-2*y, corner-2*y),
            (corner, corner-2*z, corner-2*z-2*x, corner-2*x),
            (corner, corner-2*y, corner-2*y-2*z, corner-2*z),
        )
    base = tip - direction * (15 * scale)
    side = Vector((-direction.y, direction.x)) * (6 * scale)
    return ((tip, base, base+side),)


def contains_point(polygon, point):
    crosses = [(b.x-a.x)*(point.y-a.y)-(b.y-a.y)*(point.x-a.x)
               for a,b in zip(polygon, (*polygon[1:], polygon[0]))]
    return all(value >= -1e-6 for value in crosses) or all(value <= 1e-6 for value in crosses)


def picked_handle(handles, mouse, scale, tip_scale=1, stem_width=1.4):
    # Prefer actual tip polygons over the generous stem hit areas. The last
    # drawn tip wins when tips overlap on screen.
    for name, (_,direction,tip) in reversed(tuple(handles.items())):
        if any(contains_point(polygon, mouse) for polygon in tip_polygons(name,direction,tip,scale*tip_scale)):
            return name,direction
    for name, (start,direction,tip) in handles.items():
        along = max(16*scale, min((mouse-start).dot(direction), (tip-start).length))
        tip_radius = 9*scale*tip_scale
        stem_radius = max(9, stem_width/2+3)*scale
        if (mouse-tip).length < tip_radius or (mouse-start-direction*along).length < stem_radius:
            return name,direction
    return None


class BevelViewport:
    """Use the operator's object, region, anchor axes and surface shader.

    Operators own their draw handler lifetime and expose readout_property().
    Polygon tools opt into projected freehand directions explicitly.
    """
    def initialize_gizmos(self):
        bevel_feedback.initialize(self)
        self.gizmo_mouse_action = None
        self.gizmo_ignored_releases = set()
        self.gizmo_line_shader = None
        self.gizmo_anchor = self.gizmo_anchor_group = None

    def clear_gizmo_input(self):
        self.gizmo_mouse_action = None
        getattr(self, 'gizmo_ignored_releases', set()).clear()
        self.gizmo_anchor = self.gizmo_anchor_group = None

    def update_gizmo_group(self):
        current = groups.state(self)
        if current is None or current.name == 'BEVEL':
            self.gizmo_anchor = self.gizmo_anchor_group = None
        elif current.name != self.gizmo_anchor_group:
            self.gizmo_anchor = self.handle_center.copy()
            self.gizmo_anchor_group = current.name

    def end_gizmo_adjustment(self):
        chain = getattr(self, 'chain_gesture', None)
        held = getattr(self, 'held_adjustment', None)
        drag = getattr(self, 'drag', None)
        adjustment = self.chain_adjustment if chain else self.adjustment
        key = (chain['key'] if chain else held[0] if held else
               drag['key'] if isinstance(drag, dict) else
               'RIGHTMOUSE' if getattr(self, 'segment_drag', None) is not None else None)
        if key and not adjustment.latched:
            action = next((name for name, binding in DEFAULTS.items() if binding == key), None)
            physical = self.physical_actions.get(action, key)
            if physical != 'LEFTMOUSE':
                self.gizmo_ignored_releases.add(physical)
        if chain:
            self.end_chain_gesture()
        self.checkpoint()
        self.adjustment.cancel()
        if hasattr(self, 'chain_adjustment'):
            self.chain_adjustment.cancel()
            self.chain_tap = None
        self.drag = None
        if hasattr(self, 'held_adjustment'):
            self.held_adjustment = self.segment_drag = self.handle_drag = None
            self.last_click = self.click_origin = None
            self.await_axis_press = True

    def gizmo_input(self, context, event):
        return groups.input_event(self, context, event, gizmo_scale(context))

    def handles(self, context):
        matrix = self.obj.matrix_world
        origin = matrix @ self.handle_center
        def project(point):
            return location_3d_to_region_2d(self.region, context.region_data, point)
        start = project(origin)
        if start is None:
            return {}
        result = {}
        scale = gizmo_scale(context)
        follow = (getattr(self,'supports_polygon_directions',False) and
                  context.preferences.addons[__package__].preferences.polygon_bevel_drag_direction=='GIZMO')
        degenerate = False
        for name, axis, fallback in [('shift', self.normal, (0,1)), ('inset', self.tangent, (1,0))]:
            end = project(origin + matrix.to_3x3() @ axis * .01)
            delta = end - start if end is not None else Vector((0,0))
            degenerate |= delta.length <= .001
            direction = delta.normalized() if delta.length > .001 else Vector(fallback)
            if name == 'inset' and not follow:
                blue = result['shift'][1]
                if direction.dot(blue) > .8:
                    direction = Vector((blue.y, -blue.x))
            result[name] = (start, direction, start + direction * context.preferences.addons[__package__].preferences.bevel_gizmo_length * scale)
        if follow:
            self.gizmo_direction_fallback = degenerate or abs(result['inset'][1].dot(result['shift'][1])) > .8
            if self.gizmo_direction_fallback:
                for name,direction in (('inset',Vector((-1,0))),('shift',Vector((0,1)))):
                    result[name] = (start,direction,start+direction*context.preferences.addons[__package__].preferences.bevel_gizmo_length*scale)
        return result

    def draw_handles(self):
        context = bpy.context
        if context.region != self.region:
            return
        prefs = context.preferences.addons[__package__].preferences
        current = groups.state(self)
        group = groups.layout(self, context, self.handles(context), gizmo_scale(context)) if current and groups.visible(self, prefs) else None
        if group and group.state.name != 'BEVEL':
            groups.draw(self, context, group, gizmo_scale(context))
            bevel_readout.draw(self, context)
            bevel_feedback.draw(self, context)
            return
        handles = self.handles(context) if group or not gizmo_hidden(self) else {}
        for name,(start,direction,tip) in handles.items():
            scale = gizmo_scale(context)
            side = Vector((-direction.y, direction.x)) * scale
            positions, colors = [], []

            def polygon(points, color):
                for i in range(1, len(points) - 1):
                    for p in (points[0], points[i], points[i+1]):
                        positions.append((p.x, p.y, 0))
                        colors.append(color)

            prefs = context.preferences.addons[__package__].preferences
            tip_scale = prefs.bevel_gizmo_tip_scale / 100
            red = (*prefs.bevel_gizmo_inset_color, prefs.bevel_gizmo_opacity)
            blue = (*prefs.bevel_gizmo_shift_color, prefs.bevel_gizmo_opacity)
            if group:
                active = 'shift' if group.state.active == 'support' else group.state.active
                red = tuple(c+(1-c)*.4 for c in red[:3]) + (red[3],) if active == 'inset' else red[:3]+(red[3]*.65,)
                blue = tuple(c+(1-c)*.4 for c in blue[:3]) + (blue[3],) if active == 'shift' else blue[:3]+(blue[3]*.65,)
            width = side * (prefs.bevel_gizmo_width / 2)
            polygon((start-width, tip-width, tip+width, start+width), red if name == 'inset' else blue)
            if name == 'inset':
                light = tuple(c+(1-c)*prefs.bevel_gizmo_cube_highlight for c in red[:3]) + (red[3],)
                dark = tuple(c*prefs.bevel_gizmo_cube_shadow for c in red[:3]) + (red[3],)
                for points,color in zip(tip_polygons(name,direction,tip,scale*tip_scale), (light,red,dark)):
                    polygon(points,color)
            else:
                polygon(tip_polygons(name,direction,tip,scale*tip_scale)[0],blue)
            blend = gpu.state.blend_get()
            try:
                gpu.state.blend_set('ALPHA')
                self.surface_shader.bind()
                batch_for_shader(self.surface_shader, 'TRIS', {'pos': positions, 'color': colors}).draw(self.surface_shader)
            finally:
                gpu.state.blend_set(blend)
        if group:
            groups.draw(self, context, group, gizmo_scale(context))
        bevel_readout.draw(self, context)
        bevel_feedback.draw(self, context)

    def picked_handle(self, context, mouse):
        prefs = context.preferences.addons[__package__].preferences
        if not prefs.bevel_show_gizmo:
            return None
        return picked_handle(self.handles(context), mouse, gizmo_scale(context),
                             prefs.bevel_gizmo_tip_scale/100, prefs.bevel_gizmo_width)

    def local_units_per_pixel(self, context):
        world = self.obj.matrix_world @ self.center
        rv3d = context.region_data
        xy = location_3d_to_region_2d(self.region, rv3d, world)
        if xy is not None:
            offset = region_2d_to_location_3d(self.region, rv3d, (xy.x + 1, xy.y), world)
            return ((self.obj.matrix_world.inverted_safe().to_3x3() @ (offset-world)).length
                    * context.preferences.addons[__package__].preferences.bevel_sensitivity/100)
        return 0


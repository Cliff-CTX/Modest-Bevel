# SPDX-License-Identifier: GPL-3.0-or-later
"""Signed polygon inset with a shaded viewport preview."""
from .bevel_gestures import route_shortcut, read_shortcuts, snap_state, stroke_axis, segment_steps, snapped, launch_pressed, bound_command, feature_enabled, property_enabled
from .bevel_bend import frames as bend_frames, bend as bend_rings, activation_segments
from .bevel_options import StageOptions, Option
from .bevel_adjustment import AdjustmentGesture
from .bevel_stage_selection import StageSelection
from .bevel_replay import ReplayPrefix
from .bevel_stack_history import PolygonStackHistory, shelf
from .bevel_lines import bind_lines, line_depth, edit_wire_color
from .bevel_surface import SurfaceLighting, make_preview_shader, face_material, DEPTH_OFFSET_GLSL
from .bevel_subdivision import SubdivisionPreview, ModifierEditVisibility, mesh_batches, ROLE_LAYER, CAP, SPAN, ACTIVE, HIDDEN
from .bevel_gestures import OperationSections, operation_section
from .bevel_bindings import undo_requested
from . import bevel_feedback, bevel_status, bevel_session
from . import bevel_numbers
import bmesh
import bpy
import gpu
from math import degrees, radians
from time import monotonic
from mathutils import Quaternion, Vector
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from .bevel_viewport import BevelViewport
from gpu_extras.batch import batch_for_shader
from bpy.app.handlers import persistent


_sessions = {}
PREVIEW_ORDER_LAYER = '.modestbevel_preview_order'
CAGE_ACTIONS = {'profile':'cage_smooth','segment_bias':'cage_spacing',
                'mirrored_bias':'cage_center','profile_bias':'cage_bias','twist':'cage_twist'}
# Stable history tokens also read by older versions of Polygon Bevel.
RESET_TOKENS = {'profile': 'S', 'twist': 'T', 'profile_bias': 'F', 'segment_bias': 'L', 'mirrored_bias': 'C'}
SPAN_PROPERTIES = {'profile':'span_profile', 'twist':'span_twist',
                   'profile_bias':'span_profile_bias', 'segment_bias':'span_segment_bias', 'mirrored_bias':'span_bias'}


@persistent
def stop_previews(_=None):
    for session in list(_sessions.values()):
        session.cleanup()


@persistent
def before_save(_):
    for session in _sessions.values():
        session.subdivision.clear()
        session.suspend_fallback()
        session.unmask_source()


@persistent
def after_save(_):
    for session in _sessions.values():
        if getattr(session, 'interface_paused', False):
            # Keep the existing cached display/mesh guard, without evaluating
            # changed modifiers or recreating scratch IDs over another editor.
            if not session.fallback_suspended and (session.surface or session.previous_stages):
                session.mask_source()
            continue
        if session.subdiv_surface is not None or session.fallback_preview:
            session.refresh_shape()
        elif session.surface or session.previous_stages:
            session.mask_source()


def on_preference_changed(self, context):
    if not self.polygon_bevel:
        stop_previews()


def preferences(context):
    addon = context.preferences.addons.get(__package__)
    return addon.preferences if addon else None


def selected(bm):
    return [face for face in bm.faces if face.select and not face.hide]


MAX_SEGMENTS = 64


def surface_triangles(bm, faces):
    """Use Blender's tessellator on a small patch when the preview is sparse."""
    if len(bm.faces) <= max(512, 32 * len(faces)):
        for triangle in bm.calc_loop_triangles():
            if triangle[0].face in faces:
                yield triangle
        return

    # The tessellator only needs each polygon's ordered coordinates and normal.
    # Keep original loops for shading and leave the preview mesh untouched.
    patch = bmesh.new()
    original_loops = {}
    try:
        for face in faces:
            if len(face.verts) == 3:
                yield tuple(face.loops)
                continue
            vertices = []
            for loop in face.loops:
                vertex = patch.verts.new(loop.vert.co)
                original_loops[vertex] = loop
                vertices.append(vertex)
            patch_face = patch.faces.new(vertices)
            patch_face.normal = face.normal
        for triangle in patch.calc_loop_triangles():
            yield tuple(original_loops[loop.vert] for loop in triangle)
    finally:
        patch.free()


def direction_handle(handles, dx, dy, threshold):
    motion = Vector((dx,dy))
    if motion.length < max(3,threshold) or len(handles) != 2:
        return None
    ranked = sorted(((abs(motion.dot(direction)), name, direction)
                     for name,(_,direction,_) in handles.items()), key=lambda item:item[0], reverse=True)
    if ranked[0][0]-ranked[1][0] < motion.length*.15:
        return None
    _,name,direction = ranked[0]
    return name,direction


class StageCheckpoint(tuple):
    """Share the earlier stage histories until an All Stages gesture changes them."""
    def __new__(cls, state, prefix):
        value = super().__new__(cls, state)
        value.prefix = prefix
        return value


def draw_preview_surfaces(shader, batches, clean_overlap, strength=1., style=(1.,1.,1.,0.)):
    """Keep real depth for edges; clean only the color of near-coincident faces."""
    # The tiny fractional part of style.a offsets color only; lighting uses a UBOption.
    shader.uniform_float('surfaceStyle', style)
    gpu.state.depth_test_set('LESS_EQUAL')
    gpu.state.depth_mask_set(True)
    for batch in batches:
        batch.draw(shader)
    if clean_overlap:
        gpu.state.depth_mask_set(False)
        shader.uniform_float('surfaceStyle', (*style[:3],style[3]+8e-6*strength))
        try:
            for batch in batches:
                batch.draw(shader)
        finally:
            shader.uniform_float('surfaceStyle', style)


def make_selection_shader():
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('MAT4', 'projectionView')
    info.push_constant('VEC4', 'color')
    info.push_constant('FLOAT', 'depthBias')
    info.push_constant('VEC4', 'depthParameters')
    info.vertex_in(0, 'VEC3', 'pos')
    info.fragment_out(0, 'VEC4', 'outColor')
    info.vertex_source(DEPTH_OFFSET_GLSL + '''
        void main() {
            gl_Position = projectionView * vec4(pos, 1.0);
            gl_Position.z -= preview_depth_offset(gl_Position,depthBias,depthParameters);
        }
    ''')
    info.fragment_source('void main() { outColor = color; }')
    return gpu.shader.create_from_info(info)


class InsetOptions:
    use_even_offset: BoolProperty(name='Offset Even', default=True, description='Keep border width even around corners')
    use_relative_offset: BoolProperty(name='Offset Relative', description='Scale the inset by local edge lengths')
    use_boundary: BoolProperty(name='Inset Open Edges', default=True, description='Create border faces along exposed mesh edges')
    use_edge_rail: BoolProperty(name='Edge Rail', description='Slide border vertices along internal edges')
    use_interpolate: BoolProperty(name='Interpolate Face Data', default=True, description='Interpolate UVs and other face-corner data')
    wall_material: IntProperty(name='Wall Material Slot', default=-1, min=-1,
        description='Assign an existing material slot to new walls (first slot is 0). -1 inherits the source material')
    profile: FloatProperty(name='Profile Amount', subtype='DISTANCE', unit='LENGTH',
        description='Bow the wall outward or inward. Uses the rings between the base and cap')
    twist: FloatProperty(name='Total Twist', subtype='ANGLE',
        description='Rotate each cap around its local region axis, progressively through the wall')
    profile_bias: FloatProperty(name='Profile Bias', min=-1, max=1,
        description='Move the profile peak toward the base (negative) or cap (positive)')
    segment_bias: FloatProperty(name='Segment Spacing', min=-2, max=2,
        description='Gather intermediate wall loops toward the base (negative) or cap (positive)')
    join_bands: StringProperty(options={'HIDDEN'}, default='')
    span_bias: FloatProperty(name='Center Bias', min=-2, max=2,
        description='Move each selected stage’s interior rings toward its own middle (positive) or ends (negative)')
    span_profile: FloatProperty(name='Selected Stage Profile', subtype='DISTANCE', unit='LENGTH',
        description='Bow the interior rings independently in each included stage')
    span_profile_bias: FloatProperty(name='Span Profile Bias', min=-1, max=1)
    span_twist: FloatProperty(name='Span Twist', subtype='ANGLE')
    stage_resets: StringProperty(options={'HIDDEN'}, default='')
    slice_counts: StringProperty(options={'HIDDEN'}, default='')
    mirrored_bias: FloatProperty(name='Center Bias', min=-2, max=2,
        description='Gather rings toward the middle (positive) or both ends (negative)')
    span_segment_bias: FloatProperty(name='Segment Spacing', min=-2, max=2)
    profile_mode: EnumProperty(name='Archived Profile Mode', items=[('STAGE','Per Stage','')], default='STAGE', options={'HIDDEN'})
    cage_smooth: FloatProperty(name='Cage Smoothing', min=0, max=1, default=1, options={'HIDDEN'})
    cage_spacing: FloatProperty(name='Segment Spacing', min=-2, max=2, options={'HIDDEN'})
    cage_center: FloatProperty(name='Center Bias', min=-2, max=2, options={'HIDDEN'})
    cage_bias: FloatProperty(name='Smoothing Bias', min=-1, max=1, options={'HIDDEN'})
    cage_segments: IntProperty(name='Segments per Stage', min=1, max=MAX_SEGMENTS, default=1, options={'HIDDEN'})
    cage_twist: FloatProperty(name='Span Twist', subtype='ANGLE', description='Total rotation from the span base to its cap', options={'HIDDEN'})
    bend_angle: FloatProperty(name='Bend Angle', subtype='ANGLE', default=0,
        description='Total turn along the extrusion path; keeps the path length')
    bend_direction: FloatProperty(name='Bend Direction', subtype='ANGLE', default=0,
        description='Direction around the starting cap normal, independent of the view')

    def inset_options(self):
        return StageOptions(*(getattr(self, name) for name in StageOptions._fields))

    def has_shape(self):
        return bool(self.inset or self.shift or self.twist or (self.segments > 1 and self.profile))

    def set_options(self, values):
        for name, value in zip(StageOptions._fields, StageOptions.read(values)):
            setattr(self, name, value)

    def in_cage(self):
        return False


# RNA fields and tuple storage must use the same schema.
assert tuple(InsetOptions.__annotations__) == StageOptions._fields


def shape_rings(caps, rail_edges, segments, profile, twist, profile_bias=0, segment_bias=0, uv_layers=(), mirrored_bias=0):
    peak = .5 + .45 * profile_bias
    spacing = 4 ** (-segment_bias)
    center_spacing = 4 ** mirrored_bias
    uv_updates = []
    remaining = set(caps)
    while remaining:
        group = [remaining.pop()]
        for face in group:
            for edge in face.edges:
                for other in edge.link_faces:
                    if other in remaining:
                        remaining.remove(other)
                        group.append(other)
        vertices = {v for face in group for v in face.verts}
        group_set = set(group)
        center = sum((v.co for v in vertices), Vector()) / len(vertices)
        axis = sum((f.normal * f.calc_area() for f in group), Vector()).normalized()
        outward = {}
        for face in group:
            for loop in face.loops:
                if sum(f in group_set for f in loop.edge.link_faces) != 1:
                    continue
                a, b = loop.vert, loop.link_loop_next.vert
                direction = (b.co-a.co).cross(face.normal).normalized()
                for v in (a, b):
                    outward.setdefault(v, Vector())
                    outward[v] += direction
        for top, direction in outward.items():
            # Follow only the subdivided rail, never the transverse ring edges.
            prev, current = None, top
            direction.normalize()
            for index in range(segments-1, 0, -1):
                nxt = next((e.other_vert(current) for e in current.link_edges
                            if e in rail_edges and e.other_vert(current) != prev), None)
                if nxt is None:
                    break
                t = index / segments
                if segment_bias or mirrored_bias:
                    if index == segments-1:
                        rail_vector = (top.co - nxt.co) * segments
                    height = t / (t + (1-t)*spacing)
                    if mirrored_bias:
                        x = 2*height-1
                        radius = abs(x)/(abs(x)+(1-abs(x))*center_spacing)
                        height = .5*(1+(radius if x>=0 else -radius))
                    nxt.co += rail_vector * (height-t)
                    # Each band has its own loop UVs; never interpolate across a seam.
                    for loop in nxt.link_loops if uv_layers else ():
                        for adjacent, edge in ((loop.link_loop_next, loop.edge),
                                               (loop.link_loop_prev, loop.link_loop_prev.edge)):
                            if adjacent.vert == current:
                                factor = (height-t)*segments
                            elif edge in rail_edges:
                                factor = (t-height)*segments
                            else:
                                continue
                            for layer in uv_layers:
                                uv = loop[layer].uv
                                uv_updates.append((loop, layer, uv + (adjacent[layer].uv-uv)*factor))
                            break
                    t = height
                distance = (t-peak) / (peak if t < peak else 1-peak)
                nxt.co += direction * ((1-distance*distance)*profile)
                if twist and axis.length_squared:
                    nxt.co = center + Quaternion(axis, t*twist) @ (nxt.co-center)
                prev, current = current, nxt
        if twist and axis.length_squared:
            rotation = Quaternion(axis, twist)
            for v in vertices:
                v.co = center + rotation @ (v.co-center)
    for loop, layer, uv in uv_updates:
        loop[layer].uv = uv


def bevel(bm, caps, inset, shift, individual, segments=1, options=(True, False, True, False, True, -1, 0, 0), cage_status=None):
    options = StageOptions.read(options)
    bend_angle, bend_direction = options.bend_angle, options.bend_direction
    bend_groups = bend_frames(caps, individual) if bend_angle else ()
    even, relative, boundary, rail, interpolate, material, profile, twist = options[:8]
    if not (inset or shift or twist or (segments > 1 and profile)):
        return []
    profile_bias, segment_bias = options.profile_bias, options.segment_bias
    mirrored_bias = options.mirrored_bias
    rail_edges = set()
    args = dict(faces=caps, thickness=inset, depth=shift, use_even_offset=even,
                use_relative_offset=relative, use_interpolate=interpolate)
    if individual:
        walls = bmesh.ops.inset_individual(bm, **args)['faces']
    else:
        walls = bmesh.ops.inset_region(bm, use_boundary=boundary, use_edge_rail=rail, **args)['faces']
    if segments > 1 and walls:
        cap_verts = {v for f in caps if f.is_valid for v in f.verts}
        rails = {e for f in walls for e in f.edges
                 if (e.verts[0] in cap_verts) != (e.verts[1] in cap_verts)}
        cuts = bmesh.ops.subdivide_edges(bm, edges=list(rails), cuts=segments-1, use_grid_fill=True)
        if profile or twist or segment_bias or mirrored_bias:
            rail_edges = {e for e in cuts['geom_split'] if isinstance(e, bmesh.types.BMEdge)}
        walls = {f for f in walls if f.is_valid}
        # Every band touches an inserted rail vertex. The subdivision result
        # lists these vertices but doesn't enumerate all the adjacent faces.
        for vert in cuts['geom_split']:
            if isinstance(vert, bmesh.types.BMVert):
                walls.update(vert.link_faces)
        walls.difference_update(caps)
        walls = list(walls)
    if walls and (twist or ((profile or segment_bias or mirrored_bias) and segments > 1)):
        bm.normal_update()
        uv_layers = list(bm.loops.layers.uv.values()) if (segment_bias or mirrored_bias) and interpolate else ()
        shape_rings(caps, rail_edges, segments, profile, twist, profile_bias, segment_bias, uv_layers, mirrored_bias)
        bm.normal_update()
    if material >= 0:
        for face in walls:
            face.material_index = material
    if bend_angle:
        if not bend_rings(bend_groups, walls, segments, shift, bend_angle, bend_direction):
            if cage_status is not None:
                cage_status.append('Bend needs extrusion and continuous wall rings')
        bm.normal_update()
    return walls


def preview_bevel(bm, caps, *args, **kwargs):
    """Track stage birth on disposable preview meshes, never on the edit mesh."""
    layer = bm.faces.layers.int[PREVIEW_ORDER_LAYER]
    rank = max((face[layer] for face in caps), default=0)+1
    walls = bevel(bm, caps, *args, **kwargs)
    for face in [*caps, *walls]:
        if face.is_valid:
            face[layer] = rank
    return walls


def resolved_stages(states):
    """Resolve selected-stage edits; frozen cage fields stay as inert history slots."""
    fields = {'S':Option.PROFILE, 'T':Option.TWIST, 'F':Option.PROFILE_BIAS, 'G':Option.SEGMENT_BIAS, 'L':Option.SEGMENT_BIAS, 'C':Option.MIRRORED_BIAS}
    options = [list(StageOptions.read(s[4])) for s in states]
    counts = [s[2] for s in states]
    for i, opt in enumerate(options):
        if opt[Option.PROFILE_MODE] == 'CAGE':
            opt[Option.JOIN_BANDS] = ''
        opt[Option.PROFILE_MODE] = 'STAGE'
        for depth, count in enumerate(opt[Option.SLICE_COUNTS].split(), 1):
            if depth <= i:
                counts[i-depth] = int(count)
    for i, opt in enumerate(options):
        if opt[Option.JOIN_BANDS]:
            depth = len(opt[Option.JOIN_BANDS].split(','))
            opt[Option.JOIN_BANDS] = ','.join(str(n) for n in reversed(counts[max(0,i-depth):i]))
        for entry in opt[Option.STAGE_RESETS].split():
            key, depth = entry.split(':')
            for previous in options[max(0,i-int(depth)):i]:
                previous[fields[key]] = 0
                if key == 'G':
                    previous[Option.MIRRORED_BIAS] = 0
        if opt[Option.JOIN_BANDS]:
            start = max(0,i-opt[Option.JOIN_BANDS].count(',')-1)
            total = sum(counts[start:i+1])
            for j in range(start,i+1):
                options[j][Option.PROFILE] += opt[Option.SPAN_PROFILE]
                options[j][Option.PROFILE_BIAS] = max(-1,min(1,options[j][Option.PROFILE_BIAS]+opt[Option.SPAN_PROFILE_BIAS]))
                options[j][Option.MIRRORED_BIAS] = max(-2,min(2,options[j][Option.MIRRORED_BIAS]+opt[Option.SPAN_BIAS]))
                options[j][Option.SEGMENT_BIAS] = max(-2,min(2,options[j][Option.SEGMENT_BIAS]+opt[Option.SPAN_SEGMENT_BIAS]))
                options[j][Option.TWIST] += opt[Option.SPAN_TWIST]*counts[j]/total
    return [(s[0],s[1],n,s[3],tuple(opt),s[-1]) for s,opt,n in zip(states,options,counts)]


def apply_stage(context, inset, shift, individual, segments, options):
    mesh = context.edit_object.data
    bm = bmesh.from_edit_mesh(mesh)
    caps = selected(bm)
    active = bm.faces.active
    walls = bevel(bm, caps, inset, shift, individual, segments, options)
    for f in walls:
        f.select_set(False)
    for f in caps:
        if f.is_valid:
            f.select_set(True)
    bm.select_flush_mode()
    if active and active.is_valid and active in caps:
        bm.faces.active = active
    bmesh.update_edit_mesh(mesh, loop_triangles=True, destructive=True)


class MODESTBEVEL_OT_polygon_bevel(PolygonStackHistory, BevelViewport, InsetOptions, bpy.types.Operator):
    stack_option_names = StageOptions._fields
    stack_resolve = staticmethod(resolved_stages)
    stack_checkpoint = staticmethod(StageCheckpoint)
    bl_idname = 'mesh.modestbevel_polygon_bevel'
    bl_label = 'Modo Polygon Bevel'
    bl_description = 'Adjust signed inset and extrusion on selected faces'
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}
    supports_polygon_directions = True

    inset: FloatProperty(name='Inset', subtype='DISTANCE', unit='LENGTH')
    shift: FloatProperty(name='Extrusion', subtype='DISTANCE', unit='LENGTH')
    individual: BoolProperty(name='Individual Faces')
    segments: IntProperty(name='Segments', default=1, min=1, max=MAX_SEGMENTS)

    @classmethod
    def poll(cls, context):
        prefs = preferences(context)
        mode = context.tool_settings.mesh_select_mode
        enabled = prefs and mode[2] and prefs.polygon_bevel
        return bool(enabled and context.area and
            context.area.type == 'VIEW_3D' and context.mode == 'EDIT_MESH' and
            len(context.objects_in_mode_unique_data) == 1)

    def execute(self, context):
        if not self.has_shape():
            return {'CANCELLED'}
        if not selected(bmesh.from_edit_mesh(context.edit_object.data)):
            return {'CANCELLED'}
        if self.wall_material >= len(context.edit_object.material_slots):
            self.report({'WARNING'}, 'Choose an existing wall material slot')
            return {'CANCELLED'}
        apply_stage(context, self.inset, self.shift, self.individual, self.segments, self.inset_options())
        return {'FINISHED'}

    def invoke(self, context, event):
        if context.region.type != 'WINDOW':
            return {'CANCELLED'}
        bm = bmesh.from_edit_mesh(context.edit_object.data)
        caps = selected(bm)
        if not caps:
            self.report({'INFO'}, 'Select one or more visible faces')
            return {'CANCELLED'}
        self.window = context.window
        self.area = context.area
        self.region = context.region
        bevel_numbers.initialize(self)
        self.obj = context.edit_object
        bevel_numbers.sample_unit(self, context)
        self.mesh = self.obj.data
        self.preview_matrix = self.obj.matrix_world.copy()
        self.mesh_key = self.mesh.as_pointer()
        if self.mesh_key in _sessions:
            self.report({'INFO'}, 'A Polygon Bevel is already active on this mesh')
            return {'CANCELLED'}
        self.subdivision = SubdivisionPreview(self.obj,context.scene)
        self.modifier_mask = ModifierEditVisibility(self.obj)
        self.fallback_preview = self.fallback_suspended = False
        self.subdiv_surface = self.source_cage = None
        self.subdiv_hint = ''
        self.drag = None
        self.drag_handles = {}
        self.adjustment = AdjustmentGesture()
        self.initialize_gizmos()
        self.chain_adjustment = AdjustmentGesture()
        self.stage_selection = StageSelection()
        self.walk_cage = False
        self.active_stage_outline = None
        self.span_surface = self.active_stage_surface = None
        self.popup_open = False
        self.action_hint = ''
        self.click_origin = None
        self.batch = None
        self.cap_outline = None
        self.span_outline = None
        self.surface = None
        self.expanded_walls = None
        self.masked = []
        self.handler = None
        self.handle_handler = None
        self.handle_drag = None
        self.segment_drag = None
        self.held_adjustment = None
        self.segments = 1
        self.profile = self.twist = 0
        self.bend_angle = self.bend_direction = self.bend_activation_angle = 0
        self.profile_bias = self.segment_bias = self.mirrored_bias = 0
        self.join_bands = ''
        self.profile_mode = 'STAGE'
        self.cage_segments = 1
        self.cage_smooth = 1
        self.cage_twist = self.cage_bias = self.cage_spacing = self.cage_center = 0
        self.span_segment_bias = self.span_bias = self.span_profile = self.span_profile_bias = self.span_twist = 0
        self.stage_resets = ''
        self.slice_counts = ''
        self.apply_timer = None
        self.has_value = False
        self.inset = self.shift = 0
        self.individual = False
        self.history = [self.settings()]
        self.history_pos = 0
        self.previous_stages = []
        self.chain_started = None
        self.chain_gesture = None
        self.chain_tap = None
        self.last_mouse_axis = None
        self.next_stages = []
        self.initialize_stack_history()
        self.stage_batches = []
        self.replay_prefix = ReplayPrefix()
        self.set_anchor(bm, caps)
        read_shortcuts(self, preferences(context))
        self.axis = ('Auto' if preferences(context).polygon_bevel_direction_lock
                     and preferences(context).polygon_bevel_drag_direction=='MODO' else None)
        if self.axis:
            self.begin_drag(context, event)
        self.base = bm.copy()
        order_layer = (self.base.faces.layers.int.get(PREVIEW_ORDER_LAYER)
                       or self.base.faces.layers.int.new(PREVIEW_ORDER_LAYER))
        if self.base.faces.layers.int.get(ROLE_LAYER) is None:
            self.base.faces.layers.int.new(ROLE_LAYER)
        for face in self.base.faces:
            face[order_layer] = 0
        self.original = self.base.copy()
        self.shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        self.surface_shader = gpu.shader.from_builtin('FLAT_COLOR')
        self.selection_shader = make_selection_shader()
        self.preview_shader = make_preview_shader()
        self.surface_lighting = SurfaceLighting()
        self.surface_lights = {self.region.as_pointer():self.surface_lighting}
        self.handler = bpy.types.SpaceView3D.draw_handler_add(
            self.draw_wire, (), 'WINDOW', 'POST_VIEW')
        self.handle_handler = bpy.types.SpaceView3D.draw_handler_add(
            self.draw_handles, (), 'WINDOW', 'POST_PIXEL')
        _sessions[self.mesh_key] = self
        self.header()
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def header(self):
        bevel_status.update(self)

    def set_anchor(self, bm, caps):
        face = bm.faces.active if bm.faces.active in caps else caps[0]
        self.center = face.calc_center_median()
        self.normal = face.normal.copy()
        self.tangent = (face.verts[0].co - self.center).normalized()
        bm.faces.index_update()
        self.anchor_index = face.index
        self.handle_center = self.center.copy()

    def readout_property(self):
        activity=self.adjustment_activity()
        return activity.readout_property if activity else None

    single_preview = None

    def refresh_drag(self):
        if self.single_preview is None:
            self.single_preview = {'moved': True}
        self.refresh_shape(gesture=self.single_preview)

    def end_drag_preview(self):
        gesture = self.single_preview
        if gesture is None:
            return
        pending = self.cancel_stage_preview()
        self.single_preview = None
        if pending or gesture.get('light_preview'):
            self.refresh_surface()

    def refresh_shape(self, *, gesture=None):
        if self.bend_angle and not self.bend_activation_angle:
            minimum = preferences(bpy.context).polygon_bevel_bend_segments
            self.segments = activation_segments(self.segments, self.bend_angle, self.bend_activation_angle, minimum)
        self.bend_activation_angle = self.bend_angle
        if self.bend_angle and not self.shift:
            self.action_hint = 'Add extrusion to bend this stage'
        self.has_value = self.has_shape()
        self.adopt_stack_history(bpy.context)
        if gesture is not None and gesture is (self.chain_gesture or self.single_preview):
            # Keep the first response immediate. Subsequent samples update the
            # actual stages now, but build only the latest preview per event burst.
            if gesture.get('preview_started'):
                self.queue_stage_preview(gesture)
                return
            gesture['preview_started'] = True
        self.refresh_surface()

    def refresh_surface(self):
        if self.has_value or (self.all_stages_preview() and self.previous_stages):
            self.preview()
        else:
            self.batch = None
            self.handle_center = self.center.copy()
            self.idle_surface()
            self.header()

    def queue_stage_preview(self, gesture):
        if 'pending_preview' in gesture:
            return
        mesh_key = self.mesh_key

        def flush():
            gesture.pop('pending_preview', None)
            if _sessions.get(mesh_key) is not self or (self.chain_gesture or self.single_preview) is not gesture:
                return
            with bpy.context.temp_override(window=self.window, area=self.area, region=self.region):
                if bpy.context.edit_object == self.obj and self.obj.data == self.mesh:
                    self.refresh_surface()

        gesture['pending_preview'] = flush
        bpy.app.timers.register(flush)

    def cancel_stage_preview(self):
        gesture = self.chain_gesture or self.single_preview
        pending = gesture and gesture.pop('pending_preview', None)
        if pending and bpy.app.timers.is_registered(pending):
            bpy.app.timers.unregister(pending)
        return bool(pending)

    def all_stages_preview(self):
        return self.stage_selection.active or self.chain_started is not None or bool(self.numeric_entry and self.numeric_entry['chain'])

    def preview(self):
        self.adopt_stack_history(bpy.context)
        all_rings = self.stage_selection.active or (self.all_stages_preview() and not self.join_bands)
        replay = bool(self.join_bands or self.stage_resets or self.slice_counts or all_rings)
        walking = bool(self.walking_scope())
        if self.numeric_entry and self.numeric_entry['chain'] and not self.numeric_entry['snapshot'].get('selection'):
            walking = False
        scope = self.stage_selection.bounds(len(self.previous_stages)+1)
        current = self.settings()
        stages = resolved_stages([s[-1] for s in self.previous_stages]+[current]) if replay else []
        prefix_count = scope[0] if walking else 0
        if prefix_count:
            bm, caps, prior = self.replay_prefix.copy(self.original, stages[:prefix_count], selected, preview_bevel)
        else:
            bm = self.original.copy() if replay else self.base.copy()
            caps, prior = selected(bm), set()
        try:
            span_points = []
            active_points = []
            span_faces, active_faces = set(), set()
            active_anchor = None
            active_index = len(self.previous_stages)-self.stage_selection.cursor
            if replay:
                current = stages[-1]
                depth = len(self.previous_stages) if all_rings else len(self.join_bands.split(',')) if self.join_bands else 0
                for index, (inset,shift,segments,individual,options,_) in enumerate(stages[prefix_count:-1], prefix_count):
                    highlight = scope[0] <= index <= scope[1] if walking else index >= len(stages)-1-depth
                    if highlight:
                        span_points.extend(self.outline_points(caps, individual))
                    if walking and index == active_index:
                        active_points.extend(self.outline_points(caps, individual))
                    stage_walls = preview_bevel(bm,caps,inset,shift,individual,segments,options)
                    prior.update(stage_walls)
                    if walking and highlight:
                        span_faces.update(stage_walls)
                    if walking and index == active_index:
                        active_faces.update(stage_walls)
                    if walking and index == scope[1]:
                        span_points.extend(self.outline_points(caps, individual))
                    if walking and index == active_index:
                        active_points.extend(self.outline_points(caps, individual))
                        bm.normal_update()
                        self.set_anchor(bm, caps)
                        active_anchor = self.center.copy(), self.normal.copy(), self.tangent.copy()

                if depth and not walking:
                    span_points.extend(self.outline_points(caps, self.individual))
            bm.faces.ensure_lookup_table()
            if all_rings:
                self.set_anchor(bm, caps)
            anchor = (bm.faces.active if bm.faces.active in caps else caps[0]) if replay else bm.faces[self.anchor_index]
            cage_status = []
            if walking and active_index == len(self.previous_stages):
                active_points.extend(self.outline_points(caps, self.individual))
            walls = preview_bevel(bm, caps, self.inset, self.shift, self.individual, current[2], current[4], cage_status)
            if walking and scope[1] == len(self.previous_stages):
                span_faces.update(walls)
                span_faces.update(caps)
            if walking and active_index == len(self.previous_stages):
                active_faces.update(walls)
                active_faces.update(caps)
            if cage_status:
                self.action_hint = cage_status[0]
            if prior:
                walls = list(set(walls) | {f for f in prior if f.is_valid})
            bm.normal_update()
            if anchor.is_valid:
                self.handle_center = anchor.calc_center_median()
            edges = {edge for face in caps + walls if face.is_valid for edge in face.edges}
            matrix = self.obj.matrix_world
            points = [matrix @ v.co for edge in edges for v in edge.verts]
            self.batch = batch_for_shader(self.shader, 'LINES', {'pos': points}) if points else None
            if replay:
                self.surface = self.surface_batch(bm, caps, walls, caps)
            else:
                self.expanded_walls = None
                self.surface = self.surface_batch(bm, caps + walls, None, caps)
            self.cap_outline = self.outline_batch(caps)
            if walking and scope[1] == len(self.previous_stages):
                span_points.extend(self.outline_points(caps, self.individual))
            self.span_outline = batch_for_shader(self.shader, 'LINES', {'pos': span_points}) if span_points else None
            if walking and active_index == len(self.previous_stages):
                active_points.extend(self.outline_points(caps, self.individual))
            self.active_stage_outline = batch_for_shader(self.shader, 'LINES', {'pos': active_points}) if active_points else None
            self.span_surface = self.selection_face_batch(bm, span_faces - active_faces)
            self.active_stage_surface = self.selection_face_batch(bm, active_faces)
            self.update_subdivision(bm,caps,span_faces,active_faces)
            if active_anchor:
                self.center, self.normal, self.tangent = active_anchor
                self.handle_center = self.center.copy()
        finally:
            bm.free()
        self.mask_source()
        self.header()
        # Replacing GPU batches does not dirty Blender's mesh or depsgraph.
        # Every preview change must explicitly invalidate its viewport.
        self.region.tag_redraw()

    def outline_batch(self, caps):
        points = self.outline_points(caps)
        return batch_for_shader(self.shader, 'LINES', {'pos': points}) if points else None

    def selection_face_batch(self, bm, faces):
        faces = {f for f in faces if f.is_valid}
        if not faces:
            return None
        matrix = self.obj.matrix_world
        points = [matrix @ loop.vert.co for triangle in surface_triangles(bm, faces) for loop in triangle]
        return batch_for_shader(self.selection_shader, 'TRIS', {'pos': points}) if points else None

    def outline_points(self, caps, individual=False):
        cap_set = set(caps)
        edges = {edge for face in caps for edge in face.edges}
        matrix = self.obj.matrix_world
        return [matrix @ v.co for e in edges
                if individual or sum(f in cap_set for f in e.link_faces) == 1 for v in e.verts]

    def surface_batch(self, bm, faces, walls=None, cap_faces=()):
        # Keep replay walls drawable separately when the next stage starts.
        surface = {'pos': [], 'normal': [], 'baseColor': [], 'materialData': []}
        wall_surface = {'pos': [], 'normal': [], 'baseColor': [], 'materialData': []}
        targets = dict.fromkeys(faces, surface)
        if walls is not None:
            targets.update(dict.fromkeys(walls, wall_surface))
        matrix = self.obj.matrix_world
        normal_matrix = matrix.to_3x3().inverted_safe().transposed()
        stage_layer = bm.faces.layers.int.get(PREVIEW_ORDER_LAYER)
        bm.faces.index_update()
        cap_set = set(cap_faces)
        def priority(triangle):
            face = triangle[0].face
            return (face[stage_layer] if stage_layer is not None else 0,
                    face in cap_set, face.index)
        # Primitive order settles ties in the color-only pass. All triangles of
        # a polygon stay together; newer stages and the current cap draw last.
        materials = {}
        for triangle in sorted(surface_triangles(bm, targets), key=priority):
            face = triangle[0].face
            target = targets[face]
            if face.material_index not in materials:
                materials[face.material_index] = face_material(self.obj,face)
            color, material = materials[face.material_index]
            n = (normal_matrix @ face.normal).normalized()
            for loop in triangle:
                target['pos'].append(matrix @ loop.vert.co)
                target['baseColor'].append(color)
                target['materialData'].append(material)
                target['normal'].append((normal_matrix @ loop.vert.normal).normalized() if face.smooth else n)
        if walls is not None:
            self.expanded_walls = batch_for_shader(self.preview_shader, 'TRIS', wall_surface) if wall_surface['pos'] else None
        if surface['pos']:
            return batch_for_shader(self.preview_shader, 'TRIS', surface)

    def bind_surface(self, context):
        key = context.region.as_pointer()
        if key not in self.surface_lights:
            self.surface_lights[key] = SurfaceLighting()
        self.surface_lighting = self.surface_lights[key]
        return self.surface_lighting.bind(self.preview_shader,context,preferences(context),self.obj)

    def update_subdivision(self, bm, caps, span_faces=(), active_faces=()):
        if self.action_hint==self.subdiv_hint:
            self.action_hint = ''
        self.subdiv_hint = ''
        previous = self.subdiv_surface is not None
        self.subdiv_surface = self.source_cage = None
        prefs = preferences(bpy.context)
        modifiers = self.modifier_mask.visible_modifiers()
        settings = self.subdivision.settings(modifiers)
        if prefs.polygon_bevel_use_subdivision and settings is not None:
            self.modifier_mask.restore()
            layer = bm.faces.layers.int.get(ROLE_LAYER) or bm.faces.layers.int.new(ROLE_LAYER)
            caps,span_faces,active_faces = set(caps),set(span_faces),set(active_faces)
            for f in bm.faces:
                f[layer] = ((CAP if f in caps else 0)|(SPAN if f in span_faces else 0)|
                            (ACTIVE if f in active_faces else 0)|(HIDDEN if f.hide else 0))
            try:
                limit = prefs.polygon_bevel_subdivision_limit
                gesture = self.chain_gesture or self.single_preview
                if (gesture and gesture['moved'] and prefs.polygon_bevel_fast_stage_preview
                        and len(settings) == 1 and settings[0]['type'] == 'SUBSURF'
                        and min(limit, settings[0]['properties']['levels']) > 1):
                    # Latch until release so a fast reduced frame can't trigger oscillation.
                    if gesture.get('light_preview') or self.subdivision.last_seconds > 1/30:
                        gesture['light_preview'] = True
                        limit = 1
                with self.subdivision.evaluate(bm,limit) as mesh:
                    if mesh is not None:
                        self.subdiv_surface,self.span_surface,self.active_stage_surface = mesh_batches(self,mesh,PREVIEW_ORDER_LAYER)
                if self.subdiv_surface is not None:
                    rank = bm.faces.layers.int.get(PREVIEW_ORDER_LAYER)
                    matrix = self.obj.matrix_world
                    points = [matrix @ v.co for e in bm.edges if not e.hide
                              and not any(f[rank]>0 for f in e.link_faces) for v in e.verts]
                    self.source_cage = batch_for_shader(self.shader,'LINES',{'pos':points}) if points else None
                elif self.subdivision.reason:
                    self.subdiv_hint = self.action_hint = self.subdivision.reason
            except (RuntimeError,ValueError,TypeError) as exc:
                self.subdivision.clear()
                self.subdiv_surface = self.source_cage = None
                self.subdiv_hint = self.action_hint = 'Subdivision preview unavailable: '+str(exc)
        else:
            self.subdivision.clear()
            if self.subdivision.reason:
                self.subdiv_hint = self.action_hint = self.subdivision.reason
        self.fallback_preview = bool(modifiers and self.subdiv_surface is None)
        self.fallback_suspended = False
        if self.fallback_preview:
            self.modifier_mask.defer(modifiers)
            if not self.subdiv_hint.startswith('Base mesh preview'):
                detail = self.subdiv_hint or 'modifier preview is disabled'
                self.subdiv_hint = self.action_hint = 'Base mesh preview: '+detail
        else:
            self.modifier_mask.restore()
        if previous != (self.subdiv_surface is not None) and self.masked:
            self.unmask_source()

    def suspend_fallback(self):
        if self.fallback_preview:
            self.modifier_mask.restore()
            self.unmask_source()
            self.fallback_suspended = True
            self.region.tag_redraw()

    def resume_preview(self, context):
        transformed = self.obj.matrix_world != self.preview_matrix
        if transformed:
            # Cached cage/surface batches contain world positions, unlike the
            # reversible modeling meshes, which remain in object space.
            self.rebuild_chain_base()
        if (transformed or self.fallback_preview or self.subdiv_surface is not None or
                ((self.has_value or self.previous_stages)
                 and any(m.show_viewport and m.show_in_editmode for m in self.obj.modifiers))):
            self.refresh_shape()
        self.preview_matrix = self.obj.matrix_world.copy()

    def mask_source(self):
        if self.masked:
            return
        bm = bmesh.from_edit_mesh(self.mesh)
        # Adding custom-data layers can invalidate existing element wrappers.
        # Allocate all domains before collecting the elements to hide.
        for name in ('faces', 'edges', 'verts'):
            layer_name = f'.modestbevel_mask_{self.mesh_key}_{name}'
            getattr(bm, name).layers.int.new(layer_name)
            self.masked.append((name, layer_name))
        if self.subdiv_surface is not None:
            faces,edges,verts = set(bm.faces),set(bm.edges),set(bm.verts)
        else:
            faces = set(selected(bm))
            edges = {e for f in faces for e in f.edges if all(p in faces for p in e.link_faces)}
            verts = {v for f in faces for v in f.verts if all(e in edges for e in v.link_edges)}
        for name, elems in (('faces', faces), ('edges', edges), ('verts', verts)):
            collection = getattr(bm, name)
            layer_name = f'.modestbevel_mask_{self.mesh_key}_{name}'
            layer = collection.layers.int[layer_name]
            for elem in elems:
                if not elem.hide:
                    elem[layer] = 1 | (2 if elem.select else 0)
                    elem.hide = True
        bmesh.update_edit_mesh(self.mesh, loop_triangles=False, destructive=False)

    def unmask_source(self):
        if not self.masked:
            return
        try:
            if self.mesh.is_editmode:
                bm = bmesh.from_edit_mesh(self.mesh)
                for name, layer_name in self.masked:
                    collection = getattr(bm, name)
                    layer = collection.layers.int.get(layer_name)
                    if layer is not None:
                        for elem in collection:
                            flags = elem[layer]
                            if flags & 1:
                                elem.hide = False
                                elem.select = bool(flags & 2)
                        collection.layers.int.remove(layer)
                bmesh.update_edit_mesh(self.mesh, loop_triangles=False, destructive=False)
            else:
                collections = {'faces': self.mesh.polygons, 'edges': self.mesh.edges,
                               'verts': self.mesh.vertices}
                for name, layer_name in self.masked:
                    layer = self.mesh.attributes.get(layer_name)
                    if layer is not None:
                        for elem, value in zip(collections[name], layer.data):
                            if value.value & 1:
                                elem.hide = False
                                elem.select = bool(value.value & 2)
                        self.mesh.attributes.remove(layer)
                self.mesh.update()
        except (ReferenceError, RuntimeError):
            # The owning mesh may have been deleted by an outside operation.
            pass
        finally:
            self.masked.clear()

    def idle_surface(self):
        self.adopt_stack_history(bpy.context)
        self.span_surface = self.active_stage_surface = None
        self.active_stage_outline = None
        self.expanded_walls = None
        self.span_outline = None
        self.surface = None
        self.cap_outline = None
        if self.previous_stages:
            caps = selected(self.base)
            self.surface = self.surface_batch(self.base, caps, None, caps)
            self.cap_outline = self.outline_batch(caps)
            bm = self.base.copy()
            try:
                self.update_subdivision(bm,selected(bm))
            finally:
                bm.free()
            self.mask_source()
        else:
            self.subdivision.clear()
            self.modifier_mask.restore()
            self.fallback_preview = self.fallback_suspended = False
            if self.action_hint == self.subdiv_hint:
                self.action_hint = ''
            self.subdiv_hint = ''
            self.subdiv_surface = self.source_cage = None
            self.unmask_source()
        self.region.tag_redraw()

    def draw_wire(self):
        if self.fallback_suspended:
            return
        if bpy.context.region != self.region:
            # The full source cage is masked for a smooth preview. Keep solid
            # reference views useful too, with their own shading/camera state.
            context = bpy.context
            if (self.subdiv_surface is None or context.scene!=self.subdivision.source_scene
                    or context.space_data.type!='VIEW_3D' or context.space_data.shading.type!='SOLID'
                    or not self.obj.visible_get(view_layer=context.view_layer,viewport=context.space_data)):
                return
        depth = gpu.state.depth_test_get()
        mask = gpu.state.depth_mask_get()
        blend = gpu.state.blend_get()
        try:
            gpu.state.depth_test_set('LESS_EQUAL')
            gpu.state.depth_mask_set(True)
            style = self.bind_surface(bpy.context)
            prefs = preferences(bpy.context)
            full_preview = self.all_stages_preview() or (self.has_value and (
                self.join_bands or self.stage_resets or self.slice_counts))
            batches = [] if full_preview else self.visible_stages()
            surfaces = [surface for _, surface, _ in batches if surface]
            if full_preview and self.expanded_walls:
                surfaces.append(self.expanded_walls)
            if self.surface:
                surfaces.append(self.surface)
            if self.subdiv_surface is not None:
                surfaces = [self.subdiv_surface]
            draw_preview_surfaces(self.preview_shader, surfaces,
                                  prefs.polygon_bevel_clean_overlap,
                                  prefs.polygon_bevel_overlap_strength, style)
            gpu.state.depth_mask_set(False)
            prefs = preferences(bpy.context)
            if self.stage_selection.active:
                gpu.state.blend_set('ALPHA')
                self.selection_shader.bind()
                self.selection_shader.uniform_float('projectionView', bpy.context.region_data.perspective_matrix)
                self.selection_shader.uniform_float('depthBias',
                    8e-6*prefs.polygon_bevel_overlap_strength if prefs.polygon_bevel_clean_overlap else 0.)
                self.selection_shader.uniform_float('depthParameters',self.surface_lighting.depth_parameters)
                for test, opacity in (('LESS_EQUAL', prefs.polygon_bevel_stage_face_opacity),
                                      ('GREATER', prefs.polygon_bevel_stage_face_hidden_opacity)):
                    if not opacity:
                        continue
                    gpu.state.depth_test_set(test)
                    for surface, color, strength in (
                            (self.span_surface, prefs.polygon_bevel_span_color, prefs.polygon_bevel_span_opacity),
                            (self.active_stage_surface, prefs.polygon_bevel_active_stage_color, prefs.polygon_bevel_active_stage_opacity)):
                        if surface and strength:
                            self.selection_shader.uniform_float('color', (*color, opacity*strength))
                            surface.draw(self.selection_shader)
                gpu.state.depth_test_set('LESS_EQUAL')
            with line_depth(bpy.context.region_data):
                width = (bpy.context.preferences.system.ui_line_width if prefs.polygon_bevel_use_blender_width
                         else prefs.polygon_bevel_line_width)
                bind_lines(self.shader,gpu.state.viewport_get()[2:],width,
                           bpy.context.preferences.system.use_edit_mode_smooth_wire)
                gpu.state.blend_set('ALPHA')
                if self.source_cage:
                    self.shader.uniform_float('color',edit_wire_color(bpy.context))
                    self.source_cage.draw(self.shader)
                self.shader.uniform_float('color', (*prefs.polygon_bevel_wire_color, prefs.polygon_bevel_wire_opacity))
                for wire, _, full in batches:
                    if wire:
                        wire.draw(self.shader)
                if self.batch:
                    self.batch.draw(self.shader)
                cap_width = width + prefs.polygon_bevel_cap_width*bpy.context.preferences.system.ui_scale
                if self.cap_outline and prefs.polygon_bevel_cap_width:
                    self.shader.uniform_float('lineWidth', cap_width)
                    self.cap_outline.draw(self.shader)
                    self.shader.uniform_float('lineWidth', width)
                gpu.state.depth_test_set('GREATER')
                alpha = prefs.polygon_bevel_hidden_opacity / 100
                if alpha:
                    gpu.state.blend_set('ALPHA')
                    self.shader.uniform_float('color', (*prefs.polygon_bevel_hidden_color, alpha))
                    for wire, _, full in batches:
                        if wire:
                            wire.draw(self.shader)
                    if self.batch:
                        self.batch.draw(self.shader)
                if self.cap_outline:
                    self.shader.uniform_float('lineWidth', cap_width)
                    self.shader.uniform_float('color', (*prefs.polygon_bevel_cap_hidden_color, prefs.polygon_bevel_cap_hidden_opacity))
                    self.cap_outline.draw(self.shader)
                if (self.join_bands or self.all_stages_preview()) and self.span_outline:
                    # Keep the cap's orange centerline inside its wider span outline.
                    for test, opacity in (('GREATER', alpha), ('LESS_EQUAL', 1.0)):
                        if not opacity:
                            continue
                        gpu.state.depth_test_set(test)
                        self.shader.uniform_float('lineWidth', width + prefs.polygon_bevel_span_width * bpy.context.preferences.system.ui_scale)
                        self.shader.uniform_float('color', (*prefs.polygon_bevel_span_color, opacity*prefs.polygon_bevel_span_opacity))
                        self.span_outline.draw(self.shader)
                        if self.cap_outline:
                            self.cap_outline.draw(self.shader)
                            self.shader.uniform_float('lineWidth', width)
                            self.shader.uniform_float('color', (*prefs.polygon_bevel_wire_color, prefs.polygon_bevel_wire_opacity))
                            self.cap_outline.draw(self.shader)
                if self.stage_selection.active and self.active_stage_outline:
                    for test,opacity in (('GREATER', alpha), ('LESS_EQUAL', 1.0)):
                        if opacity:
                            gpu.state.depth_test_set(test)
                            self.shader.uniform_float('lineWidth', width + prefs.polygon_bevel_active_stage_width*bpy.context.preferences.system.ui_scale)
                            self.shader.uniform_float('color', (*prefs.polygon_bevel_active_stage_color, opacity*prefs.polygon_bevel_active_stage_opacity))
                            self.active_stage_outline.draw(self.shader)
        finally:
            gpu.state.blend_set(blend)
            gpu.state.depth_mask_set(mask)
            gpu.state.depth_test_set(depth)

    def cleanup(self):
        self.cancel_stage_preview()
        self.modifier_mask.restore()
        bevel_status.clear(self)
        bevel_feedback.cleanup(self)
        self.clear_gizmo_input()
        self.gizmo_line_shader = None
        self.clear_apply_timer()
        self.subdivision.clear()
        self.subdiv_surface = self.source_cage = None
        self.unmask_source()
        if _sessions.get(self.mesh_key) is self:
            del _sessions[self.mesh_key]
        if self.handler is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self.handler, 'WINDOW')
            self.handler = None
        if self.handle_handler is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self.handle_handler, 'WINDOW')
            self.handle_handler = None
        if self.base is not None:
            self.base.free()
            self.base = None
        if self.original is not None:
            self.original.free()
            self.original = None
        self.replay_prefix.clear()
        self.surface = None
        self.surface_lighting = None
        self.surface_lights.clear()
        self.readout_quad = self.readout_shader = None
        self.span_outline = None
        self.active_stage_outline = None
        self.span_surface = self.active_stage_surface = None
        self.cap_outline = None
        self.batch = None
        self.stage_batches.clear()
        self.expanded_walls = None
        try:
            self.area.tag_redraw()
        except ReferenceError:
            pass

    def cancel(self, context):
        self.cleanup()

    def owned_meshes(self):
        return (self.mesh,)

    def finish_external_edit(self):
        self.cleanup()
        self.report({'INFO'}, 'Mesh changed outside the bevel; preview closed and outside edits preserved')
        return {'CANCELLED'}

    def pause_interaction(self, context):
        self.end_drag_preview()
        bevel_feedback.pause(self, context)
        self.clear_gizmo_input()
        if self.numeric_entry:
            bevel_numbers.close(self, False)
        self.clear_apply_timer()
        self.end_chain_gesture()
        self.subdivision.clear()
        self.chain_adjustment.cancel()
        self.chain_tap = None
        if self.chain_started is not None:
            self.chain_started = None
            self.rebuild_chain_base()
        self.chain_initial_prefix = ()
        self.drag = self.segment_drag = self.handle_drag = self.held_adjustment = None
        self.adjustment.cancel()
        self.last_click = self.click_origin = None
        self.await_axis_press = True
        self.checkpoint()
        self.suspend_fallback()
        self.header()

    def session_alive(self):
        return self.base is not None

    def gizmo_input(self, context, event):
        # Flush before a release or command can be consumed by a gizmo,
        # promote the preview to a new stage, or switch adjustment scope.
        if (self.single_preview and event.value in {'PRESS', 'RELEASE', 'DOUBLE_CLICK'}
                and not event.is_repeat and not snap_state(self.snap_modifier, event)[0]):
            self.end_drag_preview()
        return BevelViewport.gizmo_input(self, context, event)

    def modal(self, context, event):
        return bevel_session.modal(self, context, event)

    def settings(self):
        return self.inset, self.shift, self.segments, self.individual, self.inset_options(), self.has_value

    def numeric_scope(self):
        return (len(self.previous_stages), self.join_bands, self.profile_mode,
                self.stage_selection.cursor, self.stage_selection.anchor, self.walk_cage)

    def numeric_target_for(self, prop):
        chain=self.chain_started is not None or self.stage_selection.active
        return bevel_numbers.NumericTarget(prop, self.numeric_scope(), chain)

    def numeric_begin(self, prop, chain):
        selection = self.walking_scope()
        self.clear_apply_timer()
        if self.chain_gesture or self.chain_started is not None:
            self.end_chain_gesture()
            self.chain_adjustment.cancel()
        if self.chain_started is not None:
            self.chain_started = None
            self.chain_initial_prefix = ()
            self.rebuild_chain_base()
        self.drag = self.segment_drag = self.handle_drag = self.held_adjustment = None
        self.await_axis_press = True
        self.adjustment.cancel()
        self.last_click = None
        self.checkpoint()
        prefix = tuple(self.previous_stages)
        self.history[self.history_pos] = StageCheckpoint(self.settings(), prefix)
        states = [h[-1] for h in prefix] + [self.settings()]
        return bevel_numbers.NumericEdit(dict(selection=selection, state=self.settings(), prefix=prefix, states=states,
                    effective=resolved_stages(states), counts=self.selected_counts(),
                    mouse_strokes=list(getattr(self,'mouse_strokes',[]))), absolute=bool(selection))

    def numeric_allowed(self, context, prop, chain):
        if chain and not self.walking_scope() and not feature_enabled(context,'all_stages',self):
            return False
        return property_enabled(context,prop,self)

    def numeric_apply(self, entry, value):
        prop = entry['prop']
        snapshot = entry['snapshot']
        if entry['chain']:
            if entry['text'].startswith('='):
                self.change_chain(snapshot, prop, value, absolute=True)
                return
            if snapshot.get('selection'):
                owner = snapshot['selection'][1] if prop.startswith('cage_') else len(snapshot['states'])-1-self.stage_selection.cursor
                state = snapshot['effective'][owner]
                first,last = snapshot['selection']
                if prop == 'bend_angle':
                    # Explicit numeric entry sets a total arc across the selection.
                    self.change_chain_bend(snapshot, prop, value, False, absolute=True)
                    return
                elif prop == 'bend_direction':
                    initial = snapshot['effective'][first][4][Option.BEND_DIRECTION]
                else:
                    initial = state[{'inset':0,'shift':1,'segments':2}[prop]] if prop in {'inset','shift','segments'} else state[4][tuple(InsetOptions.__annotations__).index(prop)]
                value -= initial
            self.change_chain(snapshot, prop, value)
        elif prop == 'segments' and self.join_bands:
            delta = value-snapshot['state'][2]
            self.change_slices([max(1,min(MAX_SEGMENTS,n+delta)) for n in snapshot['counts']])
            self.refresh_shape()
        else:
            setattr(self, prop, value)
            self.refresh_shape()

    def numeric_restore(self, entry):
        snapshot = entry['snapshot']
        self.previous_stages = list(snapshot['prefix'])
        self.restore_settings(snapshot['state'])
        if entry['chain']:
            self.rebuild_chain_base()
        self.mouse_strokes = list(snapshot['mouse_strokes'])
        self.refresh_shape()

    def numeric_end(self, entry, accept):
        if accept:
            self.checkpoint()
            if entry['chain']:
                self.rebuild_chain_base()
        self.refresh_shape()
        self.header()

    def restore_settings(self, state):
        self.mouse_strokes = []
        self.last_click = None
        self.inset, self.shift, self.segments, self.individual, options, self.has_value = state
        self.set_options(options)
        self.bend_activation_angle = self.bend_angle

    def checkpoint(self):
        self.adopt_stack_history(bpy.context)
        state = self.settings()
        before = self.history[self.history_pos]
        prefix = tuple(self.previous_stages)
        if (state != before or len(getattr(before,'prefix',prefix)) != len(prefix)
                or any(a is not b for a,b in zip(getattr(before,'prefix',prefix),prefix))):
            del self.history[self.history_pos + 1:]
            self.next_stages.clear()
            self.history.append(StageCheckpoint(state, prefix))
            self.history_pos += 1

    def visible_stages(self):
        for i in range(len(self.stage_batches)-1,-1,-1):
            if self.stage_batches[i][2]:
                return self.stage_batches[i:]
        return self.stage_batches

    def rebuild_chain_base(self):
        self.base.free()
        self.base = self.original.copy()
        caps = selected(self.base)
        walls = set()
        stages = resolved_stages([history[-1] for history in self.previous_stages])
        for inset, shift, segments, individual, options, _ in stages:
            walls.update(preview_bevel(self.base, caps, inset, shift, individual, segments, options))
        self.stage_batches = [(None, None, False)] * len(stages)
        if stages:
            walls = [f for f in walls if f.is_valid and f not in caps]
            for face in walls:
                face.select_set(False)
            for face in caps:
                face.select_set(True)
            self.base.select_flush_mode()
            self.base.normal_update()
            edges = {edge for face in walls for edge in face.edges}
            matrix = self.obj.matrix_world
            coords = [matrix @ v.co for edge in edges for v in edge.verts]
            wire = batch_for_shader(self.shader, 'LINES', {'pos': coords}) if coords else None
            self.stage_batches[-1] = (wire, self.surface_batch(self.base,walls), True)
        self.set_anchor(self.base, caps)

    def advance_base(self, *, cache_walls=False, options=None):
        segments = self.segments
        replay = bool(self.join_bands or self.stage_resets or self.slice_counts)
        if options is None and replay:
            stages = resolved_stages([stage[-1] for stage in self.previous_stages])
            self.base.free()
            self.base = self.original.copy()
            caps = selected(self.base)
            for inset,shift,segments,individual,opts,_ in stages[:-1]:
                preview_bevel(self.base,caps,inset,shift,individual,segments,opts)
            options = stages[-1][4]
            segments = stages[-1][2]
        else:
            caps = selected(self.base)
        walls = preview_bevel(self.base, caps, self.inset, self.shift, self.individual, segments, options or self.inset_options())
        for face in walls:
            face.select_set(False)
        for face in caps:
            face.select_set(True)
        self.base.select_flush_mode()
        self.base.normal_update()
        if cache_walls:
            surface = self.expanded_walls if replay else self.surface_batch(self.base, walls)
            self.stage_batches.append((self.batch, surface, replay))
        self.set_anchor(self.base, caps)

    def step_history(self, context, redo, *, whole_stage=False):
        if whole_stage and self.remove_adopted_stage(context):
            return
        self.checkpoint()
        if ((redo and self.history_pos == len(self.history)-1 and not self.next_stages) or
                (not redo and self.history_pos == 0 and not self.previous_stages)):
            self.action_hint = ('No bevel stage to remove' if whole_stage else
                                'No later bevel stroke to redo' if redo else 'No earlier bevel stroke to undo')
            self.header()
            return
        if redo and self.history_pos == len(self.history)-1 and self.next_stages:
            self.previous_stages.append(self.history)
            self.advance_base(cache_walls=True)
            self.history = self.next_stages.pop()
            self.history_pos = 0
        elif not redo and (whole_stage or self.history_pos == 0) and self.previous_stages:
            # A fresh, empty stage has no geometry. Delete the preceding bevel in that case.
            count = 2 if whole_stage and not self.has_value else 1
            while count and self.previous_stages:
                self.next_stages.append(self.history)
                self.history = self.previous_stages.pop()
                self.stage_batches.pop()
                count -= 1
            self.history_pos = 0 if count else len(self.history)-1
            self.rebuild_chain_base()
        elif whole_stage:
            self.history_pos = 0
        else:
            self.history_pos = max(0, min(len(self.history)-1, self.history_pos + (1 if redo else -1)))
        self.stage_selection.clamp(len(self.previous_stages)+1)
        state = self.history[self.history_pos]
        prefix = getattr(state, 'prefix', None)
        if prefix is not None and (len(prefix) != len(self.previous_stages)
                                   or any(a is not b for a,b in zip(prefix,self.previous_stages))):
            self.previous_stages = list(prefix)
            self.rebuild_chain_base()
        self.restore_settings(state)
        if hasattr(state,'stack_selection'):
            self.stage_selection.cursor, self.stage_selection.anchor = state.stack_selection
        self.stage_selection.clamp(len(self.previous_stages)+1)
        self.sync_walk_mode()
        self.drag = self.handle_drag = self.segment_drag = None
        # A selected earlier stage still needs a complete replay when the
        # newest stage is empty. Use the same rule as an ordinary adjustment.
        self.refresh_shape()

    def finish(self, context, accept):
        self.modifier_mask.restore()
        if accept:
            self.adopt_stack_history(context, force=True)
        recipe = self.stack_recipe(context) if accept and feature_enabled(context,'stack_history',self) else None
        self.unmask_source()
        self.subdivision.clear()
        # Materialize the accepted prefix, giving Blender one undo step per stage.
        states = [s[-1] for s in self.previous_stages]
        final = accept and self.has_value
        stages = resolved_stages(states + ([self.settings()] if final else []))
        for inset, shift, segments, individual, options, _ in (stages[:-1] if final else stages):
            apply_stage(context, inset, shift, individual, segments, options)
            bpy.ops.ed.undo_push(message='Polygon Bevel Stage')
        self.cleanup()
        if final:
            self.segments = stages[-1][2]
            self.set_options(stages[-1][4])
            result = self.execute(context)
            if recipe and 'FINISHED' in result:
                shelf.remember(recipe)
            return result
        if recipe:
            shelf.remember(recipe)
        return {'CANCELLED'}

    def walking_scope(self):
        if self.stage_selection.active and self.chain_started is None:
            return self.stage_selection.bounds(len(self.previous_stages)+1)

    def selection_snapshot(self):
        prefix = tuple(self.previous_stages)
        states = [history[-1] for history in prefix] + [self.settings()]
        return dict(prefix=prefix, states=states, effective=resolved_stages(states),
                    selection=self.walking_scope())

    def walk_stages(self, event):
        self.end_chain_gesture()
        self.chain_started = None
        self.chain_adjustment.cancel()
        self.adjustment.cancel()
        self.held_adjustment = self.drag = self.handle_drag = self.segment_drag = None
        self.clear_apply_timer()
        self.checkpoint()
        self.stage_selection.clamp(len(self.previous_stages)+1)
        if not self.stage_selection.step(1 if event.type=='UP_ARROW' else -1,
                                         getattr(event,self.extend_modifier.lower()), len(self.previous_stages)+1):
            self.action_hint = 'At the first stage' if event.type=='UP_ARROW' else 'At the newest stage'
        self.sync_walk_mode()
        self.numeric_target = None
        self.rebuild_chain_base()
        self.refresh_shape()

    def sync_walk_mode(self):
        self.walk_cage = False

    def leave_stage_selection(self):
        if self.stage_selection.active:
            self.end_chain_gesture()
            self.chain_adjustment.cancel()
            self.stage_selection.clear()
            self.walk_cage = False
            self.rebuild_chain_base()
            self.refresh_shape()

    def store_selection_state(self, index, state):
        if index == len(self.previous_stages):
            self.restore_settings(state)
        else:
            history = self.previous_stages[index]
            self.previous_stages[index] = [*history, StageCheckpoint(state, tuple(self.previous_stages[:index]))]

    def selection_view(self):
        snapshot = self.selection_snapshot()
        first,last = snapshot['selection']
        owner = last if self.walk_cage else len(self.previous_stages)-self.stage_selection.cursor
        state = list(snapshot['effective'][owner])
        options = list(state[4][:len(InsetOptions.__annotations__)])
        options[Option.JOIN_BANDS] = ','.join(str(s[2]) for s in reversed(snapshot['effective'][first:last]))
        options[Option.PROFILE_MODE] = 'CAGE' if self.walk_cage else 'STAGE'
        options[Option.BEND_ANGLE] = sum(s[4][Option.BEND_ANGLE] for s in snapshot['effective'][first:last+1])
        options[Option.BEND_DIRECTION] = snapshot['effective'][first][4][Option.BEND_DIRECTION]
        state[4] = tuple(options)
        return tuple(state)

    def change_walk_options(self, *, individual=None, options=None):
        first,last = self.walking_scope()
        snapshot = self.selection_snapshot()
        for index in range(first,last+1):
            state = list(snapshot['states'][index])
            if individual is not None:
                state[3] = individual
            if options:
                settings = list(state[4])
                for name,value in options.items():
                    settings[tuple(InsetOptions.__annotations__).index(name)] = value
                state[4] = tuple(settings)
            self.store_selection_state(index, tuple(state))

    def apply_walk_popup(self, previous, current):
        if previous == current:
            return False
        for name,index in (('inset',0),('shift',1),('segments',2)):
            if previous[index] != current[index]:
                self.change_chain(self.selection_snapshot(), name, current[index]-previous[index])
        names = (*SPAN_PROPERTIES, 'bend_angle', 'bend_direction')
        for name in names:
            index = tuple(InsetOptions.__annotations__).index(name)
            if previous[4][index] != current[4][index]:
                self.change_chain(self.selection_snapshot(), name, current[4][index]-previous[4][index])
        native = {name:current[4][i] for i,name in enumerate(InsetOptions.__annotations__) if i<6 and previous[4][i]!=current[4][i]}
        self.change_walk_options(individual=current[3] if previous[3]!=current[3] else None, options=native)
        self.refresh_shape()
        return True

    def change_chain(self, gesture, prop, delta, reset=False, *, absolute=False):
        # Work from the gesture baseline so reversing a drag also reverses clamping.
        if not delta and not reset and not absolute:
            self.previous_stages = list(gesture['prefix'])
            self.restore_settings(gesture['states'][-1])
            self.refresh_shape(gesture=gesture)
            return
        if prop in {'bend_angle', 'bend_direction'}:
            self.change_chain_bend(gesture, prop, delta, reset, absolute=absolute)
            return
        updated = []
        for i, (raw, effective) in enumerate(zip(gesture['states'], gesture['effective'])):
            scope = gesture.get('selection')
            cage = prop.startswith('cage_')
            if scope and (not scope[0] <= i <= scope[1] or (cage and i != scope[1])):
                if i < len(gesture['prefix']):
                    updated.append(gesture['prefix'][i])
                else:
                    self.previous_stages = updated
                    self.restore_settings(raw)
                continue
            inset, shift, segments, individual, options, had_value = raw
            opts = list(options)
            if cage:
                index = tuple(InsetOptions.__annotations__).index(prop)
                default = 1 if prop=='cage_segments' else 0
                value = default if reset else (0 if absolute else options[index]) + delta
                field = self.properties.bl_rna.properties[prop]
                opts[index] = max(field.hard_min, min(field.hard_max, value))
                opts[Option.JOIN_BANDS] = ','.join(str(state[2]) for state in reversed(gesture['effective'][scope[0]:scope[1]]))
                opts[Option.PROFILE_MODE] = 'CAGE'
            elif prop in {'shift','inset'}:
                original = inset if prop == 'inset' else shift
                value = 0 if reset else (0 if absolute else original) + delta
                if prop == 'inset':
                    inset = value
                else:
                    shift = value
            elif prop == 'segments':
                segments = 1 if reset else max(1, min(MAX_SEGMENTS, (0 if absolute else effective[2]) + delta))
                opts[Option.SLICE_COUNTS] = ''
                if opts[Option.PROFILE_MODE] == 'CAGE':
                    opts[Option.CAGE_SEGMENTS] = segments
            else:
                index = {'profile':Option.PROFILE, 'twist':Option.TWIST, 'profile_bias':Option.PROFILE_BIAS, 'segment_bias':Option.SEGMENT_BIAS, 'mirrored_bias':Option.MIRRORED_BIAS}[prop]
                limits = {'profile_bias':1, 'segment_bias':2, 'mirrored_bias':2}
                value = 0 if reset else (0 if absolute else effective[4][index]) + delta
                if prop in limits:
                    value = max(-limits[prop], min(limits[prop], value))
                opts[index] = value
                span_index = {'profile':Option.SPAN_PROFILE,'twist':Option.SPAN_TWIST,'profile_bias':Option.SPAN_PROFILE_BIAS,'segment_bias':Option.SPAN_SEGMENT_BIAS,'mirrored_bias':Option.SPAN_BIAS}[prop]
                opts[span_index] = 0
                token = RESET_TOKENS[prop]
                opts[Option.STAGE_RESETS] = ' '.join(s for s in opts[Option.STAGE_RESETS].split() if s.split(':')[0] != token)
                if reset and opts[Option.PROFILE_MODE] == 'CAGE':
                    opts[{'profile':Option.CAGE_SMOOTH,'twist':Option.CAGE_TWIST,'profile_bias':Option.CAGE_BIAS,'segment_bias':Option.CAGE_SPACING,'mirrored_bias':Option.CAGE_CENTER}[prop]] = 0
            state = (inset, shift, segments, individual, tuple(opts),
                     bool(inset or shift or opts[Option.TWIST] or (segments > 1 and opts[Option.PROFILE])))
            if i < len(gesture['prefix']):
                history = gesture['prefix'][i]
                updated.append([*history, StageCheckpoint(state, tuple(updated))])
            else:
                self.previous_stages = updated
                self.inset, self.shift, self.segments = state[:3]
                self.set_options(opts)
        self.refresh_shape(gesture=gesture)

    def change_chain_bend(self, gesture, prop, delta, reset, *, absolute=False):
        first, last = gesture.get('selection') or (0, len(gesture['states'])-1)
        states = gesture['effective']
        total_length = sum(abs(s[1]) for s in states[first:last+1])
        if not total_length and prop == 'bend_angle' and not reset:
            self.action_hint = 'Add extrusion to bend this selection'
            self.header()
            return
        # Replace the in-progress checkpoint on each move, keeping earlier gestures.
        self.previous_stages = list(gesture['prefix'])
        minimum = preferences(bpy.context).polygon_bevel_bend_segments
        for i in range(first, last+1):
            state = list(gesture['states'][i])
            opts = list(state[4])
            if prop == 'bend_angle':
                previous_angle = opts[Option.BEND_ANGLE]
                baseline = 0. if absolute else previous_angle
                opts[Option.BEND_ANGLE] = 0. if reset else baseline + delta * abs(state[1])/total_length
                state[2] = activation_segments(state[2], opts[Option.BEND_ANGLE], previous_angle, minimum, reset=reset)
                if reset:
                    opts[Option.SLICE_COUNTS] = ''
            else:
                opts[Option.BEND_DIRECTION] = 0. if reset else (0. if absolute else opts[Option.BEND_DIRECTION]) + delta
            state[4] = tuple(opts)
            self.store_selection_state(i, tuple(state))
        self.refresh_shape(gesture=gesture)

    def end_chain_gesture(self, *, refresh=True):
        gesture = self.chain_gesture
        pending = self.cancel_stage_preview()
        if gesture and gesture['moved']:
            self.checkpoint()
        self.chain_gesture = None
        if refresh and gesture and (pending or gesture.get('light_preview')):
            self.refresh_surface()

    def start_local_shaping(self, context, key):
        action = self.key_actions[key]
        prop = self.adjusted_property(key)
        sensitivity = preferences(context).bevel_sensitivity/100
        if action in {'twist','bend_angle','bend_direction'}:
            scale = radians(.5) * sensitivity / context.preferences.system.ui_scale
        elif self.in_cage() or action in {'segment_bias','mirrored_bias'} or (self.join_bands and action == 'profile_bias'):
            scale = sensitivity / (150 * context.preferences.system.ui_scale)
        elif self.key_actions[key] == 'profile':
            scale = self.local_units_per_pixel(context) if self.join_bands or self.segments > 1 else 0
        else:
            scale = sensitivity / (150 * context.preferences.system.ui_scale) if self.segments > 1 else 0
        self.held_adjustment = (key, getattr(self, prop), scale)

    def take_shaping(self):
        # Keep the physical hold or tap latch across a change of scope.
        if self.chain_gesture and self.chain_gesture['key'] in self.key_actions:
            active = self.chain_adjustment
            self.end_chain_gesture(refresh=False)
            self.chain_adjustment = AdjustmentGesture()
        elif self.held_adjustment:
            active = self.adjustment
            self.adjustment = AdjustmentGesture()
            self.held_adjustment = None
        else:
            return None
        active.forget_tap()
        active.can_latch = False
        return active

    def resume_shaping(self, context, event, active):
        if active is None:
            return
        active.rebase(event)
        key = active.key
        if self.chain_started is None and not self.stage_selection.active:
            self.adjustment = active
            self.start_local_shaping(context, key)
            return
        self.chain_used = True
        self.chain_adjustment = active
        self.chain_gesture = dict(self.selection_snapshot(), key=key, prop=self.key_actions[key],
                                  x=active.x, y=active.y, moved=False, delta=0,
                                  unit=self.local_units_per_pixel(context),
                                  scale=context.preferences.system.ui_scale)

    def chain_input(self, context, event):
        walking = self.stage_selection.active and self.chain_started is None
        key, press = event.type, event.value == 'PRESS'
        now = monotonic()
        interval = context.preferences.inputs.mouse_double_click_time / 1000
        if key == self.action_keys['all_stages'] and press and self.chain_started is None:
            if event.ctrl or event.shift or event.alt or event.oskey or self.join_bands:
                return None
            active = self.take_shaping()
            self.checkpoint()
            self.chain_started, self.chain_used = now, False
            self.chain_initial_prefix = tuple(self.previous_stages)
            self.chain_tap = None
            self.chain_adjustment.cancel()
            self.adjustment.cancel()
            self.drag_counts = []
            self.drag = self.segment_drag = self.handle_drag = self.held_adjustment = None
            self.refresh_shape()
            self.resume_shaping(context, event, active)
            return {'RUNNING_MODAL'}
        if self.chain_started is None and not walking:
            return None
        if not walking and key == self.action_keys['all_stages'] and event.value == 'RELEASE':
            tap = key == self.action_keys['all_stages'] and not self.chain_used and now-self.chain_started <= interval
            active = self.take_shaping()
            self.end_chain_gesture(refresh=False)
            self.chain_adjustment.cancel()
            self.chain_started = None
            if any(a is not b for a,b in zip(self.previous_stages,self.chain_initial_prefix)):
                self.rebuild_chain_base()
            self.chain_initial_prefix = ()
            self.refresh_shape()
            self.resume_shaping(context, event, active)
            if tap:
                for name in ('Mesh','Object Non-modal','3D View','3D View Generic','Window','Frames'):
                    binding = bound_command(context, event, name)
                    if binding:
                        if binding.idname in {'view3d.view_all','view3d.view_selected'}:
                            self.frame_source(binding)
                            return {'RUNNING_MODAL'}
                        return self.handoff(context, binding)
            return {'RUNNING_MODAL'}
        if key == 'ESC':
            self.end_chain_gesture()
            self.chain_adjustment.cancel()
            self.chain_started = None
            return None
        if key == self.action_keys['all_stages']:
            return {'RUNNING_MODAL'}
        g = self.chain_gesture
        shaping = bool(g and g['key'] in self.key_actions)
        if shaping:
            outcome = self.chain_adjustment.handle(
                event, now, interval, context.preferences.inputs.drag_threshold_mouse,
                snap_event=snap_state(self.snap_modifier,event)[0],
                adjustment_keys=self.key_actions, horizontal=False)
            if outcome in {'CONFIRM', 'RELEASE', 'SWITCH'}:
                self.end_chain_gesture()
                g = None
                if outcome != 'SWITCH':
                    return {'RUNNING_MODAL'}
            elif outcome == 'LATCH':
                g['x'], g['y'] = self.chain_adjustment.x, self.chain_adjustment.y
                return {'RUNNING_MODAL'}
            elif outcome == 'WAIT':
                return {'RUNNING_MODAL'}
        elif g and key == g['key'] and event.value == 'RELEASE':
            within_click = max(abs(event.mouse_x-g['x']), abs(event.mouse_y-g['y'])) <= context.preferences.inputs.drag_threshold_mouse
            if g['tap_candidate'] and within_click and not g['moved'] and now-g['start'] <= interval:
                self.chain_tap = (key,now,event.mouse_x,event.mouse_y)
            self.end_chain_gesture()
            if walking and key == 'RIGHTMOUSE' and not g['moved']:
                self.apply_click = event.mouse_x,event.mouse_y
                self.apply_deadline = now+interval
                self.apply_timer = context.window_manager.event_timer_add(interval,window=context.window)
            return {'RUNNING_MODAL'}
        if g and (key == 'MOUSEMOVE' or snap_state(self.snap_modifier,event)[0]):
            dx, dy = event.mouse_x-g['x'], event.mouse_y-g['y']
            threshold = context.preferences.inputs.drag_threshold_mouse
            if max(abs(dx), abs(dy)) > threshold:
                g['tap_candidate'] = False
            if not g['moved'] and max(abs(dx),abs(dy)) < threshold:
                return {'RUNNING_MODAL'}
            prop = g['prop']
            if prop is None:
                if g['handles']:
                    g['handle'] = direction_handle(g['handles'],dx,dy,threshold)
                    if g['handle'] is None:
                        return {'RUNNING_MODAL'}
                    prop = g['prop'] = g['handle'][0]
                else:
                    prop = g['prop'] = 'inset' if abs(dx)>=abs(dy) else 'shift'
            if prop in {'inset','shift'}:
                if g['handles'] and not g['handle']:
                    g['handle'] = (prop,g['handles'][prop][1])
                self.last_mouse_axis = prop
                distance = dx if prop == 'inset' else dy
                if g['handle']:
                    distance = Vector((dx,dy)).dot(g['handle'][1]) * (-1 if prop=='inset' else 1)
                delta = distance*g['unit']
                if prop == 'inset':
                    delta *= preferences(context).polygon_bevel_inset_sensitivity/100
            elif prop in {'segments','cage_segments'}:
                delta = segment_steps(dx, g['scale'])
            elif prop == 'profile':
                delta = dx*g['unit']
            else:
                delta = dx*(radians(.5) if prop in {'twist','bend_angle','bend_direction'} else 1/150)/g['scale'] * preferences(context).bevel_sensitivity/100
            if prop not in {'segments','cage_segments'} and snap_state(self.snap_modifier,event)[1]:
                delta = snapped(context,prop,delta)
            if delta != g['delta']:
                g['delta'], g['moved'] = delta, True
                if walking and not feature_enabled(context,'stage_selection',self):
                    return {'RUNNING_MODAL'}
                self.change_chain(g, prop, delta)
            return {'RUNNING_MODAL'}
        prop = self.key_actions.get(key)
        if not g and (press or event.value=='DOUBLE_CLICK') and (
                key in {'LEFTMOUSE','RIGHTMOUSE'} or prop in SPAN_PROPERTIES or prop in {'bend_angle','bend_direction'}):
            if event.ctrl:
                return None
            if event.alt or event.oskey:
                return {'PASS_THROUGH'}
            self.chain_used = True
            self.checkpoint()
            prefix = tuple(self.previous_stages)
            self.history[self.history_pos] = StageCheckpoint(self.settings(), prefix)
            states = [h[-1] for h in prefix] + [self.settings()]
            handle = None
            if key == 'LEFTMOUSE':
                handle = self.picked_handle(context, Vector((event.mouse_region_x,event.mouse_region_y)))
                prop = handle[0] if handle else None
            if key == 'RIGHTMOUSE':
                prop = 'cage_segments' if walking and self.walk_cage else 'segments'
            if walking and self.walk_cage and prop in CAGE_ACTIONS:
                prop = CAGE_ACTIONS[prop]
            g = dict(selection=self.walking_scope(),key=key, prop=prop, start=now, x=event.mouse_x, y=event.mouse_y,
                     unit=self.local_units_per_pixel(context), scale=context.preferences.system.ui_scale,
                     prefix=prefix, states=states, effective=resolved_stages(states), handle=handle,
                     moved=False, tap_candidate=True, delta=0, handles=(self.handles(context) if key=='LEFTMOUSE' and
                         preferences(context).polygon_bevel_drag_direction=='GIZMO' else {}))
            tap, self.chain_tap = self.chain_tap, None
            if key in self.key_actions:
                reset = self.chain_adjustment.begin(event, now, interval)
            else:
                self.chain_adjustment.cancel()
                reset = bool(tap and tap[0]==key and now-tap[1]<=interval and
                             max(abs(event.mouse_x-tap[2]),abs(event.mouse_y-tap[3]))<=context.preferences.inputs.drag_threshold_mouse)
            if reset:
                target = self.last_mouse_axis if key=='LEFTMOUSE' else prop
                if target:
                    self.change_chain(g,target,0,reset=True)
                    g['prefix'] = tuple(self.previous_stages)
                    g['states'] = [h[-1] for h in g['prefix']] + [self.settings()]
                    g['effective'] = resolved_stages(g['states'])
                    g['prop'] = target
                    if key == 'LEFTMOUSE':
                        g['handle'] = (target,g['handles'][target][1]) if g['handles'] else None
                    g['moved'] = True
                    if key in self.key_actions:
                        self.chain_adjustment.moved = True
                else:
                    self.action_hint = 'Drag inset or extrusion first'
                    self.header()
            self.chain_gesture = g
        if walking:
            return {'RUNNING_MODAL'} if self.chain_gesture else None
        if press:
            self.chain_used = True
        return {'RUNNING_MODAL'}

    @staticmethod
    def binding_operator(binding):
        group, name = binding.idname.split('.')
        op = getattr(getattr(bpy.ops,group),name)
        props = {p.identifier:getattr(binding.properties,p.identifier)
                 for p in binding.properties.bl_rna.properties
                 if p.identifier!='rna_type' and binding.properties.is_property_set(p.identifier)}
        return op, props

    def frame_source(self, binding):
        # Native framing reads the edit mesh. Restore preview-hidden faces while
        # Blender computes the bounds, then put the ghost surface back.
        masked = bool(self.masked)
        if masked:
            self.unmask_source()
        try:
            op, props = self.binding_operator(binding)
            if op.poll():
                op('INVOKE_DEFAULT', **props)
        finally:
            if masked:
                self.mask_source()

    def handoff(self, context, binding):
        window,area,region,obj = context.window,context.area,context.region,self.obj
        # Capture the operator and its settings before finishing (keymaps can rebuild).
        op, props = self.binding_operator(binding)
        status = self.finish(context,True)
        def invoke_bound():
            if area in window.screen.areas[:] and region in area.regions[:]:
                with bpy.context.temp_override(window=window,area=area,region=region):
                    if context.edit_object==obj and op.poll():
                        op('INVOKE_DEFAULT',**props)
        bpy.app.timers.register(invoke_bound)
        return status

    def interrupt_adjustment(self):
        self.clear_gizmo_input()
        self.end_drag_preview()
        self.clear_apply_timer()
        self.end_chain_gesture()
        self.chain_adjustment.cancel()
        self.chain_tap = None
        if self.chain_started is not None:
            self.chain_used = True
        self.checkpoint()
        self.drag = self.segment_drag = self.handle_drag = self.held_adjustment = None
        self.adjustment.cancel()
        self.last_click = self.click_origin = None
        self.await_axis_press = True
        self.header()

    def handle(self, context, event):
        if (self.base is None or not self.poll(context) or context.edit_object != self.obj or
                context.edit_object.data != self.mesh or context.area != self.area):
            self.cleanup()
            return {'CANCELLED'}
        history = self.stack_history_input(context,event)
        if history is not None:
            return history
        key = event.type
        press = event.value == 'PRESS'
        numeric = bevel_numbers.handle(self, context, event)
        if numeric is not None:
            return numeric
        if self.popup_open:
            return {'RUNNING_MODAL'}
        routed = route_shortcut(self, context, event, polygon=True)
        if routed is not None:
            return routed
        if press and self.action_hint and not event.is_repeat:
            self.action_hint = ''
            self.header()
        if self.apply_timer is not None:
            if key == 'TIMER' and monotonic() >= self.apply_deadline:
                return self.finish(context, True)
            if key == 'RIGHTMOUSE' and event.value in {'PRESS','DOUBLE_CLICK'}:
                x,y = self.apply_click
                near = max(abs(event.mouse_x-x), abs(event.mouse_y-y)) <= context.preferences.inputs.drag_threshold_mouse
                self.clear_apply_timer()
                if near and not (event.alt or event.ctrl or event.shift or event.oskey):
                    self.checkpoint()
                    if self.walking_scope():
                        prop = 'cage_segments' if self.walk_cage else 'segments'
                        self.change_chain(self.selection_snapshot(),prop,0,reset=True)
                        self.checkpoint()
                        return {'RUNNING_MODAL'}
                    if self.in_cage():
                        self.cage_segments = 1
                    self.change_slices([1]*len(self.selected_counts()))
                    self.refresh_shape()
                    self.checkpoint()
                    return {'RUNNING_MODAL'}
            elif press:
                self.clear_apply_timer()
        snap_event, snap = snap_state(self.snap_modifier, event)
        if snap_event and not snap:
            self.release_snap(event)
        axis = getattr(self, 'axis', None)
        if axis and preferences(context).polygon_bevel_drag_direction=='GIZMO':
            self.axis = axis = None
            self.drag = self.handle_drag = None
            self.await_axis_press = True
        if key == 'WINDOW_DEACTIVATE':
            self.pause_interaction(context)
            return {'RUNNING_MODAL'}
        if undo_requested(event):
            if press:
                self.pause_interaction(context)
                self.step_history(context, event.shift)
            return {'RUNNING_MODAL'}
        if feature_enabled(context,'stage_selection',self) and press and key in {'UP_ARROW','DOWN_ARROW'} and not event.is_repeat:
            self.walk_stages(event)
            return {'RUNNING_MODAL'}
        if self.stage_selection.active and press and key == 'I':
            self.checkpoint()
            view = self.selection_view()
            self.change_walk_options(individual=not view[3])
            self.refresh_shape()
            self.checkpoint()
            return {'RUNNING_MODAL'}
        if ((feature_enabled(context,'all_stages',self) and key == self.action_keys['all_stages']) or
                self.chain_started is not None or self.stage_selection.active):
            result = self.chain_input(context,event)
            if result is not None:
                return result
        if press and key != 'LEFTMOUSE':
            self.last_click = None
        held = getattr(self, 'held_adjustment', None)
        if held:
            active_key, initial, scale = held
            outcome = self.adjustment.handle(
                event, monotonic(), context.preferences.inputs.mouse_double_click_time / 1000,
                context.preferences.inputs.drag_threshold_mouse, snap_event=snap_event,
                adjustment_keys=self.key_actions)
            if outcome in {'CONFIRM', 'RELEASE', 'SWITCH'}:
                self.held_adjustment = None
                self.checkpoint()
                self.header()
                if outcome != 'SWITCH':
                    return {'RUNNING_MODAL'}
            elif outcome == 'LATCH':
                self.checkpoint()
                self.header()
                return {'RUNNING_MODAL'}
            elif outcome == 'MOVE':
                value = initial + (event.mouse_x-self.adjustment.x) * scale
                prop = self.adjusted_property(active_key)
                if snap and scale:
                    value = snapped(context, prop, value)
                before = getattr(self, prop)
                setattr(self, prop, value)
                if getattr(self, prop) != before:
                    self.refresh_drag()
                return {'RUNNING_MODAL'}
            elif outcome == 'WAIT':
                return {'RUNNING_MODAL'}
        if press and key not in self.key_actions:
            self.adjustment.forget_tap()
        if press and key in self.key_actions and not (event.ctrl or event.alt or event.oskey):
            self.checkpoint()
            self.drag = self.segment_drag = self.handle_drag = None
            now = monotonic()
            prop = self.adjusted_property(key)
            if self.adjustment.begin(event, now, context.preferences.inputs.mouse_double_click_time / 1000):
                setattr(self, prop, 0)
                if prop == 'bend_angle':
                    self.segments = 1
                if self.join_bands:
                    action = self.key_actions[key]
                    for name in (action, SPAN_PROPERTIES[action], CAGE_ACTIONS[action]):
                        setattr(self, name, 0)
                    resets = dict(e.split(':') for e in self.stage_resets.split())
                    token = RESET_TOKENS[self.key_actions[key]]
                    resets[token] = max(int(resets.get(token,0)),len(self.join_bands.split(',')))
                    self.stage_resets = ' '.join(f'{k}:{v}' for k,v in resets.items())
                self.refresh_shape()
                self.checkpoint()
                self.adjustment.moved = True
            else:
                self.adjustment.moved = False
            action = self.key_actions[key]
            states = [self.settings()]
            if self.join_bands:
                depth = 1 + len(self.join_bands.split(','))
                states = resolved_stages([s[-1] for s in self.previous_stages] + states)[-depth:]
            if self.in_cage():
                if action == 'profile_bias' and not self.cage_smooth:
                    self.action_hint = 'Increase Cage Smoothing to see Smoothing Bias'
            elif action not in {'twist','bend_angle','bend_direction'} and all(s[2] < 2 for s in states):
                self.action_hint = 'Add segments with RMB drag to see this adjustment'
            elif action == 'mirrored_bias' and all(s[2] < 2 or (s[2] == 2 and not s[4][Option.SEGMENT_BIAS]) for s in states):
                self.action_hint = 'Middle ring is centered - add a segment or adjust Segment Spacing'
            elif action == 'profile_bias' and all(not s[4][Option.PROFILE] for s in states):
                self.action_hint = 'Add Profile Amount to see Profile Bias'
            elif action in {'segment_bias','mirrored_bias'} and all(not s[-1] for s in states):
                self.action_hint = 'Adjust inset or extrusion to see ring spacing'
            if self.action_hint:
                self.header()
            self.start_local_shaping(context, key)
            return {'RUNNING_MODAL'}
        if press:
            km = context.window_manager.keyconfigs.user.keymaps.get('Screen')
            if km and any(k.active and k.idname == 'screen.redo_last' and k.type == key
                          and k.value in {'ANY', event.value} and k.key_modifier == 'NONE'
                          and (k.any or all(getattr(k, m) in {-1, getattr(event, m)}
                                            for m in ('ctrl','shift','alt','oskey')))
                          for k in km.keymap_items):
                self.drag = self.segment_drag = self.handle_drag = None
                bpy.ops.mesh.modestbevel_polygon_bevel_settings('INVOKE_DEFAULT')
                return {'RUNNING_MODAL'}
        if press and key == 'ESC':
            return self.finish(context, False)
        if key == 'RIGHTMOUSE' and press and not (event.alt or event.ctrl or event.shift):
            self.checkpoint()
            self.segment_drag = (event.mouse_x, event.mouse_y, self.cage_segments if self.in_cage() else self.segments)
            self.drag_counts = self.selected_counts() if self.join_bands and not self.in_cage() else []
            self.last_drag_counts = self.drag_counts
            self.segment_moved = False
            self.drag = self.handle_drag = None
            return {'RUNNING_MODAL'}
        if self.segment_drag is not None:
            x, y, initial = self.segment_drag
            if key in {'MOUSEMOVE', 'RIGHTMOUSE'}:
                dx, dy = event.mouse_x - x, event.mouse_y - y
                self.segment_moved |= max(abs(dx), abs(dy)) >= context.preferences.inputs.drag_threshold_mouse
                if self.join_bands and not feature_enabled(context,'stage_selection',self):
                    if key == 'RIGHTMOUSE' and event.value == 'RELEASE':
                        self.segment_drag = None
                        if not self.segment_moved:
                            return self.finish(context,True)
                    return {'RUNNING_MODAL'}
                steps = segment_steps(dx, context.preferences.system.ui_scale)
                requested = [n + steps for n in (self.drag_counts or [initial])]
                limit_hint = ('Minimum is one segment' if max(requested) < 1 else
                              f'Maximum is {MAX_SEGMENTS} segments' if min(requested) > MAX_SEGMENTS else '')
                if limit_hint != self.action_hint:
                    self.action_hint = limit_hint
                    self.header()
                count = max(1, min(MAX_SEGMENTS, initial + steps))
                prop = 'cage_segments' if self.in_cage() else 'segments'
                if self.drag_counts:
                    counts = [max(1,min(MAX_SEGMENTS,n+steps)) for n in self.drag_counts]
                    if counts != self.last_drag_counts:
                        self.change_slices(counts)
                        self.last_drag_counts = counts
                        self.refresh_drag()
                elif count != getattr(self,prop):
                    setattr(self,prop,count)
                    self.refresh_drag()
            if key == 'RIGHTMOUSE' and event.value == 'RELEASE':
                self.segment_drag = None
                if not self.segment_moved:
                    if self.join_bands:
                        delay = context.preferences.inputs.mouse_double_click_time / 1000
                        self.apply_click = x,y
                        self.apply_deadline = monotonic()+delay
                        self.apply_timer = context.window_manager.event_timer_add(delay,window=context.window)
                        return {'RUNNING_MODAL'}
                    return self.finish(context, True)
            return {'RUNNING_MODAL'}
        if key == 'BACK_SPACE' and not (event.ctrl or event.alt or event.shift or event.oskey):
            if press and not event.is_repeat:
                if self.join_bands:
                    self.action_hint = 'Leave the span to remove a stage'
                    self.header()
                else:
                    self.step_history(context, False, whole_stage=True)
            return {'RUNNING_MODAL'}
        if press and key == 'G' and not (event.ctrl or event.alt or event.shift or event.oskey):
            return self.finish(context, True) | {'PASS_THROUGH'}
        if press and not event.is_repeat and launch_pressed(context, event):
            return self.finish(context, True)
        if press and key in {'RET', 'NUMPAD_ENTER'}:
            return self.finish(context, True)
        fresh = key == 'LEFTMOUSE' and getattr(event,self.fresh_modifier.lower()) and not event.alt
        repeat_key = key == 'R' and not (event.ctrl or event.alt or event.shift or event.oskey or event.is_repeat)
        if press and (repeat_key or fresh):
            self.leave_stage_selection()
            self.mouse_strokes = []
            self.last_click = None
            if self.has_value:
                self.checkpoint()
                del self.history[self.history_pos+1:]
                self.next_stages.clear()
                self.previous_stages.append(self.history)
                self.advance_base(cache_walls=True)
                self.join_bands = ''
                self.profile_mode = 'STAGE'
                self.cage_segments = 1
                self.cage_smooth = 1
                self.cage_twist = self.cage_bias = self.cage_spacing = self.cage_center = 0
                self.span_segment_bias = self.span_bias = self.span_profile = self.span_profile_bias = self.span_twist = 0
                self.stage_resets = ''
                self.slice_counts = ''
                empty_options = list(self.inset_options())
                empty_options[Option.BEND_ANGLE] = 0.
                self.history = [(0.0, 0.0, 1, self.individual, tuple(empty_options), False)]
                self.history_pos = 0
            self.drag = None
            self.handle_drag = None
            if fresh:
                self.inset = self.shift = 0
                self.bend_angle = self.bend_activation_angle = 0
                self.segments = 1
                self.profile = self.twist = 0
                self.profile_bias = self.segment_bias = self.mirrored_bias = 0
                self.has_value = False
                self.history = [self.settings()]
                self.history_pos = 0
            if axis:
                self.axis = 'Auto'
            if fresh:
                mouse = Vector((event.mouse_region_x,event.mouse_region_y))
                self.handle_drag = self.picked_handle(context,mouse)
            self.checkpoint()
            if axis or fresh:
                self.begin_drag(context, event)
            if self.has_value:
                self.preview()
            else:
                self.batch = None
                self.idle_surface()
                self.header()
            return {'RUNNING_MODAL'}
        if press and key == 'I':
            self.checkpoint()
            self.individual = not self.individual
            self.checkpoint()
            if self.has_value:
                self.preview()
            else:
                self.header()
            return {'RUNNING_MODAL'}
        if press and event.type not in {'LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE'}:
            keymaps = context.window_manager.keyconfigs.user.keymaps
            for name in ('Mesh', 'Object Non-modal', '3D View'):
                km = keymaps.get(name)
                binding = next((k for k in km.keymap_items
                              if k.active and k.type == key and k.value in {'ANY', event.value}
                              and k.idname in {'mesh.select_mode', 'object.mode_set',
                                              'object.editmode_toggle', 'wm.tool_set_by_id'}
                              and k.key_modifier == 'NONE'
                              and (k.any or all(getattr(k, m) in {-1, getattr(event, m)}
                                                for m in ('ctrl','shift','alt','oskey')))
                              ), None) if km else None
                if binding:
                    return self.handoff(context, binding)
        if key == 'LEFTMOUSE':
            if axis is None and (event.value == 'RELEASE' or not (event.ctrl or event.alt or event.shift or event.oskey)):
                last = getattr(self, 'last_click', None)
                now = monotonic()
                if press or event.value == 'DOUBLE_CLICK':
                    self.click_origin = (now, event.mouse_x, event.mouse_y)
                    self.last_click = None
                    if last and now-last[0] <= context.preferences.inputs.mouse_double_click_time / 1000 and max(
                            abs(event.mouse_x-last[1]), abs(event.mouse_y-last[2])) <= context.preferences.inputs.drag_threshold_mouse:
                        self.click_origin = self.drag = self.handle_drag = None
                        strokes = getattr(self, 'mouse_strokes', [])
                        if strokes:
                            name, before, after = strokes.pop()
                            if getattr(self, name) == after:
                                self.checkpoint()
                                setattr(self, name, before)
                                self.refresh_shape()
                                self.checkpoint()
                        else:
                            self.action_hint = 'No inset or extrusion drag to reset'
                            self.header()
                        return {'RUNNING_MODAL'}
                elif event.value == 'RELEASE' and self.drag:
                    origin = getattr(self, 'click_origin', None)
                    _, _, inset, shift, _ = self.drag
                    inset,shift = getattr(self,'drag_initial',(inset,shift))
                    prop = 'inset' if inset != self.inset else 'shift'
                    before = inset if prop == 'inset' else shift
                    after = getattr(self, prop)
                    if before != after:
                        self.last_mouse_axis = prop
                        strokes = getattr(self, 'mouse_strokes', [])
                        strokes.append((prop, before, after))
                        self.mouse_strokes = strokes
                    elif (origin and now-origin[0] <= context.preferences.inputs.mouse_double_click_time / 1000
                          and max(abs(event.mouse_x-origin[1]), abs(event.mouse_y-origin[2])) <= context.preferences.inputs.drag_threshold_mouse):
                        self.last_click = origin
                    self.click_origin = None
            if press:
                self.checkpoint()
                if axis:
                    self.axis = 'Inset' if axis == 'Shift' else 'Shift' if axis == 'Inset' else 'Auto'
                    self.header()
                else:
                    mouse = Vector((event.mouse_region_x,event.mouse_region_y))
                    self.handle_drag = self.picked_handle(context,mouse)
                self.begin_drag(context, event)
            elif event.value == 'RELEASE' and not axis:
                self.drag = None
                self.handle_drag = None
        elif key == 'MOUSEMOVE' or (snap_event and self.drag):
            if not self.drag:
                if axis and not getattr(self,'await_axis_press',False):
                    self.begin_drag(context, event)
                return {'RUNNING_MODAL'}
            x, y, inset, shift, unit = self.drag
            dx, dy = event.mouse_x - x, event.mouse_y - y
            if self.click_origin and max(abs(dx), abs(dy)) > context.preferences.inputs.drag_threshold_mouse:
                self.click_origin = None
            if not self.handle_drag and self.drag_handles:
                self.handle_drag = direction_handle(self.drag_handles,dx,dy,context.preferences.inputs.drag_threshold_mouse)
                if self.handle_drag is None:
                    return {'RUNNING_MODAL'}
            if self.handle_drag:
                name,direction = self.handle_drag
                distance = Vector((dx,dy)).dot(direction)
                if name == 'inset':
                    axis, dx = 'Inset', -distance
                else:
                    axis, dy = 'Shift', distance
            elif axis is None:
                axis = self.stroke_axis
            if axis == 'Auto':
                direction = stroke_axis(dx, dy, context.preferences.inputs.drag_threshold_mouse)
                if direction is None:
                    return {'RUNNING_MODAL'}
                axis = 'Inset' if direction == 'X' else 'Shift'
                if self.axis is None:
                    self.stroke_axis = axis
                else:
                    self.axis = axis
            before = self.inset, self.shift
            if axis != 'Shift':
                value = inset + dx * unit * self.inset_sensitivity
                self.inset = snapped(context, 'inset', value) if snap else value
            if axis != 'Inset':
                value = shift + dy * unit
                self.shift = snapped(context, 'shift', value) if snap else value
            if (self.inset, self.shift) != before:
                self.last_mouse_axis = 'inset' if self.inset != before[0] else 'shift'
                self.refresh_drag()
        return {'RUNNING_MODAL'}

    def release_snap(self, event):
        """Keep the displayed result when snapping ends; continue from here."""
        g = self.chain_gesture
        if g and g['moved'] and g['prop'] not in {'segments','cage_segments'}:
            g.update(self.selection_snapshot())
            g['x'], g['y'], g['delta'] = event.mouse_x, event.mouse_y, 0
            self.chain_adjustment.rebase(event)
        held = getattr(self,'held_adjustment',None)
        if held:
            key,_,scale = held
            self.held_adjustment = key,getattr(self,self.adjusted_property(key)),scale
            self.adjustment.rebase(event)
        if self.drag:
            self.drag = event.mouse_x,event.mouse_y,self.inset,self.shift,self.drag[4]

    def adjusted_property(self,key):
        if self.in_cage():
            return CAGE_ACTIONS[self.key_actions[key]]
        if self.join_bands and self.key_actions[key] in SPAN_PROPERTIES:
            return SPAN_PROPERTIES[self.key_actions[key]]
        return self.key_actions[key]

    def clear_apply_timer(self):
        if getattr(self,'apply_timer',None) is not None:
            bpy.context.window_manager.event_timer_remove(self.apply_timer)
            self.apply_timer = None

    def selected_counts(self):
        if self.walking_scope():
            snapshot = self.selection_snapshot()
            first,last = snapshot['selection']
            return [state[2] for state in reversed(snapshot['effective'][first:last+1])]
        states = resolved_stages([s[-1] for s in self.previous_stages]+[self.settings()])
        depth = len(self.join_bands.split(',')) if self.join_bands else 0
        return [s[2] for s in reversed(states[-1-depth:])]

    def change_slices(self,counts):
        self.segments = counts[0]
        previous = self.slice_counts.split()
        self.slice_counts = ' '.join([str(n) for n in counts[1:]]+previous[len(counts)-1:])

    def begin_drag(self, context, event):
        self.await_axis_press = False
        self.stroke_axis = 'Auto'
        follow = preferences(context).polygon_bevel_drag_direction=='GIZMO'
        self.drag_handles = self.handles(context) if follow else {}
        if follow:
            self.axis = None
            if getattr(self,'gizmo_direction_fallback',False):
                self.action_hint = 'Follow Gizmo uses screen axes at this viewing angle'
        unit = self.local_units_per_pixel(context)
        if unit:
            self.inset_sensitivity = preferences(context).polygon_bevel_inset_sensitivity / 100
            self.drag = (event.mouse_x, event.mouse_y, self.inset, self.shift, unit)
            self.drag_initial = self.inset,self.shift


class MODESTBEVEL_OT_polygon_bevel_settings(OperationSections, InsetOptions, bpy.types.Operator):
    bl_idname = 'mesh.modestbevel_polygon_bevel_settings'
    bl_label = 'Modo Polygon Bevel'
    bl_options = {'INTERNAL'}

    inset: FloatProperty(name='Inset', subtype='DISTANCE', unit='LENGTH', precision=4)
    shift: FloatProperty(name='Extrusion', subtype='DISTANCE', unit='LENGTH', precision=4)
    segments: IntProperty(name='Segments', default=1, min=1, max=MAX_SEGMENTS)
    individual: BoolProperty(name='Individual Faces')

    def check(self, context):
        session = getattr(self, 'session', None)
        if session is None or _sessions.get(self.mesh_key) is not session:
            return False
        layout_changed = self.layout_changed()
        self.wall_material = min(self.wall_material, len(session.obj.material_slots)-1)
        if not session.stage_selection.active:
            self.segments = activation_segments(self.segments, self.bend_angle, session.bend_angle,
                                                preferences(context).polygon_bevel_bend_segments)
        state = (self.inset, self.shift, self.segments, self.individual, self.inset_options(),
                 self.has_shape())
        if session.stage_selection.active:
            changed = session.apply_walk_popup(self.walk_previous, state)
            self.walk_previous = state
            return changed or layout_changed
        if session.settings() == state:
            return layout_changed
        session.restore_settings(state)
        if session.has_value:
            session.preview()
        else:
            session.batch = None
            session.handle_center = session.center.copy()
            session.idle_surface()
            session.header()
        return True

    def invoke(self, context, event):
        obj = context.edit_object
        session = _sessions.get(obj.data.as_pointer()) if obj else None
        if session is None or session.area != context.area or session.popup_open:
            return {'CANCELLED'}
        session.checkpoint()
        self.mesh_key = session.mesh_key
        self.initial = session.selection_view() if session.stage_selection.active else session.settings()
        self.inset, self.shift, self.segments, self.individual = self.initial[:4]
        self.set_options(self.initial[4])
        self.walk_previous = (self.inset, self.shift, self.segments, self.individual,
                              self.inset_options(), self.has_shape())
        self.session = session
        self.remember_layout()
        session.popup_open = True
        return context.window_manager.invoke_popup(self, width=330)

    def draw(self, context):
        layout = self.layout
        layout.label(text='Modo Polygon Bevel')
        walking = self.session.stage_selection.active
        if walking:
            first,last = self.session.walking_scope()
            layout.label(text=f'Selected stages {first+1}–{last+1}')
        col = layout.column()
        col.use_property_split = True
        for name in ('inset','shift','segments','individual'):
            col.prop(self,name)
        has_rings = any(n>1 for n in self.session.selected_counts()) if walking else self.segments>1
        if feature_enabled(context,'profile',self.session):
            row = col.row()
            row.enabled = has_rings
            row.prop(self,'profile')
            body = operation_section(layout,self,'show_profile_options','Profile & Spacing')
            if body is not None:
                body.enabled = has_rings
                for name in ('profile_bias','segment_bias','mirrored_bias'):
                    body.prop(self,name,slider=True)
        if feature_enabled(context,'twist',self.session):
            col.prop(self,'twist')
        if feature_enabled(context,'bend',self.session):
            col.prop(self,'bend_angle')
            col.prop(self,'bend_direction')
        body = operation_section(layout,self,'show_geometry_options','Geometry Options')
        if body is not None:
            body.prop(self,'use_even_offset')
            body.prop(self,'use_relative_offset')
            group = body.column()
            group.enabled = not self.individual
            group.prop(self,'use_boundary')
            group.prop(self,'use_edge_rail')
            body.prop(self,'use_interpolate')
        body = operation_section(layout,self,'show_surface_options','Surface')
        if body is not None:
            body.prop(self,'wall_material')
            if 0 <= self.wall_material < len(context.edit_object.material_slots):
                body.label(text=context.edit_object.material_slots[self.wall_material].name or 'Empty slot')

    def execute(self, context):
        if _sessions.get(self.mesh_key) is self.session:
            self.check(context)
            self.session.checkpoint()
            self.session.popup_open = False
            self.session.header()
        return {'FINISHED'}

    def cancel(self, context):
        # A native property popup reports dismissal through cancel, including outside clicks.
        self.execute(context)


def menu(self, context):
    if context.tool_settings.mesh_select_mode[2] and MODESTBEVEL_OT_polygon_bevel.poll(context):
        self.layout.operator_context = 'INVOKE_REGION_WIN'
        self.layout.operator(MODESTBEVEL_OT_polygon_bevel.bl_idname)


def register():
    bpy.utils.register_class(MODESTBEVEL_OT_polygon_bevel)
    bpy.utils.register_class(MODESTBEVEL_OT_polygon_bevel_settings)
    bpy.types.VIEW3D_MT_edit_mesh_faces.append(menu)
    bpy.app.handlers.load_pre.append(stop_previews)
    bpy.app.handlers.save_pre.append(before_save)
    bpy.app.handlers.save_post.append(after_save)
    bpy.app.handlers.save_post_fail.append(after_save)


def unregister():
    stop_previews()
    for hooks, callback in ((bpy.app.handlers.save_pre, before_save),
                            (bpy.app.handlers.save_post, after_save),
                            (bpy.app.handlers.save_post_fail, after_save)):
        if callback in hooks:
            hooks.remove(callback)
    if stop_previews in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(stop_previews)
    bpy.types.VIEW3D_MT_edit_mesh_faces.remove(menu)
    bpy.utils.unregister_class(MODESTBEVEL_OT_polygon_bevel)
    bpy.utils.unregister_class(MODESTBEVEL_OT_polygon_bevel_settings)

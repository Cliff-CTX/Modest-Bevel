"""Signed polygon inset with a shaded viewport preview."""
from .bevel_gestures import read_shortcuts, snap_state, stroke_axis, segment_steps, snapped, launch_pressed, bound_command, control_level, draw_level, gizmo_hidden
from .span_cage import smooth_span
from .bevel_adjustment import AdjustmentGesture
from .bevel_stage_selection import StageSelection
from .bevel_replay import ReplayPrefix
from .bevel_ui import route_interface
from . import bevel_readout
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
        session.unmask_source()


@persistent
def after_save(_):
    for session in _sessions.values():
        if session.surface or session.previous_stages:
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


def make_preview_shader():
    interface = gpu.types.GPUStageInterfaceInfo('modestbevel_bevel_surface')
    interface.smooth('VEC3', 'viewNormal')
    interface.smooth('FLOAT', 'studioShade')
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('MAT4', 'projectionView')
    info.push_constant('MAT3', 'viewRotation')
    info.push_constant('VEC4', 'surfaceStyle')
    info.sampler(0, 'FLOAT_2D', 'matcap')
    info.vertex_in(0, 'VEC3', 'pos')
    info.vertex_in(1, 'VEC3', 'normal')
    info.vertex_out(interface)
    info.fragment_out(0, 'VEC4', 'outColor')
    info.vertex_source('''
        void main() {
            gl_Position = projectionView * vec4(pos, 1.0);
            viewNormal = viewRotation * normal;
            studioShade = .21 + .46 * max(0.0, dot(normal, normalize(vec3(.35,-.55,.76))));
        }
    ''')
    info.fragment_source('''
        void main() {
            vec2 uv = normalize(viewNormal).xy;
            vec3 rgb = vec3(studioShade);
            if (surfaceStyle.a > .5) {
                rgb = max(texture(matcap, uv * .495 + .5).rgb, vec3(0.0));
                rgb = mix(rgb * 12.92, 1.055 * pow(rgb, vec3(1.0/2.4)) - .055,
                          greaterThan(rgb, vec3(.0031308)));
            }
            outColor = vec4(rgb * surfaceStyle.rgb, 1.0);
        }
    ''')
    return gpu.shader.create_from_info(info)


def matcap_texture(path, specular):
    import OpenImageIO as oiio
    import numpy as np
    image = oiio.ImageInput.open(path)
    if not image:
        raise ValueError('Cannot read MatCap')
    try:
        spec = image.spec()
        channels = list(spec.channelnames)
        pixels = image.read_image(format=oiio.FLOAT)
        diffuse = ['diffuse.' + c for c in 'RGB']
        names = diffuse if all(c in channels for c in diffuse) else list('RGB')
        rgba = np.ones((spec.height, spec.width, 4), dtype=np.float32)
        rgba[:, :, :3] = pixels[::-1, :, [channels.index(c) for c in names]]
        highlights = ['specular.' + c for c in 'RGB']
        if specular and all(c in channels for c in highlights):
            rgba[:, :, :3] += pixels[::-1, :, [channels.index(c) for c in highlights]]
        data = gpu.types.Buffer('FLOAT', rgba.size, rgba.ravel())
        return gpu.types.GPUTexture((spec.width, spec.height), format='RGBA16F', data=data)
    finally:
        image.close()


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
    profile_mode: EnumProperty(name='Profile Mode', items=[
        ('STAGE','Per Stage','Shape each stage independently'),
        ('CAGE','Span Cage','Use the stage boundaries as one continuous profile')], default='STAGE')
    cage_smooth: FloatProperty(name='Cage Smoothing', min=0, max=1, default=1)
    cage_spacing: FloatProperty(name='Segment Spacing', min=-2, max=2)
    cage_center: FloatProperty(name='Center Bias', min=-2, max=2)
    cage_bias: FloatProperty(name='Smoothing Bias', min=-1, max=1)
    cage_segments: IntProperty(name='Segments per Stage', min=1, max=MAX_SEGMENTS, default=1)
    cage_twist: FloatProperty(name='Span Twist', subtype='ANGLE', description='Total rotation from the span base to its cap')

    def inset_options(self):
        return tuple(getattr(self, name) for name in InsetOptions.__annotations__)

    def has_shape(self):
        return bool(self.inset or self.shift or self.twist or (self.segments > 1 and self.profile))

    def set_options(self, values):
        if len(values) == 19:  # Active stage history recorded before Span Cage.
            values = (*values, 'STAGE', 1., 0., 0., 0., 1)
        if len(values) == 25:
            values = (*values, 0.)
        for name, value in zip(InsetOptions.__annotations__, values):
            setattr(self, name, value)

    def in_cage(self):
        return bool(self.join_bands and self.profile_mode == 'CAGE')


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
    even, relative, boundary, rail, interpolate, material, profile, twist = options[:8]
    if not (inset or shift or twist or (segments > 1 and profile)):
        return []
    profile_bias, segment_bias = options[8:10] or (0, 0)
    mirrored_bias = options[17] if len(options)>17 else 0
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
    if len(options) >= 25 and options[19] == 'CAGE' and options[10]:
        counts = list(reversed([int(n) for n in options[10].split(',')])) + [segments]
        shaped = smooth_span(caps, walls, counts, *options[20:24],
                             twist=options[25] if len(options)>25 else 0.,
                             resets=options[26] if len(options)>26 else None)
        if cage_status is not None and not shaped:
            cage_status.append('Span Cage needs continuous quad walls')
        bm.normal_update()
    return walls


def resolved_stages(states):
    """Resolve selection edits before replay, leaving the original stage history undoable."""
    fields = {'S':6, 'T':7, 'F':8, 'G':9, 'L':9, 'C':17}
    options = [list(s[4]) + [0] * max(0, 19-len(s[4])) for s in states]
    counts = [s[2] for s in states]
    # A later Per Stage edit can cover part of an earlier Span Cage.
    # Resolve both kinds of segment edits in the order they were made.
    for i,opt in enumerate(options):
        for depth, count in enumerate(opt[16].split(),1):
            if depth <= i:
                counts[i-depth] = int(count)
        if opt[10] and len(opt) >= 25 and opt[19] == 'CAGE':
            depth = len(opt[10].split(','))
            start = max(0, i-depth)
            counts[start:i+1] = [opt[24]]*(i-start+1)
    for i,opt in enumerate(options):
        if opt[10]:
            depth = len(opt[10].split(','))
            opt[10] = ','.join(str(n) for n in reversed(counts[max(0,i-depth):i]))
    for i, opt in enumerate(options):
        for entry in opt[15].split():
            key, depth = entry.split(':')
            start = max(0, i-int(depth))
            for j in range(start, i):
                previous = options[j]
                previous[fields[key]] = 0
                if key == 'G':  # Legacy combined spacing reset.
                    previous[17] = 0
                if len(previous) >= 25 and previous[19] == 'CAGE' and previous[10]:
                    if len(previous) == 25:
                        previous.append(0.)  # Pre-twist cage history.
                    if len(previous) == 26:
                        previous.append({})  # Replay-only stage cutoffs.
                    cage_start = max(0, j-len(previous[10].split(',')))
                    cutoff = max(0, start-cage_start)
                    for token in ('L','C') if key == 'G' else (key,):
                        masks = previous[26]
                        masks[token] = min(cutoff, masks.get(token, cutoff))
        if opt[10]:
            start = max(0,i-opt[10].count(',')-1)
            total = sum(counts[start:i+1])
            for j in range(start,i+1):
                options[j][6] += opt[12]
                options[j][8] = max(-1,min(1,options[j][8]+opt[13]))
                options[j][17] = max(-2,min(2,options[j][17]+opt[11]))
                options[j][9] = max(-2,min(2,options[j][9]+opt[18]))
                options[j][7] += opt[14]*counts[j]/total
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


class MODESTBEVEL_OT_polygon_bevel(BevelViewport, InsetOptions, bpy.types.Operator):
    bl_idname = 'mesh.modestbevel_polygon_bevel'
    bl_label = 'Modo Polygon Bevel'
    bl_description = 'Adjust signed inset and extrusion on selected faces'
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}
    supports_polygon_directions = True

    inset: FloatProperty(name='Inset', subtype='DISTANCE', unit='LENGTH')
    shift: FloatProperty(name='Shift', subtype='DISTANCE', unit='LENGTH')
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
        self.mesh_key = self.mesh.as_pointer()
        if self.mesh_key in _sessions:
            self.report({'INFO'}, 'A Polygon Bevel is already active on this mesh')
            return {'CANCELLED'}
        self.drag = None
        self.drag_handles = {}
        self.adjustment = AdjustmentGesture()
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
        self.segments = 1
        self.profile = self.twist = 0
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
        self.stage_batches = []
        self.replay_prefix = ReplayPrefix()
        self.set_anchor(bm, caps)
        read_shortcuts(self, preferences(context))
        self.axis = ('Auto' if preferences(context).polygon_bevel_direction_lock
                     and preferences(context).polygon_bevel_drag_direction=='MODO' else None)
        if self.axis:
            self.begin_drag(context, event)
        self.base = bm.copy()
        self.original = self.base.copy()
        self.shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        self.surface_shader = gpu.shader.from_builtin('FLAT_COLOR')
        self.selection_shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        self.preview_shader = make_preview_shader()
        self.matcap_key = self.matcap = None
        self.handler = bpy.types.SpaceView3D.draw_handler_add(
            self.draw_wire, (), 'WINDOW', 'POST_VIEW')
        self.handle_handler = bpy.types.SpaceView3D.draw_handler_add(
            self.draw_handles, (), 'WINDOW', 'POST_PIXEL')
        _sessions[self.mesh_key] = self
        self.header()
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def header(self):
        prefix = f"{self.action_hint}   |   " if self.action_hint else ""
        if self.adjustment.latched and getattr(self, 'held_adjustment', None):
            prop = self.adjusted_property(self.held_adjustment[0])
            prefix = f'{self.properties.bl_rna.properties[prop].name} · Move mouse · LMB confirms   |   ' + prefix
        level = control_level(bpy.context)
        if self.stage_selection.active:
            count = len(self.previous_stages)+1
            first,last = self.stage_selection.bounds(count)
            active = count-self.stage_selection.cursor
            mode = 'All Stages' if self.chain_started is not None else 'Span Cage' if self.walk_cage else 'Per Stage'
            self.area.header_text_set(
                f'{prefix}Stage {active}/{count} · Selected {first+1}–{last+1} · {mode}   '
                f'↑/↓ Walk · Shift-↑/↓ Extend   Shaping keys edit selection · RMB Segments   '
                f'{self.action_keys["profile_mode"]}: Profile Mode   B/Enter Apply · Esc Cancel')
            self.area.tag_redraw()
            return
        if level == 'BASIC' or (self.in_cage() and level != 'PRO'):
            scope = 'Span Cage active · Pro' if self.in_cage() else 'Span active · Standard' if self.join_bands else ''
            drag = 'Follow Gizmo' if preferences(bpy.context).polygon_bevel_drag_direction=='GIZMO' else 'Modo Behavior · Drag X/Y'
            self.area.header_text_set(f'{prefix}Polygon Bevel   Inset {self.inset:.4g}   Shift {self.shift:.4g}   Segments {self.segments}   {drag}   RMB drag: Segments   R: Repeat   {scope}')
            self.area.tag_redraw()
            return
        if self.chain_started is not None and not self.join_bands:
            prefix = f'All Stages · {len(self.previous_stages)+1}   |   ' + prefix
        if self.in_cage():
            self.area.header_text_set(
                f'{prefix}Span Cage · {2+self.join_bands.count(",")} stages   '
                f'{self.action_keys["profile"]} Smooth {self.cage_smooth:.2f}   '
                f'{self.action_keys["segment_bias"]} Spacing {self.cage_spacing:.2f}   '
                f'{self.action_keys["mirrored_bias"]} Center {self.cage_center:.2f}   '
                f'{self.action_keys["profile_bias"]} Bias {self.cage_bias:.2f}   '
                f'{self.action_keys["twist"]} Twist {degrees(self.cage_twist):.1f}°   {self.action_keys["profile_mode"]}: Per Stage   '
                f'RMB: {self.cage_segments} segment(s) per stage')
            self.area.tag_redraw()
            return
        if self.join_bands:
            self.area.header_text_set(
                f'{prefix}Span · {1+len(self.join_bands.split(","))} stages   ↑/↓   ' + (f'{self.action_keys["profile_mode"]}: Span Cage   ' if level == 'PRO' else '') + f'{self.action_keys["segment_bias"]} Spacing {self.span_segment_bias:.2f}   {self.action_keys["mirrored_bias"]} Center Bias {self.span_bias:.2f}'
                f'   {self.action_keys["profile"]} Profile {self.span_profile:.4g}   {self.action_keys["profile_bias"]} Bias {self.span_profile_bias:.2f}   {self.action_keys["twist"]} Twist {degrees(self.span_twist):.1f}°   RMB Drag: Slices   Double-RMB: Reset')
            self.area.tag_redraw()
            return
        mode = 'Individual' if self.individual else 'Region'
        axis = getattr(self, 'axis', None)
        gesture = f'{axis} axis | Click switches axis' if axis else 'Drag X/Y | Inset / Shift   MMB: Navigate'
        if preferences(bpy.context).polygon_bevel_drag_direction=='GIZMO':
            gesture = 'Follow Gizmo | Drag along a handle direction   MMB: Navigate'
        self.area.header_text_set(
            f'{prefix}Polygon Bevel  |  Inset {self.inset:.5g}   Shift {self.shift:.5g}  (local units)  |  {mode}'
            f'  |  Segments {self.segments} (RMB drag)   {self.action_keys["profile"]}: Profile {self.profile:.4g}   {self.action_keys["twist"]}: Twist {degrees(self.twist):.1f}°   {self.action_keys["profile_bias"]}: Profile Bias {self.profile_bias:.2f}   {self.action_keys["segment_bias"]}: Spacing {self.segment_bias:.2f}   {self.action_keys["mirrored_bias"]}: Center Bias {self.mirrored_bias:.2f}   Hold to adjust / double-tap to reset   {gesture}   X/Y Type   I Individual   Shift-click Next   R Repeat   Ctrl-Z Undo   B/RMB/Enter Apply   Esc Cancel'
            f'   {self.snap_modifier.title()}: Snap during drag')
        self.area.tag_redraw()

    def set_anchor(self, bm, caps):
        face = bm.faces.active if bm.faces.active in caps else caps[0]
        self.center = face.calc_center_median()
        self.normal = face.normal.copy()
        self.tangent = (face.verts[0].co - self.center).normalized()
        bm.faces.index_update()
        self.anchor_index = face.index
        self.handle_center = self.center.copy()

    def readout_property(self):
        if self.chain_gesture and self.chain_gesture['moved']:
            return self.chain_gesture['prop']
        held = getattr(self, 'held_adjustment', None)
        if held and self.adjustment.moved:
            return self.adjusted_property(held[0])
        if self.segment_drag and self.segment_moved:
            return 'cage_segments' if self.in_cage() else 'segments'
        if self.drag:
            if self.handle_drag:
                return 'inset' if self.handle_drag[0] == 'inset' else 'shift'
            return {'Inset':'inset','Shift':'shift'}.get(self.axis or self.stroke_axis)

    def refresh_shape(self):
        self.has_value = self.has_shape()
        if self.has_value or (self.all_stages_preview() and self.previous_stages):
            self.preview()
        else:
            self.batch = None
            self.handle_center = self.center.copy()
            self.idle_surface()
            self.header()

    def all_stages_preview(self):
        return self.stage_selection.active or self.chain_started is not None or bool(self.numeric_entry and self.numeric_entry['chain'])

    def preview(self):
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
            bm, caps, prior = self.replay_prefix.copy(self.original, stages[:prefix_count], selected, bevel)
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
                    stage_walls = bevel(bm,caps,inset,shift,individual,segments,options)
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
            self.span_outline = batch_for_shader(self.shader, 'LINES', {'pos': span_points}) if span_points else None
            bm.faces.ensure_lookup_table()
            if all_rings:
                self.set_anchor(bm, caps)
            anchor = (bm.faces.active if bm.faces.active in caps else caps[0]) if replay else bm.faces[self.anchor_index]
            cage_status = []
            if walking and active_index == len(self.previous_stages):
                active_points.extend(self.outline_points(caps, self.individual))
            walls = bevel(bm, caps, self.inset, self.shift, self.individual, current[2], current[4], cage_status)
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
            points = [self.obj.matrix_world @ v.co for edge in edges for v in edge.verts]
            self.batch = batch_for_shader(self.shader, 'LINES', {'pos': points}) if points else None
            if replay:
                self.surface = self.surface_batch(bm, caps, walls)
            else:
                self.expanded_walls = None
                self.surface = self.surface_batch(bm, caps + walls)
            self.cap_outline = self.outline_batch(caps)
            if walking and scope[1] == len(self.previous_stages):
                span_points.extend(self.outline_points(caps, self.individual))
                self.span_outline = batch_for_shader(self.shader, 'LINES', {'pos': span_points})
            if walking and active_index == len(self.previous_stages):
                active_points.extend(self.outline_points(caps, self.individual))
            self.active_stage_outline = batch_for_shader(self.shader, 'LINES', {'pos': active_points}) if active_points else None
            self.span_surface = self.selection_face_batch(bm, span_faces - active_faces)
            self.active_stage_surface = self.selection_face_batch(bm, active_faces)
            if active_anchor:
                self.center, self.normal, self.tangent = active_anchor
                self.handle_center = self.center.copy()
        finally:
            bm.free()
        self.mask_source()
        self.header()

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
        return [self.obj.matrix_world @ v.co for e in edges
                if individual or sum(f in cap_set for f in e.link_faces) == 1 for v in e.verts]

    def surface_batch(self, bm, faces, walls=None):
        # Keep replay walls drawable separately when the next stage starts.
        surface = {'pos': [], 'normal': []}
        wall_surface = {'pos': [], 'normal': []}
        targets = dict.fromkeys(faces, surface)
        if walls is not None:
            targets.update(dict.fromkeys(walls, wall_surface))
        matrix = self.obj.matrix_world
        normal_matrix = matrix.to_3x3().inverted_safe().transposed()
        for triangle in surface_triangles(bm, targets):
            face = triangle[0].face
            target = targets[face]
            n = (normal_matrix @ face.normal).normalized()
            for loop in triangle:
                target['pos'].append(matrix @ loop.vert.co)
                target['normal'].append((normal_matrix @ loop.vert.normal).normalized() if face.smooth else n)
        if walls is not None:
            self.expanded_walls = batch_for_shader(self.preview_shader, 'TRIS', wall_surface) if wall_surface['pos'] else None
        if surface['pos']:
            return batch_for_shader(self.preview_shader, 'TRIS', surface)

    def bind_surface(self, context):
        shading = context.space_data.shading
        key = ((shading.studio_light, shading.show_specular_highlight)
               if shading.type == 'SOLID' and shading.light == 'MATCAP' and preferences(context).polygon_bevel_use_matcap else None)
        if self.matcap_key != key:
            self.matcap_key, self.matcap = key, None
            if key:
                light = next((s for s in context.preferences.studio_lights
                              if s.type == 'MATCAP' and s.name == key[0]), None)
                if light:
                    try:
                        self.matcap = matcap_texture(light.path, key[1])
                    except (ImportError, RuntimeError, ValueError, TypeError) as exc:
                        print('Modest: MatCap unavailable:', exc)
        shader = self.preview_shader
        shader.bind()
        shader.uniform_float('projectionView', context.region_data.perspective_matrix)
        shader.uniform_float('viewRotation', context.region_data.view_matrix.to_3x3())
        prefs = preferences(context)
        shader.uniform_float('surfaceStyle', (*[c*prefs.polygon_bevel_surface_brightness for c in prefs.polygon_bevel_surface_tint], float(self.matcap is not None)))
        if self.matcap is not None:
            shader.uniform_sampler('matcap', self.matcap)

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
        self.span_surface = self.active_stage_surface = None
        self.active_stage_outline = None
        self.expanded_walls = None
        self.span_outline = None
        self.surface = None
        self.cap_outline = None
        if self.previous_stages:
            caps = selected(self.base)
            self.surface = self.surface_batch(self.base, caps)
            self.cap_outline = self.outline_batch(caps)
            self.mask_source()
        else:
            self.unmask_source()

    def draw_wire(self):
        if bpy.context.region != self.region:
            return
        depth = gpu.state.depth_test_get()
        mask = gpu.state.depth_mask_get()
        blend = gpu.state.blend_get()
        try:
            gpu.state.depth_test_set('LESS_EQUAL')
            gpu.state.depth_mask_set(True)
            self.bind_surface(bpy.context)
            full_preview = self.all_stages_preview() or (self.has_value and (
                self.join_bands or self.stage_resets or self.slice_counts))
            batches = [] if full_preview else self.visible_stages()
            for wire, surface, full in batches:
                if surface:
                    surface.draw(self.preview_shader)
            if full_preview and self.expanded_walls:
                self.expanded_walls.draw(self.preview_shader)
            if self.surface:
                self.surface.draw(self.preview_shader)
            gpu.state.depth_mask_set(False)
            prefs = preferences(bpy.context)
            if self.stage_selection.active:
                gpu.state.blend_set('ALPHA')
                self.selection_shader.bind()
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
            self.shader.bind()
            width = (bpy.context.preferences.system.ui_line_width if prefs.polygon_bevel_use_blender_width
                     else prefs.polygon_bevel_line_width)
            self.shader.uniform_float('viewportSize', gpu.state.viewport_get()[2:])
            self.shader.uniform_float('lineWidth', width)
            gpu.state.blend_set('ALPHA')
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
        self.clear_apply_timer()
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
        self.matcap = None
        self.readout_quad = self.readout_shader = None
        self.span_outline = None
        self.active_stage_outline = None
        self.span_surface = self.active_stage_surface = None
        self.cap_outline = None
        self.batch = None
        self.stage_batches.clear()
        self.expanded_walls = None
        try:
            self.area.header_text_set(None)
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
        if self.numeric_entry:
            bevel_numbers.close(self, False)
        self.clear_apply_timer()
        self.end_chain_gesture()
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
        self.header()

    def modal(self, context, event):
        try:
            routed = route_interface(self, context, event)
            if routed is not None:
                return routed
            hidden = gizmo_hidden(self)
            result = self.handle(context, event)
            if self.base is not None and not event.type.startswith('TIMER'):
                if hidden != gizmo_hidden(self):
                    self.region.tag_redraw()
                bevel_numbers.observe(self)
                bevel_readout.update(self, context, event)
            return result
        except Exception as exc:
            self.cleanup()
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}

    def settings(self):
        return self.inset, self.shift, self.segments, self.individual, self.inset_options(), self.has_value

    def numeric_begin(self, prop, chain):
        selection = self.walking_scope()
        self.clear_apply_timer()
        if self.chain_started is not None:
            self.end_chain_gesture()
            self.chain_adjustment.cancel()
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
        return dict(selection=selection, state=self.settings(), prefix=prefix, states=states,
                    effective=resolved_stages(states), counts=self.selected_counts(),
                    mouse_strokes=list(getattr(self,'mouse_strokes',[])))

    def numeric_allowed(self, context, prop, chain):
        level = control_level(context)
        if chain and self.walking_scope():
            return level == 'PRO' if self.walk_cage else level != 'BASIC'
        if chain or (self.in_cage() and prop not in {'inset','shift'}):
            return level == 'PRO'
        if prop in {'inset','shift'}:
            return True
        return level != 'BASIC' or (prop == 'segments' and not self.join_bands)

    def numeric_apply(self, entry, value):
        prop = entry['prop']
        snapshot = entry['snapshot']
        if entry['chain']:
            if snapshot.get('selection'):
                owner = snapshot['selection'][1] if prop.startswith('cage_') else len(snapshot['states'])-1-self.stage_selection.cursor
                state = snapshot['effective'][owner]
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

    def checkpoint(self):
        state = self.settings()
        before = self.history[self.history_pos]
        prefix = tuple(self.previous_stages)
        if state != before or any(a is not b for a,b in zip(getattr(before,'prefix',prefix),prefix)):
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
            walls.update(bevel(self.base, caps, inset, shift, individual, segments, options))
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
            coords = [self.obj.matrix_world @ v.co for edge in edges for v in edge.verts]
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
                bevel(self.base,caps,inset,shift,individual,segments,opts)
            options = stages[-1][4]
            segments = stages[-1][2]
        else:
            caps = selected(self.base)
        walls = bevel(self.base, caps, self.inset, self.shift, self.individual, segments, options or self.inset_options())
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
        if prefix is not None and any(a is not b for a,b in zip(prefix,self.previous_stages)):
            self.previous_stages = list(prefix)
            self.rebuild_chain_base()
        self.restore_settings(state)
        self.stage_selection.clamp(len(self.previous_stages)+1)
        self.sync_walk_mode()
        self.drag = self.handle_drag = self.segment_drag = None
        # A selected earlier stage still needs a complete replay when the
        # newest stage is empty. Use the same rule as an ordinary adjustment.
        self.refresh_shape()

    def finish(self, context, accept):
        self.unmask_source()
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
            return self.execute(context)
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
                                         event.shift, len(self.previous_stages)+1):
            self.action_hint = 'At the first stage' if event.type=='UP_ARROW' else 'At the newest stage'
        self.sync_walk_mode()
        self.numeric_target = None
        self.rebuild_chain_base()
        self.refresh_shape()

    def sync_walk_mode(self):
        scope = self.walking_scope()
        states = [history[-1] for history in self.previous_stages]+[self.settings()]
        self.walk_cage = bool(scope and scope[0] != scope[1] and states[scope[1]][4][19]=='CAGE'
                              and len(states[scope[1]][4][10].split(','))==scope[1]-scope[0])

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
        options[10] = ','.join(str(s[2]) for s in reversed(snapshot['effective'][first:last]))
        options[19] = 'CAGE' if self.walk_cage else 'STAGE'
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
        if (current[4][19]=='CAGE') != self.walk_cage:
            self.toggle_walk_cage()
        for name,index in (('inset',0),('shift',1),('segments',2)):
            if previous[index] != current[index]:
                self.change_chain(self.selection_snapshot(), name, current[index]-previous[index])
        names = ('cage_smooth','cage_twist','cage_bias','cage_spacing','cage_center','cage_segments') if self.walk_cage else tuple(SPAN_PROPERTIES)
        for name in names:
            index = tuple(InsetOptions.__annotations__).index(name)
            if previous[4][index] != current[4][index]:
                self.change_chain(self.selection_snapshot(), name, current[4][index]-previous[4][index])
        native = {name:current[4][i] for i,name in enumerate(InsetOptions.__annotations__) if i<6 and previous[4][i]!=current[4][i]}
        self.change_walk_options(individual=current[3] if previous[3]!=current[3] else None, options=native)
        self.refresh_shape()
        return True

    def toggle_walk_cage(self):
        first,last = self.stage_selection.bounds(len(self.previous_stages)+1)
        if first == last:
            self.action_hint = 'Shift-arrow to select more than one stage for Span Cage'
            self.header()
            return
        self.checkpoint()
        snapshot = self.selection_snapshot()
        state = list(snapshot['states'][last])
        options = list(state[4])
        self.walk_cage = not self.walk_cage
        options[19] = 'CAGE' if self.walk_cage else 'STAGE'
        options[10] = ','.join(str(s[2]) for s in reversed(snapshot['effective'][first:last])) if self.walk_cage else ''
        state[4] = tuple(options)
        self.store_selection_state(last, tuple(state))
        self.refresh_shape()
        self.checkpoint()

    def change_chain(self, gesture, prop, delta, reset=False):
        # Work from the gesture baseline so reversing a drag also reverses clamping.
        if not delta and not reset:
            self.previous_stages = list(gesture['prefix'])
            self.restore_settings(gesture['states'][-1])
            self.refresh_shape()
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
                value = default if reset else options[index] + delta
                field = self.properties.bl_rna.properties[prop]
                opts[index] = max(field.hard_min, min(field.hard_max, value))
                opts[10] = ','.join(str(state[2]) for state in reversed(gesture['effective'][scope[0]:scope[1]]))
                opts[19] = 'CAGE'
            elif prop in {'shift','inset'}:
                original = inset if prop == 'inset' else shift
                value = 0 if reset else original + delta
                if prop == 'inset':
                    inset = value
                else:
                    shift = value
            elif prop == 'segments':
                segments = 1 if reset else max(1, min(MAX_SEGMENTS, effective[2] + delta))
                opts[16] = ''
                if opts[19] == 'CAGE':
                    opts[24] = segments
            else:
                index = {'profile':6, 'twist':7, 'profile_bias':8, 'segment_bias':9, 'mirrored_bias':17}[prop]
                limits = {'profile_bias':1, 'segment_bias':2, 'mirrored_bias':2}
                value = 0 if reset else effective[4][index] + delta
                if prop in limits:
                    value = max(-limits[prop], min(limits[prop], value))
                opts[index] = value
                span_index = {'profile':12,'twist':14,'profile_bias':13,'segment_bias':18,'mirrored_bias':11}[prop]
                opts[span_index] = 0
                token = RESET_TOKENS[prop]
                opts[15] = ' '.join(s for s in opts[15].split() if s.split(':')[0] != token)
                if reset and opts[19] == 'CAGE':
                    opts[{'profile':20,'twist':25,'profile_bias':23,'segment_bias':21,'mirrored_bias':22}[prop]] = 0
            state = (inset, shift, segments, individual, tuple(opts),
                     bool(inset or shift or opts[7] or (segments > 1 and opts[6])))
            if i < len(gesture['prefix']):
                history = gesture['prefix'][i]
                updated.append([*history, StageCheckpoint(state, tuple(updated))])
            else:
                self.previous_stages = updated
                self.inset, self.shift, self.segments = state[:3]
                self.set_options(opts)
        self.refresh_shape()

    def end_chain_gesture(self):
        if self.chain_gesture and self.chain_gesture['moved']:
            self.checkpoint()
        self.chain_gesture = None

    def chain_input(self, context, event):
        walking = self.stage_selection.active and self.chain_started is None
        key, press = event.type, event.value == 'PRESS'
        now = monotonic()
        interval = context.preferences.inputs.mouse_double_click_time / 1000
        if key == self.action_keys['all_stages'] and press and self.chain_started is None:
            if event.ctrl or event.shift or event.alt or event.oskey or self.join_bands:
                return None
            self.checkpoint()
            self.chain_started, self.chain_used = now, False
            self.chain_initial_prefix = tuple(self.previous_stages)
            self.chain_tap = None
            self.chain_adjustment.cancel()
            self.adjustment.cancel()
            self.drag_counts = []
            self.drag = self.segment_drag = self.handle_drag = self.held_adjustment = None
            self.refresh_shape()
            return {'RUNNING_MODAL'}
        if self.chain_started is None and not walking:
            return None
        if not walking and key == self.action_keys['all_stages'] and event.value == 'RELEASE':
            tap = key == self.action_keys['all_stages'] and not self.chain_used and now-self.chain_started <= interval
            self.end_chain_gesture()
            self.chain_adjustment.cancel()
            self.chain_started = None
            if any(a is not b for a,b in zip(self.previous_stages,self.chain_initial_prefix)):
                self.rebuild_chain_base()
            self.chain_initial_prefix = ()
            self.refresh_shape()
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
        if not g and ((event.alt and key in {'LEFTMOUSE','RIGHTMOUSE','MOUSEMOVE'}) or
                      key in {'MIDDLEMOUSE','WHEELUPMOUSE','WHEELDOWNMOUSE'}):
            self.chain_used = True
            return {'PASS_THROUGH'}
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
                delta = dx*(radians(.5) if prop in {'twist','cage_twist'} else 1/150)/g['scale']
            if prop not in {'segments','cage_segments'} and snap_state(self.snap_modifier,event)[1]:
                delta = snapped(context,prop,delta)
            if delta != g['delta']:
                g['delta'], g['moved'] = delta, True
                if walking and control_level(context)=='BASIC':
                    return {'RUNNING_MODAL'}
                self.change_chain(g, prop, delta)
            return {'RUNNING_MODAL'}
        prop = self.key_actions.get(key)
        if not g and (press or event.value=='DOUBLE_CLICK') and (
                key in {'LEFTMOUSE','RIGHTMOUSE'} or prop in SPAN_PROPERTIES):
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

    def handle(self, context, event):
        if (self.base is None or not self.poll(context) or context.edit_object != self.obj or
                context.edit_object.data != self.mesh or context.area != self.area):
            self.cleanup()
            return {'CANCELLED'}
        key = event.type
        press = event.value == 'PRESS'
        numeric = bevel_numbers.handle(self, context, event)
        if numeric is not None:
            return numeric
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
        axis = getattr(self, 'axis', None)
        if axis and preferences(context).polygon_bevel_drag_direction=='GIZMO':
            self.axis = axis = None
            self.drag = self.handle_drag = None
            self.await_axis_press = True
        if self.popup_open:
            return {'RUNNING_MODAL'}
        if key == 'MIDDLEMOUSE':
            self.clear_apply_timer()
            self.end_chain_gesture()
            self.chain_adjustment.cancel()
            self.chain_tap = None
            if self.chain_started is not None:
                self.chain_used = True
            self.checkpoint()
            self.drag = self.segment_drag = self.handle_drag = self.held_adjustment = None
            self.adjustment.cancel()
            self.last_click = None
            self.await_axis_press = True
            self.header()
            return {'PASS_THROUGH'}
        level = control_level(context)
        if key == 'WINDOW_DEACTIVATE':
            self.pause_interaction(context)
            return {'RUNNING_MODAL'}
        if level != 'BASIC' and press and key in {'UP_ARROW','DOWN_ARROW'} and not event.is_repeat:
            self.walk_stages(event)
            return {'RUNNING_MODAL'}
        if self.stage_selection.active and press and not event.is_repeat and key == self.action_keys['profile_mode'] and not (event.ctrl or event.alt or event.shift or event.oskey):
            if level == 'PRO':
                self.toggle_walk_cage()
            return {'RUNNING_MODAL'}
        if self.stage_selection.active and level=='BASIC' and key in self.key_actions:
            return {'RUNNING_MODAL'}
        if self.stage_selection.active and press and key in {'X','Y'} and not (event.ctrl or event.alt or event.oskey):
            bevel_numbers.begin(self, context, 'inset' if key=='X' else 'shift', chain=True)
            return {'RUNNING_MODAL'}
        if self.stage_selection.active and press and key == 'I':
            self.checkpoint()
            view = self.selection_view()
            self.change_walk_options(individual=not view[3])
            self.refresh_shape()
            self.checkpoint()
            return {'RUNNING_MODAL'}
        if ((level == 'PRO' and key == self.action_keys['all_stages']) or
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
                    self.refresh_shape()
                return {'RUNNING_MODAL'}
            elif outcome == 'WAIT':
                return {'RUNNING_MODAL'}
        if press and key not in self.key_actions:
            self.adjustment.forget_tap()
        if level == 'PRO' and key == self.action_keys['profile_mode'] and not (event.ctrl or event.alt or event.shift or event.oskey):
            if press and not event.is_repeat:
                self.checkpoint()
                self.drag = self.segment_drag = self.handle_drag = None
                if self.join_bands:
                    self.profile_mode = 'STAGE' if self.in_cage() else 'CAGE'
                    self.refresh_shape()
                    self.checkpoint()
                else:
                    self.action_hint = 'Press ↑ to include another stage'
                    self.header()
            return {'RUNNING_MODAL'}
        if level != 'BASIC' and (not self.in_cage() or level == 'PRO') and press and key in self.key_actions and self.key_actions[key] != 'profile_mode' and not (event.ctrl or event.alt or event.oskey):
            self.checkpoint()
            self.drag = self.segment_drag = self.handle_drag = None
            now = monotonic()
            prop = self.adjusted_property(key)
            if self.adjustment.begin(event, now, context.preferences.inputs.mouse_double_click_time / 1000):
                setattr(self, prop, 0)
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
            elif action != 'twist' and all(s[2] < 2 for s in states):
                self.action_hint = 'Add segments with RMB drag to see this adjustment'
            elif action == 'mirrored_bias' and all(s[2] < 2 or (s[2] == 2 and not s[4][9]) for s in states):
                self.action_hint = 'Middle ring is centered - add a segment or adjust Segment Spacing'
            elif action == 'profile_bias' and all(not s[4][6] for s in states):
                self.action_hint = 'Add Profile Amount to see Profile Bias'
            elif action in {'segment_bias','mirrored_bias'} and all(not s[-1] for s in states):
                self.action_hint = 'Adjust inset or extrusion to see ring spacing'
            if self.action_hint:
                self.header()
            if action == 'twist':
                scale = radians(.5) / context.preferences.system.ui_scale
            elif self.in_cage() or action in {'segment_bias','mirrored_bias'} or (self.join_bands and action == 'profile_bias'):
                scale = 1 / (150 * context.preferences.system.ui_scale)
            elif self.key_actions[key] == 'profile':
                scale = self.local_units_per_pixel(context) if self.join_bands or self.segments > 1 else 0
            else:
                scale = 1 / (150 * context.preferences.system.ui_scale) if self.segments > 1 else 0
            self.held_adjustment = (key, getattr(self, prop), scale)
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
        if key == 'Z' and event.ctrl and not event.alt:
            if press:
                self.step_history(context, event.shift)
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
                if (self.in_cage() and level!='PRO') or (self.join_bands and level=='BASIC'):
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
                        self.refresh_shape()
                elif count != getattr(self,prop):
                    setattr(self,prop,count)
                    self.refresh_shape()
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
        if press and key in {'X', 'Y'} and not (event.ctrl or event.alt or event.oskey):
            bevel_numbers.begin(self, context, 'inset' if key == 'X' else 'shift')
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
        fresh = key == 'LEFTMOUSE' and event.shift and not event.alt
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
                self.history = [(0.0, 0.0, 1, self.individual, self.inset_options(), False)]
                self.history_pos = 0
            self.drag = None
            self.handle_drag = None
            if fresh:
                self.inset = self.shift = 0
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
            frame = bound_command(context,event,'3D View',{'view3d.view_all','view3d.view_selected'})
            if frame:
                self.drag = self.handle_drag = None
                self.checkpoint()
                if self.masked:
                    self.frame_source(frame)
                    return {'RUNNING_MODAL'}
                return {'PASS_THROUGH'}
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
        if key in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE'} or (event.alt and not (self.drag and self.snap_modifier == 'ALT')):
            if axis:
                self.drag = None
            return {'PASS_THROUGH'}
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
                self.refresh_shape()
        return {'RUNNING_MODAL'}

    def adjusted_property(self,key):
        if self.in_cage():
            return CAGE_ACTIONS[self.key_actions[key]]
        if self.join_bands:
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


class MODESTBEVEL_OT_polygon_bevel_settings(InsetOptions, bpy.types.Operator):
    bl_idname = 'mesh.modestbevel_polygon_bevel_settings'
    bl_label = 'Modo Polygon Bevel'
    bl_options = {'INTERNAL'}

    inset: FloatProperty(name='Inset', subtype='DISTANCE', unit='LENGTH', precision=4)
    shift: FloatProperty(name='Shift', subtype='DISTANCE', unit='LENGTH', precision=4)
    segments: IntProperty(name='Segments', default=1, min=1, max=MAX_SEGMENTS)
    individual: BoolProperty(name='Individual Faces')

    def check(self, context):
        session = getattr(self, 'session', None)
        if session is None or _sessions.get(self.mesh_key) is not session:
            return False
        self.wall_material = min(self.wall_material, len(session.obj.material_slots)-1)
        state = (self.inset, self.shift, self.segments, self.individual, self.inset_options(),
                 self.has_shape())
        if session.stage_selection.active:
            changed = session.apply_walk_popup(self.walk_previous, state)
            self.walk_previous = state
            return changed
        if session.settings() == state:
            return False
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
        session.popup_open = True
        return context.window_manager.invoke_popup(self, width=330)

    def draw(self, context):
        self.layout.label(text='Modo Polygon Bevel')
        self.layout.prop(preferences(context),'polygon_bevel_drag_direction')
        col = self.layout.column()
        col.use_property_split = True
        level = control_level(context)
        if self.session.stage_selection.active:
            first,last = self.session.walking_scope()
            col.label(text=f'Selected stages {first+1}–{last+1}')
            col.label(text='Changes apply equally to selected stages')
            if first != last and level == 'PRO':
                col.prop(self,'profile_mode', expand=True)
            names = ('cage_segments','cage_smooth','cage_bias','cage_spacing','cage_center','cage_twist') if self.profile_mode=='CAGE' else ('segments','profile','profile_bias','segment_bias','mirrored_bias','twist')
            for name in ('inset','shift',*names,'individual'):
                col.prop(self,name)
            self.draw_inset_options(context)
            self.draw_view_preferences(context)
            draw_level(self.layout,context)
            return
        if self.join_bands and level != 'BASIC':
            col.label(text=f'Span: {1+len(self.join_bands.split(","))} stages')
            if level == 'PRO':
                col.prop(self,'profile_mode', expand=True)
            if self.in_cage() and level == 'PRO':
                for name in ('cage_smooth','cage_bias','cage_spacing','cage_center'):
                    col.prop(self,name,slider=True)
                col.prop(self,'cage_segments')
                col.prop(self,'cage_twist')
            elif not self.in_cage():
                col.prop(self,'span_profile')
                col.prop(self,'span_profile_bias',slider=True)
                col.prop(self,'span_segment_bias',slider=True)
                col.prop(self,'span_bias',slider=True)
                col.prop(self,'span_twist')
        for name in ('inset', 'shift', 'segments', 'individual'):
            if name != 'segments' or not self.in_cage():
                col.prop(self, name)
        if level != 'BASIC' and not self.join_bands:
            row = col.row()
            row.enabled = self.segments > 1
            row.prop(self, 'profile')
            for name in ('profile_bias', 'segment_bias', 'mirrored_bias'):
                row = col.row()
                row.enabled = name != 'profile_bias' or self.segments > 1
                row.prop(self, name, slider=True)
            if self.segments == 1:
                col.label(text='Add segments to see profile and spacing.')
            col.prop(self, 'twist')
        if level != 'BASIC':
            self.draw_inset_options(context)
        self.draw_view_preferences(context)
        hint = ''
        if self.in_cage() and level != 'PRO':
            hint = 'Span Cage active · Pro'
        elif level == 'BASIC':
            names = ('profile','twist','profile_bias','segment_bias','mirrored_bias','use_even_offset','use_relative_offset','use_edge_rail','use_interpolate','use_boundary','wall_material')
            fields = self.properties.bl_rna.properties
            active = [fields[n].name for n in names if getattr(self,n) != fields[n].default]
            if self.join_bands:
                active.insert(0,'Span')
            if active:
                hint = ', '.join(active) + ' · Standard'
        draw_level(self.layout,context,hint)

    def draw_inset_options(self, context):
        box = self.layout.box()
        box.label(text='Inset Options')
        box.prop(self, 'use_even_offset')
        box.prop(self, 'use_relative_offset')
        group = box.column()
        group.enabled = not self.individual
        group.prop(self, 'use_boundary')
        group.prop(self, 'use_edge_rail')
        box.prop(self, 'use_interpolate')
        if context.edit_object.material_slots:
            box.prop(self, 'wall_material')
            if 0 <= self.wall_material < len(context.edit_object.material_slots):
                box.label(text=context.edit_object.material_slots[self.wall_material].name or 'Empty slot')

    def draw_view_preferences(self, context):
        prefs = preferences(context)
        box = self.layout.box()
        box.label(text='Tool Preferences')
        box.prop(prefs, 'bevel_cursor_value')
        if prefs.bevel_controls == 'BASIC':
            return
        row = box.row()
        row.enabled = prefs.polygon_bevel_drag_direction=='MODO'
        row.prop(prefs, 'polygon_bevel_direction_lock', text='Direction Lock on Next B')
        box.prop(prefs, 'polygon_bevel_inset_sensitivity')
        box.prop(prefs, 'polygon_bevel_hidden_opacity')
        box.prop(prefs, 'polygon_bevel_span_color')
        box.prop(prefs, 'polygon_bevel_active_stage_color')
        box.prop(prefs, 'polygon_bevel_stage_face_opacity')
        box.prop(prefs, 'polygon_bevel_stage_face_hidden_opacity')
        box.prop(prefs, 'polygon_bevel_use_blender_width')
        row = box.row()
        row.enabled = not prefs.polygon_bevel_use_blender_width
        row.prop(prefs, 'polygon_bevel_line_width')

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

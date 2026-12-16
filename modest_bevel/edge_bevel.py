# SPDX-License-Identifier: GPL-3.0-or-later
"""Native Blender edge bevel entry point and defaults."""
import bmesh
import bpy
import gpu
from bpy.app.handlers import persistent
from mathutils import Vector
from .bevel_viewport import BevelViewport
from .bevel_gizmo_groups import state as gizmo_state
from .bevel_adjustment import AdjustmentGesture
from .bevel_ui import route_interface, update_capture, gesture_context
from .bevel_gestures import OperationSections, operation_section
from .bevel_bindings import translate, undo_requested
from . import bevel_readout, bevel_feedback, bevel_status
from . import bevel_numbers
from .bevel_gestures import read_shortcuts, snap_state, stroke_axis, segment_steps, snapped, bound_command, feature_enabled, property_enabled, gizmo_hidden
from time import monotonic
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty


_keymaps = []


def configure_shortcut(prefs, context):
    for km, item in _keymaps:
        km.keymap_items.remove(item)
    _keymaps.clear()
    config = context.window_manager.keyconfigs.addon
    if prefs.bevel_default_shortcut and config:
        km = config.keymaps.new(name='Mesh', space_type='EMPTY')
        item = km.keymap_items.new('mesh.modestbevel_bevel', 'B', 'PRESS')
        _keymaps.append((km, item))


class EdgeBevelDefaults:
    bevel_default_shortcut: BoolProperty(
        name='Register Default Bevel Shortcut', default=True, update=configure_shortcut,
        description='Add Modo Bevel to the Mesh keymap. Turn off when Keymapper owns the shortcut')
    edge_bevel: BoolProperty(name='Enable Modo Edge Bevel (Beta)', default=False)
    edge_bevel_width_mode: EnumProperty(name='Amount Mode', default='OFFSET', items=[
        ('OFFSET','Inset / Offset','Distance from the original edge'),
        ('WIDTH','Width','Width across the bevel strip'),
        ('DEPTH','Depth','Perpendicular distance to the bevel face'),
        ('PERCENT','Percent','Percentage of adjacent edge lengths'),
        ('ABSOLUTE','Absolute','Absolute distance along adjacent edges')])
    edge_bevel_segments: IntProperty(name='Segments',default=1,min=1,max=64)
    edge_bevel_end_cap: EnumProperty(name='End Cap', default='NATIVE', items=[
        ('NATIVE', 'Native', 'Keep Blender’s endpoint topology, including triangle fans'),
        ('FACE', 'Single Face', 'Dissolve interior spokes of a pointed end into one polygon'),
        ('QUADS', 'Prefer Quads', 'Pair adjacent end triangles, keeping an odd triangle when needed')])
    edge_bevel_profile: FloatProperty(name='Profile',default=.5,min=0,max=1,
        description='Native superellipse profile. 0.5 is round')
    edge_bevel_clamp: BoolProperty(name='Clamp Overlap',default=True)
    edge_bevel_slide: BoolProperty(name='Loop Slide',default=True)
    edge_bevel_outer: EnumProperty(name='Outer Miter',default='SHARP',items=[
        ('SHARP','Sharp',''),('PATCH','Patch',''),('ARC','Arc','')])
    edge_bevel_inner: EnumProperty(name='Inner Miter',default='SHARP',items=[
        ('SHARP','Sharp',''),('ARC','Arc','')])
    edge_bevel_intersection: EnumProperty(name='Intersection',default='ADJ',items=[
        ('ADJ','Grid Fill',''),('CUTOFF','Cutoff','')])
    edge_bevel_normals: BoolProperty(name='Harden Normals',default=False)
    edge_bevel_seam: BoolProperty(name='Mark Seam',default=False)
    edge_bevel_sharp: BoolProperty(name='Mark Sharp',default=False)
    edge_bevel_material: IntProperty(name='Wall Material Slot',default=-1,min=-1,
        description='-1 inherits neighboring materials; otherwise an existing slot index')


def draw_defaults(layout,prefs):
    for name in ('width_mode','segments'):
        layout.prop(prefs,'edge_bevel_'+name)
    groups = (
        ('Corners',('outer','inner','intersection')),
        ('Limits & Sliding',('clamp','slide')),
        ('Surface Data',('normals','seam','sharp','material')),
    )
    for title,names in groups:
        header, body = layout.panel('modestbevel_edge_'+title, default_closed=True)
        header.label(text=title)
        if body is not None:
            for name in names:
                body.prop(prefs,'edge_bevel_'+name)

def arguments(prefs):
    return dict(offset=0,offset_pct=0,profile_type='SUPERELLIPSE',
        offset_type=prefs.edge_bevel_width_mode,segments=prefs.edge_bevel_segments,
        profile=prefs.edge_bevel_profile,clamp_overlap=prefs.edge_bevel_clamp,
        loop_slide=prefs.edge_bevel_slide,miter_outer=prefs.edge_bevel_outer,
        miter_inner=prefs.edge_bevel_inner,vmesh_method=prefs.edge_bevel_intersection,
        harden_normals=prefs.edge_bevel_normals,mark_seam=prefs.edge_bevel_seam,
        mark_sharp=prefs.edge_bevel_sharp,material=prefs.edge_bevel_material,affect='EDGES')


class MODESTBEVEL_OT_bevel(bpy.types.Operator):
    bl_idname='mesh.modestbevel_bevel'
    bl_label='Modo Bevel'
    bl_description='Vertex, edge or polygon bevel according to mesh selection mode'

    @staticmethod
    def target():
        for operator in (bpy.ops.mesh.modestbevel_edge_bevel, bpy.ops.mesh.modestbevel_polygon_bevel, bpy.ops.mesh.modestbevel_vertex_bevel):
            if operator.poll():
                return operator

    @classmethod
    def poll(cls, context):
        return cls.target() is not None

    def invoke(self,context,event):
        result = self.target()('INVOKE_DEFAULT')
        return {'FINISHED'} if 'RUNNING_MODAL' in result else result


class EdgeSettings:
    amount: FloatProperty(name='Amount', subtype='DISTANCE', min=0, precision=4)
    percent: FloatProperty(name='Amount (%)', min=0, max=100, precision=2)
    miter_offset: FloatProperty(name='Support Edge', description='Distance from the finished bevel to its support edge (Modo Mitering Offset). Zero disables it', subtype='DISTANCE', min=0, precision=4)
    spread: FloatProperty(name='Inner Arc Spread', subtype='DISTANCE', min=0, default=.1)

    def fields(self):
        for name in ('edge_bevel_width_mode', 'percent' if self.edge_bevel_width_mode == 'PERCENT' else 'amount',
                     'miter_offset', 'edge_bevel_segments', 'edge_bevel_profile', 'edge_bevel_end_cap', 'edge_bevel_outer', 'edge_bevel_inner',
                     'spread', 'edge_bevel_intersection', 'edge_bevel_clamp', 'edge_bevel_slide',
                     'edge_bevel_normals', 'edge_bevel_seam', 'edge_bevel_sharp', 'edge_bevel_material'):
            yield name

    def draw(self, context):
        self.layout.use_property_split = True
        for name in self.fields():
            if not property_enabled(context,name,self):
                continue
            row = self.layout.row()
            row.enabled = name != 'spread' or self.edge_bevel_inner == 'ARC'
            row.prop(self, name)

    def state(self):
        return tuple(getattr(self, name) for name in EdgeSettings.__annotations__)

    def restore(self, state):
        for name, value in zip(EdgeSettings.__annotations__, state):
            setattr(self, name, value)

    def params(self):
        params = arguments(self)
        params.update(offset=self.amount, offset_pct=self.percent, spread=self.spread)
        return params


# Reuse the same RNA definitions for defaults, the live popup and native redo.
EdgeSettings.__annotations__.update({
    k:v for k,v in EdgeBevelDefaults.__annotations__.items() if k.startswith('edge_bevel_')
})
_active = {}


@persistent
def clear_previews(_=None):
    for session in list(_active.values()):
        session.cleanup()


@persistent
def before_save(_):
    for session in _active.values():
        session.restore_meshes()
        session.last_state = None


@persistent
def after_save(_):
    for session in list(_active.values()):
        session.refresh()


def support_plan(face, rails):
    """Construct the offset contour at unit width and its first collapse distance."""
    loops = list(face.loops)
    verts = [loop.vert for loop in loops]
    dirs = [(loop.link_loop_next.vert.co-loop.vert.co).normalized() for loop in loops]
    normal = face.normal
    active = [loop.edge in rails for loop in loops]
    starts = [i for i in range(len(loops)) if active[i] and not active[i-1]]
    if len(starts) > 1 or any(abs((v.co-verts[0].co).dot(normal)) > 1e-5 for v in verts):
        return None
    offsets = []
    for i, direction in enumerate(dirs):
        prev = dirs[i-1]
        turn = prev.cross(direction).dot(normal)
        if turn < -1e-5 or not direction.length_squared:
            return None
        n2 = normal.cross(direction)
        if abs(turn) < 1e-6:
            if active[i-1] != active[i] or prev.dot(direction) < 0:
                return None
            offsets.append(n2 * int(active[i]))
        else:
            offsets.append((prev * int(active[i]) * -1 + direction * int(active[i-1])) / turn)
    limit = float('inf')
    for i, loop in enumerate(loops):
        shrink = (offsets[i]-offsets[(i+1)%len(loops)]).dot(dirs[i])
        if shrink > 1e-6:
            limit = min(limit, loop.edge.calc_length()/shrink)
    if not starts:
        return (face, [], limit)
    chain = []
    i = starts[0]
    while active[i]:
        chain.append(i)
        i = (i+1)%len(loops)
    chain.append(i)
    points = [(verts[k], offsets[k]) for k in chain]
    first, last = chain[0], chain[-1]
    ends = (loops[first-1].edge, loops[last].edge)
    return (face, (points, ends), limit)


def pointed_ends(plans, sides):
    """Match both sides of a native triangle fan to its outgoing mesh edge."""
    candidates = {}
    for side, plan in plans.items():
        if not plan or not plan[1]:
            continue
        points, ends = plan[1]
        for (corner, _), cross in zip((points[0], points[-1]), ends):
            if not cross.is_manifold:
                continue
            face = next(f for f in cross.link_faces if f != side)
            if face in sides or face.select:
                continue
            loop = next(l for l in face.loops if l.vert == corner)
            forward = loop.edge != cross
            diagonal = loop.edge if forward else loop.link_loop_prev.edge
            if not any(f.select and len(f.verts) == 3 for f in diagonal.link_faces):
                continue
            apex = diagonal.other_vert(corner)
            outgoing = loop.link_loop_next.edge if forward else loop.link_loop_prev.link_loop_prev.edge
            if not outgoing.is_manifold or any(f.select for f in outgoing.link_faces):
                continue
            # Cutting a corner inside a convex planar face preserves its surface.
            if any(not l.is_convex or abs((l.vert.co-corner.co).dot(face.normal)) > 1e-5
                   for l in face.loops):
                continue
            candidates.setdefault((apex, outgoing), []).append((side, face, (corner, cross)))
    return {key: pair for key, pair in candidates.items()
            if len(pair) == 2 and {entry[1] for entry in pair} == set(key[1].link_faces)}


def support_runs(bm, sides, distance):
    """Preflight connected rails before editing any of their supporting faces."""
    rail_faces = {}
    for face in sides:
        rails = {e for e in face.edges if e.is_manifold and
                 any(f not in sides and f.select for f in e.link_faces)}
        if rails:
            rail_faces[face] = rails
    remaining = set(rail_faces)
    face_plans = {face: support_plan(face, rails) for face, rails in rail_faces.items()}
    tips = pointed_ends(face_plans, sides)
    by_vert = {}
    by_crossing = {}
    tips_by_side = {}
    for key, pair in tips.items():
        for side, _, _ in pair:
            by_crossing.setdefault(key[1], set()).add(side)
            tips_by_side.setdefault(side, []).append(key)
    for face, rails in rail_faces.items():
        for edge in rails:
            for vert in edge.verts:
                by_vert.setdefault(vert,set()).add(face)
        for loop in face.loops:
            if loop.edge not in rails and (loop.link_loop_prev.edge in rails or
                                           loop.link_loop_next.edge in rails):
                by_crossing.setdefault(loop.edge,set()).add(face)
    end_sides = {}
    for side, plan in face_plans.items():
        if plan and plan[1]:
            for crossing in plan[1][1]:
                for face in crossing.link_faces:
                    if face not in sides and not face.select:
                        end_sides.setdefault(face,set()).add(side)
    end_faces_by_side = {}
    for face, neighbors in end_sides.items():
        rails = {e for e in face.edges if any(f.select for f in e.link_faces)}
        if len(neighbors)==2 and rails and support_plan(face,rails):
            by_crossing[face] = neighbors
            for side in neighbors:
                end_faces_by_side.setdefault(side,set()).add(face)
    skipped = clamped = 0
    while remaining:
        stack = [remaining.pop()]
        plans = []
        while stack:
            face = stack.pop()
            rails = rail_faces[face]
            plans.append(face_plans[face])
            crossings = set(face.edges)
            crossings.update(end_faces_by_side.get(face, ()))
            crossings.update(edge for _, edge in tips_by_side.get(face, ()))
            for edge in crossings:
                neighbors = by_crossing.get(edge,set()) & remaining
                remaining.difference_update(neighbors)
                stack.extend(neighbors)
            for edge in rails:
                for vert in edge.verts:
                    neighbors = by_vert[vert] & remaining
                    remaining.difference_update(neighbors)
                    stack.extend(neighbors)
        if None in plans:
            skipped += 1
            continue
        width = min(distance, min(plan[2] for plan in plans)*.999)
        if width <= 1e-7:
            skipped += 1
            continue
        # Neighboring strips must request the same point on a shared cross edge.
        targets = {}
        compatible = True
        for face, chain, _ in plans:
            if chain:
                points, ends = chain
                for (vert, delta), edge in zip((points[0],points[-1]),ends):
                    point = vert.co + delta*width
                    key = (vert, edge)
                    if key in targets and (targets[key]-point).length > 1e-6:
                        compatible = False
                    targets[key] = point
        if not compatible:
            skipped += 1
            continue
        run_tips = {key for face, _, _ in plans for key in tips_by_side.get(face, ())}
        for apex, outgoing in run_tips:
            direction = (outgoing.other_vert(apex).co-apex.co).normalized()
            targets[apex, outgoing] = apex.co + direction*width
        # Close an ordinary bevel endpoint across its original end face.
        # Pointed fans already have their own two-face closure below.
        pointed_faces = {face for key in run_tips for _, face, _ in tips[key]}
        end_faces = {neighbor for _, edge in targets for neighbor in edge.link_faces
                     if neighbor not in sides and not neighbor.select and neighbor not in pointed_faces}
        closures = []
        for face in end_faces:
            rails = {edge for edge in face.edges if any(f.select for f in edge.link_faces)}
            if not rails:
                continue
            plan = support_plan(face, rails)
            if not plan or not plan[1]:
                continue
            points, ends = plan[1]
            first = (points[0][0], ends[0])
            last = (points[-1][0], ends[1])
            if first in targets and last in targets:
                closures.append((face, first, last))
        clamped += int(width < distance)
        # Opposing runs can meet on one short mesh edge. Reduce their common
        # width before splitting so the two target points remain ordered.
        lengths = {}
        for (vert, edge), point in targets.items():
            lengths[edge] = lengths.get(edge, 0) + (point-vert.co).length
        factor = min([1.] + [.999*edge.calc_length()/length for edge,length in lengths.items()
                             if length > 0])
        if factor < 1:
            clamped += int(width == distance)
            width *= factor
        splits = {}
        for (vert, edge), point in targets.items():
            # edge_split leaves the original edge attached to its opposite end.
            fac = factor*(point-vert.co).length/edge.calc_length()
            splits[vert,edge] = bmesh.utils.edge_split(edge,vert,fac)[1]
        for face, chain, _ in plans:
            if not chain:
                bmesh.ops.inset_individual(bm,faces=[face],thickness=width,depth=0,
                                           use_even_offset=True,use_interpolate=True)
            else:
                points, ends = chain
                start = splits[points[0][0],ends[0]]
                end = splits[points[-1][0],ends[1]]
                bmesh.utils.face_split(face,start,end,
                    coords=[v.co+d*width for v,d in points[1:-1]])
        for key in run_tips:
            outer = splits[key]
            for _, _, rail_end in tips[key]:
                start = splits[rail_end]
                # The opposite tip may already have split the original face.
                face = next(f for f in start.link_faces if outer in f.verts)
                bmesh.utils.face_split(face, start, outer)
        for face, first, last in closures:
            bmesh.utils.face_split(face, splits[first], splits[last])
    return clamped, skipped


def style_pointed_caps(bm, style):
    """Join only a complete open fan backed by the selected bevel strip."""
    dissolve = []
    candidates = {v for f in bm.faces if f.select and len(f.verts) == 3 for v in f.verts}
    uv_layers = list(bm.loops.layers.uv.values())
    for tip in candidates:
        fan = {f for f in tip.link_faces if f.select}
        if len(fan) < 2 or any(len(f.verts) != 3 for f in fan):
            continue
        spokes = {}
        ends = []
        for edge in tip.link_edges:
            neighbors = [f for f in edge.link_faces if f in fan]
            if len(neighbors) == 1:
                ends.append(neighbors[0])
            elif len(neighbors) == 2 and edge.is_manifold:
                for face in neighbors:
                    spokes.setdefault(face, []).append(edge)
        if len(ends) != 2 or len(tip.link_faces) != len(fan) + 2:
            continue
        # At each triangle's base the bevel profile continues into a strip quad.
        bases = [next(e for e in f.edges if tip not in e.verts) for f in fan]
        if any(not e.is_manifold or not any(f.select and len(f.verts) == 4
                                           for f in e.link_faces) for e in bases):
            continue
        face = min(ends, key=lambda f: f.index)
        previous = None
        ordered = []
        while len(ordered) < len(fan)-1:
            choices = [e for e in spokes.get(face, ()) if e != previous]
            if len(choices) != 1:
                break
            previous = choices[0]
            ordered.append(previous)
            face = next(f for f in previous.link_faces if f != face)
        if len(ordered) != len(fan)-1 or face not in ends:
            continue
        for edge in ordered:
            a,b = edge.link_faces
            if (edge.seam or not edge.smooth or a.material_index != b.material_index or
                    a.smooth != b.smooth or any(
                        next(l for l in a.loops if l.vert == v)[uv].uv !=
                        next(l for l in b.loops if l.vert == v)[uv].uv
                        for uv in uv_layers for v in edge.verts)):
                break
        else:
            dissolve.extend(ordered if style == 'FACE' else ordered[::2])
    if dissolve:
        bmesh.ops.dissolve_edges(bm, edges=dissolve, use_verts=False)


class LiveBevel(BevelViewport):
    supports_strips = True
    settings_operator = 'modestbevel_edge_bevel_settings'
    profile_preference = 'edge_bevel_profile'
    selection_name = 'edges'

    def configure(self, prefs):
        for name in EdgeSettings.__annotations__:
            if name.startswith('edge_bevel_'):
                setattr(self, name, getattr(prefs, name))
        self.miter_offset = self.percent = 0
        self.spread = .1

    def selected_anchor(self, bm):
        edge = next((e for e in bm.edges if e.select and not e.hide), None)
        if edge is not None:
            return ((edge.verts[0].co + edge.verts[1].co) * .5,
                    edge.link_faces[0].normal.copy() if edge.link_faces else Vector((0,0,1)),
                    (edge.verts[1].co - edge.verts[0].co).normalized())

    def execute(self, context):
        if getattr(self, self.amount_field()) <= 0:
            return {'CANCELLED'}
        if not self.valid_material(context):
            return {'CANCELLED'}
        return self.apply_geometry(context)

    def apply_geometry(self, context):
        style = self.edge_bevel_end_cap
        if self.miter_offset <= 0:
            result = bpy.ops.mesh.bevel('EXEC_DEFAULT', False, **self.params())
            if style != 'NATIVE' and 'FINISHED' in result:
                for obj in context.objects_in_mode_unique_data:
                    bm = bmesh.from_edit_mesh(obj.data)
                    style_pointed_caps(bm, style)
                    bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=True)
            return result
        # Track the original side faces through native bevel. End caps can also
        # touch the new bevel, but should only gain vertices where a rail ends.
        sources = []
        try:
            for obj in context.objects_in_mode_unique_data:
                if not obj.data.total_edge_sel:
                    continue
                mesh = obj.data
                bm = bmesh.from_edit_mesh(mesh)
                layer = bm.faces.layers.int.new('.modestbevel_miter_side')
                planes = {}
                sources.append((mesh, layer.name, planes))
                for edge in bm.edges:
                    if edge.select and not edge.hide and edge.is_manifold:
                        for face in edge.link_faces:
                            if not face[layer]:
                                face[layer] = len(planes)+1
                                planes[face[layer]] = (face.normal.copy(), face.verts[0].co.copy())
            result = bpy.ops.mesh.bevel('EXEC_DEFAULT', False, **self.params())
            if 'FINISHED' in result:
                clamped = skipped = 0
                found = False
                for mesh, name, planes in sources:
                    bm = bmesh.from_edit_mesh(mesh)
                    bm.normal_update()
                    layer = bm.faces.layers.int[name]
                    sides = set()
                    for face in bm.faces:
                        plane = planes.get(face[layer])
                        if plane:
                            normal, origin = plane
                            if face.normal.dot(normal) > .99999 and all(
                                    abs((v.co-origin).dot(normal)) < 1e-5 for v in face.verts):
                                sides.add(face)
                    found |= bool(sides)
                    c, s = support_runs(bm, sides, self.miter_offset)
                    if style != 'NATIVE':
                        style_pointed_caps(bm, style)
                    clamped += c
                    skipped += s
                notes = []
                if clamped:
                    notes.append(f'{clamped} clamped')
                if skipped or not found:
                    notes.append(f'{skipped} skipped' if skipped else 'no supported boundary')
                self.support_note = ', '.join(notes)
            return result
        finally:
            for mesh, name, _ in sources:
                bm = bmesh.from_edit_mesh(mesh)
                bm.faces.layers.int.remove(bm.faces.layers.int[name])
                bmesh.update_edit_mesh(mesh, loop_triangles=True, destructive=True)

    def valid_material(self, context):
        if any(self.edge_bevel_material >= len(obj.material_slots)
               for obj in context.objects_in_mode_unique_data if obj.data.total_edge_sel):
            self.report({'WARNING'}, 'Choose an existing material slot or -1')
            return False
        return True

    def amount_field(self):
        return 'percent' if self.edge_bevel_width_mode == 'PERCENT' else 'amount'

    def handles(self, context):
        handles = super().handles(context)
        if not feature_enabled(context,'support',self):
            handles.pop('shift', None)
        return handles


    def invoke(self, context, event):
        if _active or context.region.type != 'WINDOW':
            return {'CANCELLED'}
        prefs = context.preferences.addons[__package__].preferences
        self.configure(prefs)
        self.amount = 0
        if not self.valid_material(context):
            return {'CANCELLED'}
        read_shortcuts(self, prefs)
        self.sources = []
        self.handle_handler = None
        self.live = False
        self.last_state = None
        self.window = context.window
        self.area, self.region = context.area, context.region
        bevel_numbers.initialize(self)
        self.mesh_ids = {obj.data.as_pointer() for obj in context.objects_in_mode_unique_data}

        self.drag = None
        self.adjustment = AdjustmentGesture()
        self.initialize_gizmos()
        self.history = [self.state()]
        self.cursor = 0
        self.popup_open = False
        try:
            for obj in context.objects_in_mode_unique_data:
                base = bmesh.from_edit_mesh(obj.data)
                anchor = self.selected_anchor(base)
                if anchor is None:
                    continue
                if not self.sources or obj == context.edit_object:
                    self.obj = obj
                    self.center, self.normal, self.tangent = anchor
                    self.handle_center = self.center
                mesh = obj.data
                snapshot = mesh.copy()
                snapshot.use_fake_user = False
                self.sources.append((mesh, snapshot, obj.active_shape_key_index, base.select_mode.copy()))
                base.to_mesh(snapshot)
            if not self.sources:
                self.report({'INFO'}, f'Select one or more visible {self.selection_name}')
                return {'CANCELLED'}
            self.surface_shader = gpu.shader.from_builtin('FLAT_COLOR')
            bevel_numbers.sample_unit(self, context)
            self.handle_handler = bpy.types.SpaceView3D.draw_handler_add(self.draw_handles, (), 'WINDOW', 'POST_PIXEL')
            _active[self.area.as_pointer()] = self
            self.refresh()
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        except Exception:
            self.cleanup()
            raise

    def refresh(self):
        state = self.state()
        if state == self.last_state:
            return
        self.restore_meshes()
        self.support_note = ""
        amount = getattr(self, self.amount_field())
        if amount > 0:
            with bpy.context.temp_override(window=self.window, area=self.area, region=self.region):
                if self.valid_material(bpy.context):
                    self.live = True
                    result = self.apply_geometry(bpy.context)
                    if 'FINISHED' not in result:
                        self.restore_meshes()
        self.last_state = state
        self.update_header()

    def adjustment_hint(self, prop):
        if prop and prop != self.amount_field() and not getattr(self, self.amount_field()):
            name = self.properties.bl_rna.properties[self.amount_field()].name
            return f'Increase {name} to see this adjustment'
        if prop == 'edge_bevel_profile' and self.edge_bevel_segments == 1:
            return 'Add segments with RMB drag to see the profile'
        return ''

    def update_header(self):
        bevel_status.update(self)

    def restore_meshes(self):
        if not self.live:
            return
        for mesh, snapshot, shape_index, mode in self.sources:
            editing = mesh.is_editmode
            bm = bmesh.from_edit_mesh(mesh) if editing else bmesh.new()
            try:
                if editing:
                    bm.clear()
                bm.from_mesh(snapshot, use_shape_key=bool(snapshot.shape_keys), shape_key_index=shape_index)
                bm.select_mode = mode
                if editing:
                    bmesh.update_edit_mesh(mesh, loop_triangles=True, destructive=True)
                else:
                    bm.to_mesh(mesh)
            finally:
                if not editing:
                    bm.free()
        self.live = False

    def finish(self):
        applied = self.live
        self.cleanup(keep_result=True)
        return {'FINISHED'} if applied else {'CANCELLED'}

    def cleanup(self, keep_result=False):
        bevel_status.clear(self)
        bevel_feedback.cleanup(self)
        self.clear_gizmo_input()
        self.gizmo_line_shader = None
        self.readout_quad = self.readout_shader = None
        if not keep_result:
            self.restore_meshes()
        if self.handle_handler is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self.handle_handler, 'WINDOW')
            self.handle_handler = None
        for mesh, snapshot, shape_index, mode in self.sources:
            bpy.data.meshes.remove(snapshot)
        self.sources.clear()
        for key, session in list(_active.items()):
            if session is self:
                del _active[key]
        try:
            self.area.tag_redraw()
        except ReferenceError:
            pass

    def cancel(self, context):
        self.cleanup()

    def owned_meshes(self):
        return tuple(source[0] for source in self.sources)

    def finish_external_edit(self):
        self.cleanup(keep_result=True)
        self.report({'INFO'}, 'Mesh changed outside the bevel; live result and outside edits preserved')
        return {'FINISHED'}

    def pause_interaction(self, context):
        bevel_feedback.pause(self, context)
        self.clear_gizmo_input()
        if self.numeric_entry:
            bevel_numbers.close(self, False)
        self.drag = None
        self.adjustment.cancel()
        self.checkpoint()
        self.update_header()

    def checkpoint(self):
        state = self.state()
        if state != self.history[self.cursor]:
            del self.history[self.cursor+1:]
            self.history.append(state)
            self.cursor += 1

    def modal(self, context, event):
        event = translate(self, event)
        try:
            feedback_result = bevel_feedback.input_event(self, context, event)
            if feedback_result is not None:
                if not feedback_result & {'FINISHED','CANCELLED'}:
                    bevel_status.update(self, context)
                return feedback_result
            routed = route_interface(self, context, event)
            if routed is not None:
                return routed
            with gesture_context(self,context):
                hidden = gizmo_hidden(self)
                before_group = gizmo_state(self)
                event, routed_gizmo = self.gizmo_input(context, event)
                result = routed_gizmo if routed_gizmo is not None else self.handle(context, event)
                if not result & {'FINISHED','CANCELLED'}:
                    self.update_gizmo_group(before_group, event)
                update_capture(self,event,result)
                if self.sources and not event.type.startswith('TIMER'):
                    if hidden != gizmo_hidden(self) or before_group != gizmo_state(self):
                        self.region.tag_redraw()
                    bevel_numbers.observe(self)
                    bevel_readout.update(self, context, event)
                    bevel_feedback.update(self, context, event)
                    if 'PASS_THROUGH' in result:
                        bevel_status.clear(self)
                    else:
                        bevel_status.update(self, context)
                return result
        except Exception as exc:
            self.cleanup()
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}

    def release_snap(self, event):
        d = self.drag
        if d and d['moved'] and d['axis'] and d['axis'][0]!='edge_bevel_segments':
            d['x'],d['y'] = event.mouse_x,event.mouse_y
            d['initial'] = getattr(self,d['axis'][0])
            self.adjustment.rebase(event)

    def readout_property(self):
        if self.drag and self.drag['moved'] and self.drag['axis']:
            return self.drag['axis'][0]

    def numeric_begin(self, prop, chain):
        self.drag = None
        self.adjustment.cancel()
        self.checkpoint()
        return self.state()

    def numeric_allowed(self, context, prop, chain):
        return property_enabled(context,prop,self)

    def numeric_apply(self, entry, value):
        setattr(self, entry['prop'], value)
        self.refresh()

    def numeric_restore(self, entry):
        self.restore(entry['snapshot'])
        self.refresh()

    def numeric_end(self, entry, accept):
        if accept:
            self.checkpoint()
        self.update_header()

    def handle(self, context, event):
        if (not self.sources or not self.poll(context) or context.area != self.area or
                self.mesh_ids != {o.data.as_pointer() for o in context.objects_in_mode_unique_data}):
            self.cleanup()
            return {'CANCELLED'}
        if self.popup_open:
            return {'RUNNING_MODAL'}
        numeric = bevel_numbers.handle(self, context, event)
        if numeric is not None:
            return numeric
        key = event.type
        press = event.value == 'PRESS'
        if key == 'MIDDLEMOUSE':
            self.drag = None
            self.adjustment.cancel()
            self.checkpoint()
            self.update_header()
            return {'PASS_THROUGH'}
        if key == 'WINDOW_DEACTIVATE':
            self.pause_interaction(context)
            return {'RUNNING_MODAL'}
        if press and key == 'ESC':
            self.cleanup()
            return {'CANCELLED'}
        snap_event, snap = snap_state(self.snap_modifier, event)
        if snap_event and not snap:
            self.release_snap(event)
        profile_key = self.action_keys['profile']
        interval = context.preferences.inputs.mouse_double_click_time / 1000
        if self.drag and self.drag['key'] == profile_key:
            outcome = self.adjustment.handle(
                event, monotonic(), interval, context.preferences.inputs.drag_threshold_mouse,
                snap_event=snap_event, adjustment_keys=(profile_key,))
            if outcome in {'CONFIRM', 'RELEASE', 'SWITCH'}:
                self.drag = None
                self.checkpoint()
                self.update_header()
                if outcome != 'SWITCH':
                    return {'RUNNING_MODAL'}
            elif outcome == 'LATCH':
                self.drag['x'], self.drag['y'] = self.adjustment.x, self.adjustment.y
                self.checkpoint()
                self.update_header()
                return {'RUNNING_MODAL'}
            elif outcome == 'WAIT':
                return {'RUNNING_MODAL'}
        if press:
            if feature_enabled(context,'profile',self) and key == profile_key and not (event.ctrl or event.alt or event.oskey):
                self.checkpoint()
                if self.adjustment.begin(event, monotonic(), interval):
                    self.edge_bevel_profile = getattr(context.preferences.addons[__package__].preferences, self.profile_preference)
                    self.refresh()
                self.drag = dict(key=key, x=event.mouse_x, y=event.mouse_y, moved=False,
                                 axis=('edge_bevel_profile', Vector((1,0))), unit=0)
                self.update_header()
                return {'RUNNING_MODAL'}
            self.adjustment.forget_tap()
        if press and undo_requested(event):
            self.checkpoint()
            self.drag = None
            self.cursor = min(len(self.history)-1, max(0, self.cursor + (1 if event.shift else -1)))
            self.restore(self.history[self.cursor])
            self.refresh()
            return {'RUNNING_MODAL'}
        if press and not event.is_repeat:
            for map_name, operators in (('Screen', {'screen.redo_last'}),
                                        ('Mesh', {'mesh.modest_bevel','mesh.modest_edge_bevel','mesh.modest_vertex_bevel','mesh.modestbevel_bevel', 'mesh.' + self.settings_operator.removesuffix('_settings')}),
                                        ('3D View', {'view3d.rotate','view3d.move','view3d.zoom',
                                         'view3d.dolly','view3d.view_orbit','view3d.view_pan',
                                         'view3d.view_roll','view3d.view_axis','view3d.view_persportho',
                                         'view3d.view_camera','view3d.view_selected','view3d.view_all'})):
                binding = bound_command(context,event,map_name,operators)
                if binding:
                    if map_name == '3D View' and key not in {'LEFTMOUSE','MIDDLEMOUSE','RIGHTMOUSE'}:
                        self.drag = None
                        self.checkpoint()
                        return {'PASS_THROUGH'}
                    if map_name == '3D View':
                        break
                    self.drag = None
                    self.checkpoint()
                    if binding.idname == 'screen.redo_last':
                        getattr(bpy.ops.mesh, self.settings_operator)('INVOKE_DEFAULT')
                        return {'RUNNING_MODAL'}
                    return self.finish()
        if press and key in {'RET','NUMPAD_ENTER'}:
            return self.finish()
        mouse_buttons = {'LEFTMOUSE', 'MIDDLEMOUSE', 'RIGHTMOUSE'}
        modifiers = {'LEFT_SHIFT', 'RIGHT_SHIFT', 'LEFT_CTRL', 'RIGHT_CTRL',
                     'LEFT_ALT', 'RIGHT_ALT', 'OSKEY', 'LEFT_OSKEY', 'RIGHT_OSKEY'}
        if key in modifiers and not (snap_event and self.drag):
            return {'PASS_THROUGH'}
        if (key == 'MIDDLEMOUSE' or (event.alt and not (self.drag and self.snap_modifier == 'ALT') and (key in mouse_buttons or key == 'MOUSEMOVE'))
                or key.startswith(('WHEEL', 'NDOF', 'TRACKPAD'))
                or key in {'MOUSEROTATE', 'MOUSESMARTZOOM'}):
            if self.drag:
                self.checkpoint()
                self.drag = None
            return {'PASS_THROUGH'}
        if key in {'LEFTMOUSE','RIGHTMOUSE'}:
            if press:
                axis = None
                if key == 'LEFTMOUSE':
                    point = Vector((event.mouse_region_x,event.mouse_region_y))
                    handle = self.picked_handle(context,point)
                    if handle:
                        name, direction = handle
                        axis = (self.amount_field() if name=='inset' else 'miter_offset', direction)
                self.drag = dict(key=key,x=event.mouse_x,y=event.mouse_y,axis=axis,
                                 unit=self.local_units_per_pixel(context),moved=False)
            elif self.drag and key == self.drag['key'] and event.value == 'RELEASE':
                apply = key != 'LEFTMOUSE' and not self.drag['moved'] and self.drag['axis'] is None
                self.drag = None
                self.checkpoint()
                if apply:
                    return self.finish()
                self.update_header()
            return {'RUNNING_MODAL'}
        if press and not snap_event and not event.is_repeat and not key.startswith('TIMER') and key not in {
                'MOUSEMOVE','INBETWEEN_MOUSEMOVE','WINDOW_DEACTIVATE'}:
            return self.finish() | {'PASS_THROUGH'}
        if (key == 'MOUSEMOVE' or snap_event) and self.drag:
            d = self.drag
            dx, dy = event.mouse_x-d['x'], event.mouse_y-d['y']
            if not d['moved']:
                direction = stroke_axis(dx, 0 if d['key'] == profile_key else dy, context.preferences.inputs.drag_threshold_mouse)
                if direction is None:
                    return {'RUNNING_MODAL'}
                d['moved'] = True
                if d['axis'] is None:
                    vertical = feature_enabled(context,'support',self) and self.supports_strips and d['key'] == 'RIGHTMOUSE' and direction == 'Y'
                    prop = 'edge_bevel_segments' if d['key'] == 'RIGHTMOUSE' else self.amount_field()
                    d['axis'] = ('miter_offset' if vertical else prop,
                                 Vector((0,1) if vertical else (1,0)))
                prop = d['axis'][0]
                d['initial'] = getattr(self,prop)
                self.update_header()
            prop, direction = d['axis']
            pixels = Vector((dx,dy)).dot(direction)
            scale = context.preferences.system.ui_scale
            if prop == 'edge_bevel_segments':
                value = d['initial'] + segment_steps(pixels, scale)
            else:
                step = ({'edge_bevel_profile':.005/scale,'percent':.25/scale}[prop] * context.preferences.addons[__package__].preferences.bevel_sensitivity/100
                        if prop in {'edge_bevel_profile','percent'} else d['unit'])
                value = d['initial'] + pixels*step
                if snap:
                    value = snapped(context, prop, value)
            setattr(self,prop,value)
            self.refresh()
        return {'RUNNING_MODAL'}


class MODESTBEVEL_OT_edge_bevel(LiveBevel, EdgeSettings, bpy.types.Operator):
    bl_idname = 'mesh.modestbevel_edge_bevel'
    bl_label = 'Modo Edge Bevel'
    bl_description = 'Drag to adjust selected edges, then apply the bevel'
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    @classmethod
    def poll(cls, context):
        addon = context.preferences.addons.get(__package__)
        return bool(addon and addon.preferences.edge_bevel and context.area and
                    context.area.type == 'VIEW_3D' and context.mode == 'EDIT_MESH' and
                    context.tool_settings.mesh_select_mode[1] and bpy.ops.mesh.bevel.poll())


class LiveBevelPopup(OperationSections):
    def invoke(self, context, event):
        session = _active.get(context.area.as_pointer())
        if (not session or session.popup_open or
                self.bl_rna.identifier != 'MESH_OT_' + session.settings_operator):
            return {'CANCELLED'}
        self.session = session
        self.restore(session.state())
        self.remember_layout()
        session.popup_open = True
        return context.window_manager.invoke_popup(self, width=340)

    def draw(self, context):
        self.layout.label(text=self.bl_label)
        layout = self.layout
        col = layout.column()
        col.use_property_split = True
        if self.session.supports_strips:
            col.prop(self,'edge_bevel_width_mode')
            col.prop(self,'percent' if self.edge_bevel_width_mode == 'PERCENT' else 'amount')
            col.prop(self,'edge_bevel_segments')
            if feature_enabled(context,'profile',self.session):
                col.prop(self,'edge_bevel_profile')
            if feature_enabled(context,'support',self.session):
                col.prop(self,'miter_offset')
            body = operation_section(layout,self,'show_geometry_options','Geometry Options')
            if body is not None:
                for name in ('edge_bevel_outer','edge_bevel_inner','spread','edge_bevel_intersection',
                             'edge_bevel_end_cap','edge_bevel_clamp','edge_bevel_slide'):
                    row = body.row()
                    row.enabled = name != 'spread' or self.edge_bevel_inner == 'ARC'
                    row.prop(self,name)
            body = operation_section(layout,self,'show_surface_options','Surface')
            if body is not None:
                for name in ('edge_bevel_normals','edge_bevel_seam','edge_bevel_sharp','edge_bevel_material'):
                    body.prop(self,name)
        else:
            for name in ('amount','edge_bevel_segments','edge_bevel_profile'):
                if property_enabled(context,name,self.session):
                    col.prop(self,name)
            body = operation_section(layout,self,'show_geometry_options','Geometry Options')
            if body is not None:
                body.prop(self,'clamp_overlap')
            body = operation_section(layout,self,'show_surface_options','Surface')
            if body is not None:
                body.prop(self,'material')

    def check(self, context):
        layout_changed = self.layout_changed()
        if self.session in _active.values() and self.state() != self.session.state():
            self.session.restore(self.state())
            self.session.refresh()
            return True
        return layout_changed

    def execute(self, context):
        if self.session in _active.values():
            self.check(context)
            self.session.popup_open = False
            self.session.update_header()
            self.session.checkpoint()
        return {'FINISHED'}

    def cancel(self, context):
        self.execute(context)


class MODESTBEVEL_OT_edge_bevel_settings(LiveBevelPopup, EdgeSettings, bpy.types.Operator):
    bl_idname = 'mesh.modestbevel_edge_bevel_settings'
    bl_label = 'Modo Edge Bevel'
    bl_options = {'INTERNAL'}


def menu(self,context):
    if MODESTBEVEL_OT_edge_bevel.poll(context):
        self.layout.operator(MODESTBEVEL_OT_edge_bevel.bl_idname)


def register():
    bpy.app.handlers.load_pre.append(clear_previews)
    bpy.app.handlers.save_pre.append(before_save)
    bpy.app.handlers.save_post.append(after_save)
    bpy.app.handlers.save_post_fail.append(after_save)
    for cls in (MODESTBEVEL_OT_edge_bevel,MODESTBEVEL_OT_edge_bevel_settings,MODESTBEVEL_OT_bevel):
        bpy.utils.register_class(cls)
    bpy.types.VIEW3D_MT_edit_mesh_edges.append(menu)
    addon = bpy.context.preferences.addons.get(__package__)
    if addon:
        configure_shortcut(addon.preferences, bpy.context)


def unregister():
    for km, item in _keymaps:
        km.keymap_items.remove(item)
    _keymaps.clear()
    bpy.types.VIEW3D_MT_edit_mesh_edges.remove(menu)
    clear_previews()
    bpy.app.handlers.load_pre.remove(clear_previews)
    bpy.app.handlers.save_pre.remove(before_save)
    bpy.app.handlers.save_post.remove(after_save)
    bpy.app.handlers.save_post_fail.remove(after_save)
    for cls in (MODESTBEVEL_OT_bevel,MODESTBEVEL_OT_edge_bevel_settings,MODESTBEVEL_OT_edge_bevel):
        bpy.utils.unregister_class(cls)

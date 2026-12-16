# SPDX-License-Identifier: GPL-3.0-or-later
"""Evaluate supported native modifier stacks outside the user's scene.

Scratch IDs exist only during active viewport work and are removed before save,
native Undo boundaries, UI handoff and tool cleanup. GPU batches own their data.
"""
from contextlib import contextmanager
from time import perf_counter

import bpy
import numpy as np
from mathutils import Matrix
from gpu_extras.batch import batch_for_shader

from .bevel_surface import face_material
from . import bevel_array, bevel_lattice, bevel_armature, bevel_shrinkwrap


ROLE_LAYER = '.modestbevel_preview_role'
CAP, SPAN, ACTIVE, HIDDEN = 1, 2, 4, 8
MAX_PREVIEW_FACES = 500_000
NATIVE_MODIFIERS = frozenset({'SUBSURF','MIRROR','SOLIDIFY','ARRAY','WEIGHTED_NORMAL','NORMAL_EDIT','SIMPLE_DEFORM','LATTICE','ARMATURE','SHRINKWRAP'})

# Verify behavior, not the user-editable asset/modifier name. These nodes can
# change shading flags, but cannot move vertices, change topology or remove
# the face-role attributes used by preview selection/masking.
SHADING_NODES = frozenset({
    'NodeGroupInput', 'NodeGroupOutput', 'NodeReroute',
    'GeometryNodeSetShadeSmooth', 'GeometryNodeInputMeshEdgeAngle',
    'GeometryNodeInputEdgeSmooth', 'GeometryNodeInputShadeSmooth',
    'FunctionNodeCompare', 'FunctionNodeBooleanMath', 'ShaderNodeMath',
})


def shading_only(modifier):
    tree = modifier.node_group if modifier.type == 'NODES' else None
    if not tree or not tree.nodes or any(n.bl_idname not in SHADING_NODES for n in tree.nodes):
        return False
    output = next((n for n in tree.nodes if n.bl_idname=='NodeGroupOutput' and n.is_active_output), None)
    socket = next((s for s in output.inputs if s.type=='GEOMETRY'), None) if output else None
    source = next((s for s in tree.interface.items_tree if s.item_type=='SOCKET'
                   and s.in_out=='INPUT' and s.socket_type=='NodeSocketGeometry'), None)
    visited = set()
    while socket and socket.is_linked:
        link = socket.links[0]
        node = link.from_node
        if node.as_pointer() in visited:
            return False
        visited.add(node.as_pointer())
        if node.bl_idname=='NodeGroupInput':
            return bool(source and link.from_socket.identifier==source.identifier)
        if node.bl_idname=='GeometryNodeSetShadeSmooth':
            socket = node.inputs.get('Geometry')
        elif node.bl_idname=='NodeReroute':
            socket = node.inputs[0]
        else:
            return False
    return False


def node_inputs(modifier):
    """Snapshot modifier-local socket values, including attribute input modes."""
    if hasattr(modifier, 'properties'):
        result = {}
        for socket in modifier.node_group.interface.items_tree:
            if socket.item_type!='SOCKET' or socket.in_out!='INPUT':
                continue
            value = getattr(modifier.properties.inputs, socket.identifier, None)
            if value is not None:
                result[socket.identifier] = {
                    p.identifier: getattr(value, p.identifier) for p in value.bl_rna.properties
                    if not p.is_readonly and p.identifier!='name'
                    and p.type in {'BOOLEAN','INT','FLOAT','STRING','ENUM'}}
        return result
    return dict(modifier.items())


def unsupported_modifier(modifier):
    if modifier.type not in NATIVE_MODIFIERS and not shading_only(modifier):
        return modifier.name
    return None


def reference_transform(modifier):
    prop = {'MIRROR':'mirror_object','ARRAY':'offset_object','NORMAL_EDIT':'target',
            'SIMPLE_DEFORM':'origin'}.get(modifier.type)
    reference = getattr(modifier,prop) if prop else None
    return ((prop,tuple(tuple(row) for row in reference.matrix_world)) if reference else None)


def stack_bound(faces, corners, settings, budget):
    """Bound intermediate geometry, including temporary projection subdivision.

    Shared by the initial preflight and fitted Array checks at their actual
    stack position. Fitted counts/caps are checked separately by native input.
    """
    for item in settings:
        values = item['properties']
        if item['type']=='MIRROR':
            copies = 2**sum(values['use_axis'])
            faces, corners = faces*copies, corners*copies
        elif item['type']=='ARRAY':
            copies = values['count'] if values['fit_type']=='FIXED_COUNT' else 1
            faces, corners = faces*copies, corners*copies
        elif item['type']=='SOLIDIFY':
            # Both skins and a conservative allowance for boundary/junction
            # faces, including Complex mode.
            faces, corners = 2*faces+2*corners, 10*corners
        elif item['type']=='SHRINKWRAP' and values['wrap_method']=='PROJECT' and values['subsurf_levels']:
            temporary = corners*4**(values['subsurf_levels']-1)
            if temporary>budget:
                return temporary,'Shrinkwrap projection subdivision too dense for preview'
        elif item['type']=='SUBSURF' and values['levels']:
            faces = corners*4**(values['levels']-1)
            corners = faces*4
        if faces>budget:
            return faces,'Modifier preview too dense; lower levels, copies or mirror axes'
    return faces,''


class ModifierEditVisibility:
    """Defer modifier display during a raw preview; never change render settings.

    Restore before UI handoff, saves and Undo boundaries. This lets users edit
    the real flags normally and avoids writing temporary visibility into files.
    """
    def __init__(self, source):
        self.source = source
        self.suppressed = []

    @property
    def active(self):
        return bool(self.suppressed)

    def visible_modifiers(self):
        saved = set()
        for mod in self.suppressed:
            try:
                saved.add(mod.as_pointer())
            except ReferenceError:
                pass
        return [m for m in self.source.modifiers if m.show_viewport
                and (m.show_in_editmode or m.as_pointer() in saved)]

    def defer(self, modifiers):
        for mod in modifiers:
            if mod.show_in_editmode:
                self.suppressed.append(mod)
                mod.show_in_editmode = False

    def restore(self):
        for mod in self.suppressed:
            try:
                mod.show_in_editmode = True
            except ReferenceError:
                pass
        self.suppressed.clear()


class SubdivisionPreview:
    def __init__(self, source, source_scene):
        self.source, self.source_scene = source, source_scene
        self.scene = self.mesh = self.obj = self.frame = None
        self.transform_references = []
        self.array_dependencies = bevel_array.ArrayDependencies()
        self.lattice_dependencies = bevel_lattice.LatticeDependencies()
        self.armature_dependencies = bevel_armature.ArmatureDependencies()
        self.shrinkwrap_dependencies = bevel_shrinkwrap.ShrinkwrapDependencies()
        self.configuration = None
        self.reason = ''
        self.face_count = 0
        self.last_seconds = 0.

    def settings(self, modifiers=None):
        if modifiers is None:
            modifiers = [m for m in self.source.modifiers if m.show_viewport and m.show_in_editmode]
        self.reason = ''
        unsupported = [reason for m in modifiers if (reason := unsupported_modifier(m))]
        if unsupported:
            self.reason = 'Base mesh preview: '+', '.join(unsupported)+' shown after Apply'
            return None
        for mod in modifiers:
            if mod.type=='ARRAY' and (reason := bevel_array.unsupported(mod,self.source)):
                self.reason = 'Base mesh preview: '+mod.name+' - '+reason
                return None
        for mod in modifiers:
            if mod.type=='LATTICE' and (reason := bevel_lattice.unsupported(mod.object)):
                self.reason = 'Base mesh preview: '+reason
                return None
        for mod in modifiers:
            if mod.type=='ARMATURE' and (reason := bevel_armature.unsupported(mod.object)):
                self.reason = 'Base mesh preview: '+reason
                return None
        for mod in modifiers:
            if mod.type=='SHRINKWRAP' and (reason := self.shrinkwrap_dependencies.unsupported(mod,self.source)):
                self.reason = 'Base mesh preview: '+reason
                return None
        if not modifiers:
            return None
        if self.source.data.users>1:
            self.reason = 'Make the mesh single-user for subdivision preview'
            return None
        result = []
        for mod in modifiers:
            inputs = node_inputs(mod) if mod.type=='NODES' else {}
            values = {p.identifier:(tuple(getattr(mod,p.identifier)) if getattr(p,'is_array',False)
                                   else getattr(mod,p.identifier)) for p in mod.bl_rna.properties
                           if not p.is_readonly and p.identifier!='name'
                           and p.type in {'BOOLEAN','INT','FLOAT','STRING','ENUM'}}
            result.append({'type': mod.type, 'properties': values,
                           'node_group': mod.node_group if mod.type=='NODES' else None,
                           'inputs': inputs,
                           'reference': reference_transform(mod),
                           'array': mod if mod.type=='ARRAY' else None,
                           'array_objects': tuple(getattr(mod,p) for p in ('curve','start_cap','end_cap'))
                                            if mod.type=='ARRAY' else (),
                           'lattice': mod.object if mod.type=='LATTICE' else None,
                           'armature': mod.object if mod.type=='ARMATURE' else None,
                           'shrinkwrap': mod if mod.type=='SHRINKWRAP' else None,
                           'shrinkwrap_targets': (mod.target,mod.auxiliary_target) if mod.type=='SHRINKWRAP' else ()})
        return result

    def clear(self):
        # Delete only the IDs owned by this evaluator, never the source object.
        for collection, name in ((bpy.data.objects,'obj'),(bpy.data.objects,'frame'),(bpy.data.meshes,'mesh'),
                                 (bpy.data.scenes,'scene')):
            value = getattr(self,name)
            if value is not None:
                try:
                    collection.remove(value,do_unlink=True)
                except ReferenceError:
                    pass
                setattr(self,name,None)
        self.clear_transform_references()
        self.array_dependencies.clear()
        self.lattice_dependencies.clear()
        self.armature_dependencies.clear()
        self.shrinkwrap_dependencies.clear()
        self.configuration = None

    def clear_transform_references(self):
        for obj in self.transform_references:
            bpy.data.objects.remove(obj,do_unlink=True)
        self.transform_references.clear()

    @contextmanager
    def evaluate(self, bm, limit=3):
        settings = self.settings()
        if settings is None:
            self.clear()
            yield None
            return
        render = self.source_scene.render
        remaining = limit
        for item in settings:
            if item['type'] != 'SUBSURF':
                continue
            values = item['properties']
            level = min(values['levels'],render.simplify_subdivision) if render.use_simplify else values['levels']
            values['levels'] = min(remaining,level)
            remaining -= values['levels']
        _,reason = stack_bound(len(bm.faces),sum(len(f.verts) for f in bm.faces),
                               settings,MAX_PREVIEW_FACES)
        if reason:
            self.reason = reason
            self.clear()
            yield None
            return
        started = perf_counter()
        try:
            if self.scene is None:
                self.scene = bpy.data.scenes.new('.Modest Bevel Preview')
                self.mesh = bpy.data.meshes.new('.Modest Bevel Preview')
                self.obj = bpy.data.objects.new('.Modest Bevel Preview',self.mesh)
                self.scene.collection.objects.link(self.obj)
                # Identity parent lets parent-inverse matrices retain affine
                # transforms, including shear that object TRS cannot represent.
                self.frame = bpy.data.objects.new('.Modest Bevel Preview Frame',None)
                self.scene.collection.objects.link(self.frame)
                self.obj.parent = self.frame
                self.obj.hide_select = self.obj.hide_render = True
                for mat in self.source.data.materials:
                    self.mesh.materials.append(mat)
            names = tuple(group.name for group in self.source.vertex_groups)
            if tuple(group.name for group in self.obj.vertex_groups) != names:
                self.obj.vertex_groups.clear()
                for name in names:
                    self.obj.vertex_groups.new(name=name)
                self.configuration = None
            if settings!=self.configuration:
                self.obj.modifiers.clear()
                self.clear_transform_references()
                self.array_dependencies.clear()
                self.lattice_dependencies.clear()
                self.armature_dependencies.clear()
                self.shrinkwrap_dependencies.clear()
                for item in settings:
                    mod = self.obj.modifiers.new('Preview '+item['type'],item['type'])
                    for name,value in item['properties'].items():
                        setattr(mod,name,value)
                    if item['reference'] is not None:
                        # A transform-only proxy avoids linking user objects into
                        # the scratch scene or depending on their scene membership.
                        prop,matrix = item['reference']
                        reference = bpy.data.objects.new('.Modest Bevel Transform Reference',None)
                        self.transform_references.append(reference)
                        self.scene.collection.objects.link(reference)
                        reference.parent = self.frame
                        reference.matrix_parent_inverse = Matrix(matrix)
                        reference.matrix_basis = Matrix.Identity(4)
                        setattr(mod,prop,reference)
                    if item['array'] is not None:
                        self.array_dependencies.configure(self.scene,mod,item['array'],self.source)
                    if item['type']=='LATTICE':
                        self.lattice_dependencies.configure(self.scene,mod,item['lattice'])
                    if item['type']=='ARMATURE':
                        self.armature_dependencies.configure(self.scene,mod,item['armature'])
                    if item['shrinkwrap'] is not None:
                        self.shrinkwrap_dependencies.configure(self.scene,mod,item['shrinkwrap'])
                    if item['type']=='NODES':
                        mod.node_group = item['node_group']
                        for name,value in item['inputs'].items():
                            if hasattr(mod, 'properties'):
                                socket = getattr(mod.properties.inputs, name)
                                for prop,setting in value.items():
                                    setattr(socket, prop, setting)
                            else:
                                mod[name] = value
                self.configuration = settings
            self.array_dependencies.refresh(self.source_scene)
            self.lattice_dependencies.refresh(self.source_scene)
            self.armature_dependencies.refresh(self.source_scene)
            self.shrinkwrap_dependencies.refresh(self.source_scene,MAX_PREVIEW_FACES)
            self.obj.matrix_parent_inverse = self.source.matrix_world.copy()
            self.obj.matrix_basis = Matrix.Identity(4)
            self.scene.render.use_simplify = render.use_simplify
            self.scene.render.simplify_subdivision = render.simplify_subdivision
            bm.to_mesh(self.mesh)
            self.mesh.update()
            self.obj.update_tag(refresh={'DATA'})
            layer = self.scene.view_layers[0]
            array_flags={m.as_pointer():m.show_viewport for m in self.obj.modifiers if m.type=='ARRAY'}
            # Even obtaining a depsgraph may evaluate it: keep every Array off
            # until its actual input geometry has passed the budget check.
            for mod in self.obj.modifiers:
                if mod.type=='ARRAY' and bevel_array.needs_budget(mod):mod.show_viewport=False
            with bpy.context.temp_override(scene=self.scene,view_layer=layer):
                depsgraph = bpy.context.evaluated_depsgraph_get()
                def suffix_bound(faces,corners,start):
                    return stack_bound(faces,corners,settings[start:],MAX_PREVIEW_FACES)[0]
                bevel_array.check_budget(self.obj,depsgraph,MAX_PREVIEW_FACES,suffix_bound,array_flags)
                depsgraph.update()
                evaluated = self.obj.evaluated_get(depsgraph)
                mesh = evaluated.to_mesh(preserve_all_data_layers=True,depsgraph=depsgraph)
                try:
                    self.face_count = len(mesh.polygons)
                    yield mesh
                finally:
                    evaluated.to_mesh_clear()
        finally:
            self.last_seconds = perf_counter()-started


def mesh_batches(tool, mesh, order_layer):
    """Gather native tessellation/corner normals in bulk, including face roles."""
    # Keep Blender's tessellation for warped quads, rather than choosing an
    # arbitrary diagonal to avoid the RNA readback cost.
    mesh.calc_loop_triangles()
    count = len(mesh.loop_triangles)
    triangle_loops = np.empty(count*3,dtype=np.int32)
    face_indices = np.empty(count,dtype=np.int32)
    mesh.loop_triangles.foreach_get('loops',triangle_loops)
    mesh.loop_triangles.foreach_get('polygon_index',face_indices)

    def face_values(name):
        values = np.zeros(len(mesh.polygons),dtype=np.int32)
        attr = mesh.attributes.get(name)
        if attr:
            attr.data.foreach_get('value',values)
        return values

    role = face_values(ROLE_LAYER)
    rank = face_values(order_layer)
    visible = (role[face_indices]&HIDDEN)==0
    order = np.lexsort((face_indices,(role[face_indices]&CAP)!=0,rank[face_indices]))
    order = order[visible[order]]
    loops = triangle_loops.reshape(-1,3)[order].ravel()
    faces = face_indices[order]
    loop_vertices = np.empty(len(mesh.loops),dtype=np.int32)
    mesh.attributes['.corner_vert'].data.foreach_get('value',loop_vertices)
    vertices = np.empty(len(mesh.vertices)*3,dtype=np.float32)
    mesh.attributes['position'].data.foreach_get('vector',vertices)
    matrix = np.array(tool.obj.matrix_world,dtype=np.float32)
    positions = vertices.reshape(-1,3)[loop_vertices[loops]]@matrix[:3,:3].T+matrix[:3,3]
    normals = np.empty(len(mesh.loops)*3,dtype=np.float32)
    mesh.corner_normals.foreach_get('vector',normals)
    normal_matrix = np.array(tool.obj.matrix_world.to_3x3().inverted_safe().transposed(),dtype=np.float32)
    normals = normals.reshape(-1,3)[loops]@normal_matrix.T
    normals /= np.maximum(np.linalg.norm(normals,axis=1,keepdims=True),1e-20)
    indices = face_values('material_index')
    colors = np.empty((len(faces),3),dtype=np.float32)
    materials = np.empty((len(faces),2),dtype=np.float32)
    for index in np.unique(indices[faces]):
        source_face = next(p for p in mesh.polygons if p.material_index==index)
        color,material = face_material(tool.obj,source_face)
        mask = indices[faces]==index
        colors[mask],materials[mask] = color,material
    surface = batch_for_shader(tool.preview_shader,'TRIS',{
        'pos':positions,'normal':normals,'baseColor':np.repeat(colors,3,axis=0),
        'materialData':np.repeat(materials,3,axis=0)}) if len(positions) else None

    def tint(flag, exclude=0):
        selected = ((role[faces]&flag)!=0)&((role[faces]&exclude)==0)
        points = positions.reshape(-1,3,3)[selected].reshape(-1,3)
        return batch_for_shader(tool.selection_shader,'TRIS',{'pos':points}) if len(points) else None

    return surface,tint(SPAN,ACTIVE),tint(ACTIVE)

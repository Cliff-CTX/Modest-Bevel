# SPDX-License-Identifier: GPL-3.0-or-later
"""Array-only geometry dependencies and pre-evaluation size checks.

Blender produces the actual fitted count and cap geometry. Python uses conservative
bounds only to decide whether evaluation is within the interactive preview budget.
"""
from math import ceil,isfinite

import bpy
import numpy as np
from mathutils import Matrix,Vector


def unsupported(modifier, source):
    curve=modifier.curve
    if modifier.fit_type=='FIT_CURVE' and curve:
        if curve.type!='CURVE' or curve.data.shape_keys or curve.data.animation_data:
            return 'curve type/animation needs the base-mesh preview'
        if any(m.show_viewport for m in curve.modifiers):
            return 'modified fit curves need the base-mesh preview'
        if any(s.type not in {'POLY','BEZIER'} for s in curve.data.splines):
            return 'NURBS fit curves need the base-mesh preview'
    for cap in (modifier.start_cap,modifier.end_cap):
        if cap and cap!=source:
            if cap.type!='MESH' or cap.data.is_editmode:
                return 'cap must be a mesh outside Edit Mode'
            if any(name.startswith('.modestbevel_mask_') for name in cap.data.attributes.keys()):
                return 'cap is being edited by another bevel'
            if depends_on(cap,source,set()):
                return 'cap dependency needs the base-mesh preview'
    return None


def depends_on(obj, source, visited):
    if obj==source:
        return True
    if obj.as_pointer() in visited:
        return False
    visited.add(obj.as_pointer())
    for mod in obj.modifiers:
        if not mod.show_viewport:
            continue
        # These can hide geometry dependencies in node trees, caches or simulations.
        if mod.type not in {'BEVEL','TRIANGULATE','SMOOTH','DECIMATE','SUBSURF','MIRROR',
                            'SOLIDIFY','ARRAY','WEIGHTED_NORMAL','NORMAL_EDIT','SIMPLE_DEFORM'}:
            return True
        for prop in mod.bl_rna.properties:
            if prop.type=='POINTER':
                value=getattr(mod,prop.identifier)
                if isinstance(value,bpy.types.Object) and depends_on(value,source,visited):
                    return True
    return False


def curve_length_bound(obj):
    # The control polygon bounds a Bezier arc; Poly splines are already linear.
    length=0.
    for spline in obj.data.splines:
        points=spline.bezier_points if spline.type=='BEZIER' else spline.points
        count=len(points) if spline.use_cyclic_u else max(0,len(points)-1)
        for i in range(count):
            a,b=points[i],points[(i+1)%len(points)]
            if spline.type=='BEZIER':
                length+=(a.handle_right-a.co).length+(b.handle_left-a.handle_right).length+(b.co-b.handle_left).length
            else:
                length+=(b.co.to_3d()-a.co.to_3d()).length
    # Frobenius norm is a conservative transform scale bound, including shear.
    scale=sum(v*v for row in obj.matrix_world.to_3x3() for v in row)**.5
    return length*scale


class ArrayDependencies:
    def __init__(self):
        self.objects=[]
        self.data=[]
        self.assignments=[]
        self.proxies={}

    def configure(self, scene, clone, original, source):
        for prop in ('curve','start_cap','end_cap'):
            target=getattr(original,prop)
            if not target or target==source:
                continue
            if prop=='curve' and original.fit_type!='FIT_CURVE':
                continue
            key=(prop=='curve',target.as_pointer())
            if key in self.proxies:
                setattr(clone,prop,self.proxies[key])
                continue
            data=(bpy.data.curves.new('.Modest Bevel Array Curve','CURVE') if prop=='curve'
                  else bpy.data.meshes.new('.Modest Bevel Array Cap'))
            self.data.append(data)
            proxy=bpy.data.objects.new('.Modest Bevel Array '+prop,data)
            self.objects.append(proxy)
            self.proxies[key]=proxy
            scene.collection.objects.link(proxy)
            setattr(clone,prop,proxy)
            self.assignments.append((proxy,target,prop))

    def refresh(self, source_scene):
        for proxy,target,prop in self.assignments:
            old=proxy.data
            if prop=='curve':
                data=target.data.copy()
                # Fitting needs only the path, not display bevel/taper geometry
                # or further user-object dependencies attached to that display.
                data.bevel_object=None
                data.taper_object=None
                data.bevel_depth=0
                data.extrude=0
            else:
                with bpy.context.temp_override(scene=source_scene,view_layer=source_scene.view_layers[0]):
                    deps=bpy.context.evaluated_depsgraph_get()
                    evaluated=target.evaluated_get(deps)
                    data=bpy.data.meshes.new_from_object(evaluated,preserve_all_data_layers=True,depsgraph=deps)
            self.data.append(data)
            proxy.data=data
            proxy.matrix_world=target.matrix_world.copy()
            if prop!='curve':
                names=tuple(g.name for g in target.vertex_groups)
                if tuple(g.name for g in proxy.vertex_groups)!=names:
                    weights=[[(g.group,g.weight) for g in v.groups] for v in data.vertices]
                    proxy.vertex_groups.clear()
                    for name in names:proxy.vertex_groups.new(name=name)
                    for index,groups in enumerate(weights):
                        for group,weight in groups:
                            if group<len(names):proxy.vertex_groups[group].add([index],weight,'REPLACE')
            proxy.update_tag(refresh={'DATA'})
            if old:
                self.remove_data(old)

    def remove_data(self, data):
        self.data.remove(data)
        (bpy.data.curves if isinstance(data,bpy.types.Curve) else bpy.data.meshes).remove(data)

    def clear(self):
        for obj in self.objects:
            bpy.data.objects.remove(obj,do_unlink=True)
        self.objects.clear()
        for data in tuple(self.data):
            self.remove_data(data)
        self.assignments.clear()
        self.proxies.clear()


def count_bound(mod, mesh, source_matrix):
    if mod.fit_type=='FIXED_COUNT':
        return mod.count
    offset=Vector((0,0,0))
    if mod.use_constant_offset:
        offset+=mod.constant_offset_displace
    if mod.use_relative_offset and mesh.vertices:
        coords=np.empty(len(mesh.vertices)*3,dtype=np.float32)
        mesh.vertices.foreach_get('co',coords)
        coords=coords.reshape(-1,3)
        extent=coords.max(axis=0)-coords.min(axis=0)
        for axis in range(3):
            offset[axis]+=mod.relative_offset_displace[axis]*float(extent[axis])
    matrix=Matrix.Translation(offset)
    if mod.use_object_offset and mod.offset_object:
        if abs(source_matrix.determinant())<1e-12:
            raise ValueError('Array offset transform is singular')
        matrix=matrix@source_matrix.inverted()@mod.offset_object.matrix_world
    distance=matrix.translation.length
    length=mod.fit_length
    if mod.fit_type=='FIT_CURVE' and mod.curve:
        length=curve_length_bound(mod.curve)
    if not isfinite(length) or not isfinite(distance):
        raise ValueError('Array fitting has non-finite dimensions')
    if distance<=1e-6:
        # Native Array produces a single copy for a non-translating offset.
        return 1
    # Round up and leave room for native float rounding. This never changes the
    # real fit mode/count, which Blender calculates in its own modifier.
    return max(1,ceil((length+1e-6)/max(1e-12,distance*(1-1e-5)))+2)


def needs_budget(mod):
    return mod.fit_type!='FIXED_COUNT' or mod.start_cap is not None or mod.end_cap is not None


def check_budget(obj, depsgraph, budget, suffix_bound, array_flags):
    modifiers=list(obj.modifiers)
    for index,mod in enumerate(modifiers):
        if mod.type!='ARRAY' or not array_flags[mod.as_pointer()] or not needs_budget(mod):
            continue
        flags=[array_flags[m.as_pointer()] if m.type=='ARRAY' else m.show_viewport
               for m in modifiers[index:]]
        try:
            for m in modifiers[index:]:m.show_viewport=False
            obj.update_tag(refresh={'DATA'});depsgraph.update()
            evaluated=obj.evaluated_get(depsgraph)
            mesh=evaluated.to_mesh(preserve_all_data_layers=True,depsgraph=depsgraph)
            try:
                copies=count_bound(mod,mesh,obj.matrix_world)
                faces,corners=len(mesh.polygons)*copies,len(mesh.loops)*copies
                for cap in (mod.start_cap,mod.end_cap):
                    if cap and cap.data:
                        faces+=len(cap.data.polygons);corners+=len(cap.data.loops)
                if suffix_bound(faces,corners,index+1)>budget:
                    raise ValueError('Array preview too dense; reduce length, count or modifier complexity')
            finally:evaluated.to_mesh_clear()
        finally:
            for m,enabled in zip(modifiers[index:],flags):m.show_viewport=enabled
            obj.update_tag(refresh={'DATA'})

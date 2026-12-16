# SPDX-License-Identifier: GPL-3.0-or-later
"""Disposable snapshots of Lattice cages for native modifier evaluation."""
import bpy
import numpy as np
from mathutils import Matrix


def unsupported(cage):
    if cage is None:
        return None
    if cage.type!='LATTICE':
        return 'Lattice target is not a lattice object'
    if cage.mode=='EDIT':
        return 'Lattice cage is in Edit Mode'
    if any(mod.show_viewport for mod in cage.modifiers):
        return 'Lattice cages with modifiers need the base-mesh preview'
    return None


class LatticeDependencies:
    def __init__(self):
        self.assignments=[]
        self.objects=[]
        self.data=[]
        self.proxies={}
        self.frame=None

    def configure(self, scene, clone, cage):
        if cage is None:
            return
        key=cage.as_pointer()
        if key in self.proxies:
            clone.object=self.proxies[key]
            return
        data=bpy.data.lattices.new('.Modest Bevel Lattice')
        self.data.append(data)
        proxy=bpy.data.objects.new('.Modest Bevel Lattice',data)
        self.objects.append(proxy)
        self.proxies[key]=proxy
        scene.collection.objects.link(proxy)
        if self.frame is None:
            self.frame=bpy.data.objects.new('.Modest Bevel Lattice Frame',None)
            self.objects.append(self.frame)
            scene.collection.objects.link(self.frame)
        proxy.parent=self.frame
        clone.object=proxy
        self.assignments.append((proxy,cage))

    def refresh(self, source_scene):
        if not self.assignments:
            return
        with bpy.context.temp_override(scene=source_scene,view_layer=source_scene.view_layers[0]):
            depsgraph=bpy.context.evaluated_depsgraph_get()
            for proxy,cage in self.assignments:
                evaluated=cage.evaluated_get(depsgraph)
                data=evaluated.data.copy()
                self.data.append(data)
                old=proxy.data
                proxy.data=data
                # Parent inverse stores a full affine matrix without decomposing
                # it into TRS, preserving shear from rotated/scaled parents.
                proxy.matrix_parent_inverse=evaluated.matrix_world.copy()
                proxy.matrix_basis=Matrix.Identity(4)
                # Preserve the evaluated pose while removing copied animation/
                # shape keys so the scratch cage cannot evaluate them a second time.
                coordinates=np.empty(len(data.points)*3,dtype=np.float32)
                data.points.foreach_get('co_deform',coordinates)
                data.animation_data_clear()
                # Evaluated Lattice copies can own a copied Key even when their
                # RNA shape_keys getter is None. Find it by its owning data ID.
                keys=([key for key in bpy.data.shape_keys if key.user==data]
                      if evaluated.data.shape_keys else [])
                for key in keys:
                    if key==cage.data.shape_keys or key==evaluated.data.shape_keys:
                        raise ValueError('Could not isolate Lattice shape keys')
                    bpy.data.batch_remove(ids=(key,))
                if keys:
                    data.points.foreach_set('co_deform',coordinates)
                names=tuple(g.name for g in cage.vertex_groups)
                if tuple(g.name for g in proxy.vertex_groups)!=names:
                    weights=[[(g.group,g.weight) for g in p.groups] for p in data.points]
                    proxy.vertex_groups.clear()
                    for name in names:proxy.vertex_groups.new(name=name)
                    for index,groups in enumerate(weights):
                        for group,weight in groups:
                            if group<len(names):proxy.vertex_groups[group].add([index],weight,'REPLACE')
                proxy.update_tag(refresh={'DATA'})
                self.data.remove(old)
                bpy.data.lattices.remove(old)

    def clear(self):
        for obj in self.objects:
            bpy.data.objects.remove(obj,do_unlink=True)
        self.objects.clear()
        for data in self.data:
            bpy.data.lattices.remove(data)
        self.data.clear()
        self.assignments.clear()
        self.proxies.clear()
        self.frame=None

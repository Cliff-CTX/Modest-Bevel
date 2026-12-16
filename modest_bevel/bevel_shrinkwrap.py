# SPDX-License-Identifier: GPL-3.0-or-later
"""Owned evaluated surface snapshots for native Shrinkwrap modifiers."""
import bpy
from mathutils import Matrix


def depends_on_source(target, source):
    """Follow ID users, including geometry-node/driver references, without scene membership."""
    users=bpy.data.user_map()
    pending=[source,source.data]
    visited=set()
    while pending:
        item=pending.pop()
        if item==target:
            return True
        if item in visited:
            continue
        visited.add(item)
        for user in users.get(item,()):
            if isinstance(user,(bpy.types.Scene,bpy.types.Screen,bpy.types.WorkSpace,
                                bpy.types.Material,bpy.types.World)):
                continue
            if isinstance(user,bpy.types.NodeTree) and user.bl_idname!='GeometryNodeTree':
                continue
            pending.append(user)
    return False


class ShrinkwrapDependencies:
    def __init__(self):
        self.objects=[]
        self.data=[]
        self.assignments=[]
        self.proxies={}
        self.checked=set()
        self.frame=None

    def unsupported(self, modifier, source):
        if modifier.target is None:
            return None
        targets=[modifier.target]
        if modifier.wrap_method=='PROJECT' and modifier.auxiliary_target:
            targets.append(modifier.auxiliary_target)
        for target in targets:
            if target.type!='MESH' or target.data.is_editmode:
                return 'Shrinkwrap target must be a mesh outside Edit Mode'
            if any(name.startswith('.modestbevel_mask_') for name in target.data.attributes.keys()):
                return 'Shrinkwrap target is being edited by another bevel'
            key=(target.as_pointer(),source.as_pointer())
            if key not in self.checked:
                if depends_on_source(target,source):
                    return 'Shrinkwrap target depends on the editable source'
                self.checked.add(key)
        return None

    def configure(self, scene, clone, original):
        if original.target is None:
            return
        if self.frame is None:
            self.frame=bpy.data.objects.new('.Modest Bevel Surface Frame',None)
            self.objects.append(self.frame);scene.collection.objects.link(self.frame)
        for prop in ('target','auxiliary_target'):
            target=getattr(original,prop)
            if target is None or (prop=='auxiliary_target' and original.wrap_method!='PROJECT'):
                continue
            key=target.as_pointer()
            if key in self.proxies:
                setattr(clone,prop,self.proxies[key])
                continue
            data=bpy.data.meshes.new('.Modest Bevel Surface')
            self.data.append(data)
            proxy=bpy.data.objects.new('.Modest Bevel Surface',data)
            self.objects.append(proxy);scene.collection.objects.link(proxy)
            proxy.parent=self.frame
            self.proxies[key]=proxy
            setattr(clone,prop,proxy)
            self.assignments.append((proxy,target))

    def refresh(self, source_scene, budget):
        if not self.assignments:
            return
        with bpy.context.temp_override(scene=source_scene,view_layer=source_scene.view_layers[0]):
            depsgraph=bpy.context.evaluated_depsgraph_get()
            for proxy,target in self.assignments:
                evaluated=target.evaluated_get(depsgraph)
                if evaluated.type!='MESH':
                    raise ValueError('Shrinkwrap target has no evaluated mesh')
                self.check_size(evaluated.data,budget)
                data=bpy.data.meshes.new_from_object(evaluated,preserve_all_data_layers=True,depsgraph=depsgraph)
                self.data.append(data)
                self.check_size(data,budget)
                old=proxy.data;proxy.data=data
                proxy.matrix_parent_inverse=evaluated.matrix_world.copy()
                proxy.matrix_basis=Matrix.Identity(4)
                proxy.update_tag(refresh={'DATA','OBJECT'})
                self.data.remove(old);bpy.data.meshes.remove(old)

    @staticmethod
    def check_size(mesh,budget):
        if len(mesh.polygons)>budget or len(mesh.vertices)>4*budget:
            raise ValueError('Shrinkwrap target too dense for interactive preview')

    def clear(self):
        for obj in self.objects:
            bpy.data.objects.remove(obj,do_unlink=True)
        self.objects.clear()
        for data in self.data:
            bpy.data.meshes.remove(data)
        self.data.clear()
        self.assignments.clear()
        self.proxies.clear()
        self.checked.clear()
        self.frame=None

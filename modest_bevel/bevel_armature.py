# SPDX-License-Identifier: GPL-3.0-or-later
"""Frozen native Armature poses for modifier previews, without user-rig dependencies."""
import bpy
from mathutils import Matrix


def unsupported(rig):
    if rig is None:
        return None
    if rig.type!='ARMATURE':
        return 'Armature target is not a rig'
    if rig.mode=='EDIT':
        return 'Armature is in Edit Mode'
    if any(b.bbone_segments>1 for b in rig.data.bones):
        return 'Bendy Bone rigs need the base-mesh preview'
    return None


class ArmatureDependencies:
    def __init__(self):
        self.objects=[]
        self.data=[]
        self.assignments=[]
        self.proxies={}
        self.frame=None

    def configure(self, scene, clone, rig):
        if rig is None:
            return
        key=rig.as_pointer()
        if key in self.proxies:
            clone.object=self.proxies[key]
            return
        if self.frame is None:
            self.frame=bpy.data.objects.new('.Modest Bevel Rig Frame',None)
            self.objects.append(self.frame);scene.collection.objects.link(self.frame)
        data=rig.data.copy();data.animation_data_clear();self.data.append(data)
        proxy=bpy.data.objects.new('.Modest Bevel Rig',data)
        self.objects.append(proxy);scene.collection.objects.link(proxy)
        proxy.parent=self.frame
        self.proxies[key]=proxy
        clone.object=proxy
        if proxy.pose is None:
            # Blender builds pose channels lazily. Initialize the private rig
            # with all mesh modifiers off, before any potentially large Array
            # is allowed to evaluate its not-yet-populated input mesh.
            owner=clone.id_data
            flags=[(mod,mod.show_viewport) for mod in owner.modifiers]
            try:
                for mod,_ in flags:mod.show_viewport=False
                with bpy.context.temp_override(scene=scene,view_layer=scene.view_layers[0]):
                    bpy.context.evaluated_depsgraph_get().update()
            finally:
                for mod,enabled in flags:mod.show_viewport=enabled
        if proxy.pose is None:
            raise ValueError('Armature pose snapshot could not be initialized')
        targets={}
        for bone in proxy.pose.bones:
            target=bpy.data.objects.new('.Modest Bevel Bone Pose',None)
            self.objects.append(target);scene.collection.objects.link(target)
            target.parent=self.frame
            constraint=bone.constraints.new('COPY_TRANSFORMS')
            constraint.target=target;constraint.owner_space='POSE';constraint.target_space='WORLD'
            constraint.mix_mode='REPLACE';constraint.remove_target_shear=False
            targets[bone.name]=target
        self.assignments.append((proxy,rig,targets))

    def refresh(self, source_scene):
        if not self.assignments:
            return
        with bpy.context.temp_override(scene=source_scene,view_layer=source_scene.view_layers[0]):
            depsgraph=bpy.context.evaluated_depsgraph_get()
            for proxy,rig,targets in self.assignments:
                evaluated=rig.evaluated_get(depsgraph)
                if any(b.bbone_segments>1 for b in evaluated.data.bones):
                    raise ValueError('Bendy Bone rigs need the base-mesh preview')
                if set(targets)!=set(b.name for b in evaluated.pose.bones):
                    raise ValueError('Rig definition changed; refresh the preview through another editor')
                changed=False
                if proxy.matrix_parent_inverse!=evaluated.matrix_world:
                    proxy.matrix_parent_inverse=evaluated.matrix_world.copy()
                    proxy.matrix_basis=Matrix.Identity(4)
                    changed=True
                if proxy.data.pose_position!=evaluated.data.pose_position:
                    proxy.data.pose_position=evaluated.data.pose_position
                    changed=True
                for bone in evaluated.pose.bones:
                    rest=proxy.data.bones[bone.name]
                    for prop in ('use_deform','head_radius','tail_radius','envelope_distance',
                                 'envelope_weight','use_envelope_multiply'):
                        value=getattr(bone.bone,prop)
                        if getattr(rest,prop)!=value:
                            setattr(rest,prop,value)
                            changed=True
                    target=targets[bone.name]
                    # Snapshot the already evaluated pose, including IK/constraints.
                    # Full affine matrices keep parent-induced shear intact.
                    # The target's world matrix represents armature-local pose
                    # space. Copy into POSE space directly, avoiding a needless
                    # rig-world/inverse round trip and its skinning precision loss.
                    if target.matrix_parent_inverse!=bone.matrix:
                        target.matrix_parent_inverse=bone.matrix.copy()
                        target.matrix_basis=Matrix.Identity(4)
                        target.update_tag(refresh={'OBJECT'})
                        changed=True
                if changed:
                    proxy.update_tag(refresh={'OBJECT','DATA'})

    def clear(self):
        for obj in self.objects:
            bpy.data.objects.remove(obj,do_unlink=True)
        self.objects.clear()
        for data in self.data:
            bpy.data.armatures.remove(data)
        self.data.clear()
        self.assignments.clear()
        self.proxies.clear()
        self.frame=None

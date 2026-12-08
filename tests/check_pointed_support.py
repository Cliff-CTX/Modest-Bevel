"""Run in factory-startup background Blender to exercise native bevel endpoints."""
import math
import sys

import bmesh
import bpy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from modest_bevel import edge_bevel
def fixture(gap):
    vs=[(r*math.cos(i*math.pi/8),y,r*math.sin(i*math.pi/8)) for r,y in [(1,-.6),(1.1,0),(1,.6)] for i in range(16)]
    fs=[(a+i,a+16+i,a+16+(i+1)%16,a+(i+1)%16) for a in (0,16) for i in range(16)]
    mesh=bpy.data.meshes.new('ring')
    mesh.from_pydata(vs,[],fs)
    obj=bpy.data.objects.new('ring',mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active=obj
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_mode(type='EDGE')
    bpy.ops.mesh.select_all(action='DESELECT')
    bm=bmesh.from_edit_mesh(mesh)
    bm.verts.ensure_lookup_table()
    for i in (0,1,2+gap,3+gap):
        bm.edges.get((bm.verts[16+i],bm.verts[17+i])).select_set(True)
    bmesh.update_edit_mesh(mesh)
    return mesh

class Settings:
    edge_bevel_end_cap = 'NATIVE'
    def params(self):
        return dict(offset=.1, segments=self.segments, affect='EDGES', clamp_overlap=True)


for gap in (1, 2):
    for segments in (1, 3):
        for width in (0, .05, .4):
            mesh = fixture(gap)
            settings = Settings()
            settings.segments = segments
            settings.miter_offset = width
            assert edge_bevel.LiveBevel.apply_geometry(settings, bpy.context) == {'FINISHED'}
            bm = bmesh.from_edit_mesh(mesh)
            def position(v):
                return tuple(round(x, 5) for x in v.co)
            points = {position(v) for v in bm.verts}
            if not width:
                original = points
                face_count = len(bm.faces)
            else:
                assert original <= points
                assert len(bm.faces) == face_count + 16, (len(bm.faces), face_count)
                assert all(f.calc_area() > 0 for f in bm.faces)
                tips = sorted((math.atan2(v.co.z,v.co.x),v) for v in bm.verts
                              if abs(v.co.y)<1e-6 and 2 < math.atan2(v.co.z,v.co.x)/(math.pi/8) < 2+gap
                              and position(v) not in original)
                assert len(tips)==2
                for angle,tip in tips:
                    quads = [f for f in tip.link_faces if len(f.verts)==4 and
                             any(position(v) not in original and abs(v.co.y)>.1 for v in f.verts)]
                    assert len(quads)==2
                    # The left support must stay attached to the left run.
                    for f in quads:
                        v = next(v for v in f.verts if abs(v.co.y)>.1)
                        assert (math.atan2(v.co.z,v.co.x) < angle) == (tip == tips[0][1])
                if gap==1 and width==.4:
                    assert 'clamped' in settings.support_note
                    assert bm.edges.get((tips[0][1],tips[1][1])) is not None
            bpy.ops.object.mode_set(mode='OBJECT')
print('POINTED SUPPORT PASSED')

for width in (0, .05):
    for segments in (3, 4):
        for style in ('NATIVE', 'FACE', 'QUADS'):
            mesh = fixture(1)
            settings = Settings()
            settings.segments = segments
            settings.edge_bevel_end_cap = style
            settings.miter_offset = width
            edge_bevel.LiveBevel.apply_geometry(settings, bpy.context)
            bm = bmesh.from_edit_mesh(mesh)
            positions = sorted(tuple(round(c, 5) for c in v.co) for v in bm.verts)
            triangles = sum(len(f.verts) == 3 for f in bm.faces)
            if style == 'NATIVE':
                original = positions
                faces = len(bm.faces)
                assert triangles == 4 * segments
            else:
                assert positions == original, (width, segments, style)
                removed = segments-1 if style == 'FACE' else segments//2
                assert len(bm.faces) == faces-4*removed, (style, width, len(bm.faces), faces)
                assert triangles == (0 if style == 'FACE' else 4*(segments%2))
            bpy.ops.object.mode_set(mode='OBJECT')
print('END CAPS PASSED')


# Ordinary cube endpoints close across their original planar end faces.
for segments in (1, 3):
    for width in (0, .05, .3):
        bpy.ops.mesh.primitive_cube_add()
        obj = bpy.context.object
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_mode(type='EDGE')
        bpy.ops.mesh.select_all(action='DESELECT')
        bm = bmesh.from_edit_mesh(obj.data)
        edge = next(e for e in bm.edges if all(v.co.x < -.9 and v.co.z > .9 for v in e.verts))
        edge.select_set(True)
        bmesh.update_edit_mesh(obj.data)
        settings = Settings()
        settings.segments = segments
        settings.miter_offset = width
        edge_bevel.LiveBevel.apply_geometry(settings,bpy.context)
        bm = bmesh.from_edit_mesh(obj.data)
        points = {tuple(round(c,5) for c in v.co) for v in bm.verts}
        if not width:
            original = points
            base_faces = len(bm.faces)
        else:
            assert original <= points
            assert len(bm.faces)==base_faces+4,(segments,width,len(bm.faces),base_faces)
            for y in (-1,1):
                supports = [e for e in bm.edges if all(abs(v.co.y-y)<1e-5 for v in e.verts)
                            and all(tuple(round(c,5) for c in v.co) not in original for v in e.verts)]
                assert len(supports)==1,(segments,width,y,len(supports))
            assert all(e.is_manifold for e in bm.edges)
            assert all(f.calc_area()>0 for f in bm.faces)
        bpy.ops.object.mode_set(mode='OBJECT')
print('ORDINARY SUPPORT ENDS PASSED')

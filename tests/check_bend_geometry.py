"""Run in background Blender: circular-path bend, cap orientation and UV parity."""
import math
import sys
from pathlib import Path

import bpy
import bmesh
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
bpy.ops.preferences.addon_enable(module='modest_bevel')
from modest_bevel import polygon_bevel as poly
from modest_bevel.bevel_bend import frames

rna = bpy.ops.mesh.modestbevel_polygon_bevel.get_rna_type()
defaults = [rna.properties[name].default for name in poly.InsetOptions.__annotations__]


for individual in (False, True):
    for angle in (0., math.pi/2, -math.pi/2, math.pi, 2*math.pi):
        for length in (2., -2.):
            bm = bmesh.new()
            bmesh.ops.create_grid(bm, x_segments=3, y_segments=3, size=1)
            uv = bm.loops.layers.uv.new('UVMap')
            for f in bm.faces:
                for loop in f.loops:
                    loop[uv].uv = loop.vert.co.xy
            bm.normal_update()
            caps = list(bm.faces)
            groups = frames(caps, individual)
            options = defaults.copy()
            options[6:10] = .1, .25, .4, -.3
            options[17] = .2
            options[26:28] = angle, .3
            straight = bm.copy()
            straight_caps = list(straight.faces)
            unbent = options.copy()
            unbent[26] = 0.
            poly.bevel(straight, straight_caps, .05, length, individual, 8, unbent)
            status = []
            poly.bevel(bm, caps, .05, length, individual, 8, options, status)
            assert not status, (individual, angle, length, status)
            for faces, origin, normal, tangent in groups:
                vertices = {v for f in faces for v in f.verts}
                actual = sum((v.co for v in vertices), Vector()) / len(vertices)
                radial = Quaternion(normal, .3) @ tangent
                expected = origin + (normal*length if not angle else
                    normal*(length*math.sin(angle)/angle) + radial*(length*(1-math.cos(angle))/angle))
                assert (actual-expected).length < 1e-4, (actual, expected)
                expected_normal = Quaternion(normal.cross(radial), angle) @ normal
                assert all(f.normal.dot(expected_normal) > .9999 for f in faces)
            assert (len(bm.verts), len(bm.faces)) == (len(straight.verts), len(straight.faces))
            def uvs(mesh):
                layer = mesh.loops.layers.uv.active
                return sorted(tuple(round(x, 6) for x in loop[layer].uv) for f in mesh.faces for loop in f.loops)
            assert uvs(bm) == uvs(straight), 'Bending must retain native UV interpolation'
            bm.free()
            straight.free()

# A shared 90-degree arc across unequal stage lengths stays circular, then an
# unbent downstream stage follows the turned cap without changing its length.
bm = bmesh.new()
bmesh.ops.create_grid(bm,x_segments=2,y_segments=2,size=1)
bm.normal_update()
caps = list(bm.faces)
_, origin, normal, tangent = frames(caps,False)[0]
direction = .3
radial = Quaternion(normal,direction) @ tangent
for length, angle in ((2.,math.pi/3),(1.,math.pi/6),(1.,0.)):
    options = defaults.copy()
    options[26:28] = angle,direction
    poly.bevel(bm,caps,0.,length,False,8,options)
cap_vertices = {v for f in caps for v in f.verts}
center = sum((v.co for v in cap_vertices),Vector())/len(cap_vertices)
expected = origin + (normal+radial)*(3/(math.pi/2)) + radial
assert (center-expected).length < 1e-4, (center,expected)
assert caps[0].normal.dot(radial) > .9999
bm.free()

print('BEND GEOMETRY PASSED', flush=True)

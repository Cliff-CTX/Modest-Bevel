"""Run in background Blender: cached replay must match a fresh native replay."""
import sys
from pathlib import Path

import bpy
import bmesh
from mathutils.kdtree import KDTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
bpy.ops.preferences.addon_enable(module='modest_bevel')
from modest_bevel import polygon_bevel as poly
from modest_bevel.bevel_replay import ReplayPrefix


def assert_equivalent(actual, expected):
    assert (len(actual.verts),len(actual.edges),len(actual.faces)) == (len(expected.verts),len(expected.edges),len(expected.faces))
    b_indices = {v:i for i,v in enumerate(expected.verts)}
    tree = KDTree(len(expected.verts))
    for v,i in b_indices.items():
        tree.insert(v.co,i)
    tree.balance()
    a_indices = {}
    for v in actual.verts:
        _, index, distance = tree.find(v.co)
        assert distance < 1e-5, ('Geometry mismatch',distance)
        a_indices[v] = index
    a_uv, b_uv = actual.loops.layers.uv.active, expected.loops.layers.uv.active
    # BMesh copies retain single-precision coordinates; use a geometric
    # tolerance rather than rounding values on opposite sides of a boundary.
    def key(face, indices):
        values = tuple(indices[v] for v in face.verts)
        return min(values[i:]+values[:i] for i in range(len(values)))
    expected_faces = {key(f,b_indices):f for f in expected.faces}
    for a in actual.faces:
        b = expected_faces[key(a,a_indices)]
        assert (a.material_index,a.smooth) == (b.material_index,b.smooth)
        uv_by_vertex = {b_indices[loop.vert]:loop[b_uv].uv for loop in b.loops}
        assert all((loop[a_uv].uv-uv_by_vertex[a_indices[loop.vert]]).length < 1e-5 for loop in a.loops)


original = bmesh.new()
bmesh.ops.create_grid(original, x_segments=2, y_segments=2, size=1)
uv = original.loops.layers.uv.new('UVMap')
for face in original.faces:
    face.select_set(True)
    for loop in face.loops:
        loop[uv].uv = loop.vert.co.xy
rna = bpy.ops.mesh.modestbevel_polygon_bevel.get_rna_type()
options = tuple(rna.properties[name].default for name in poly.InsetOptions.__annotations__)
options = (*options[:26], .15, .2)
cache = ReplayPrefix()
calls = [0]


def measured(*args):
    calls[0] += 1
    return poly.bevel(*args)


try:
    for individual in (False, True):
        stages = [(.02, .15, 3, individual, options, True),
                  (-.01, .1, 4, individual, options, True),
                  (.015, .2, 2, individual, options, True)]
        for prefix_count in (1, 2, 2, 1):
            expected = original.copy()
            caps = poly.selected(expected)
            for inset, shift, segments, grouped, opts, _ in stages:
                poly.bevel(expected, caps, inset, shift, grouped, segments, opts)
            actual, caps, _ = cache.copy(original, stages[:prefix_count], poly.selected, measured)
            before = calls[0]
            repeated, _, _ = cache.copy(original, stages[:prefix_count], poly.selected, measured)
            repeated.free()
            assert calls[0] == before, 'Unchanged prefixes should not replay'
            for inset, shift, segments, grouped, opts, _ in stages[prefix_count:]:
                poly.bevel(actual, caps, inset, shift, grouped, segments, opts)
            assert_equivalent(actual, expected)
            actual.free()
            expected.free()
        cache.clear()
finally:
    cache.clear()
    original.free()

print('REPLAY PREFIX PASSED', flush=True)

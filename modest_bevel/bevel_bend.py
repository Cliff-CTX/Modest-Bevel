# SPDX-License-Identifier: GPL-3.0-or-later
"""Curve native inset/extrude rings without replacing their topology or UV data."""
from math import sin

from mathutils import Quaternion, Vector


def activation_segments(segments, angle, previous_angle, minimum, *, reset=False):
    """First bend supplies curvature; explicit reductions stay under user control."""
    if reset:
        return 1
    return max(segments, minimum) if angle and not previous_angle else segments


def frames(caps, individual):
    pending = set(caps)
    result = []
    while pending:
        first = next(face for face in caps if face in pending)
        pending.remove(first)
        group = [first]
        if not individual:
            for face in group:
                for edge in face.edges:
                    for other in edge.link_faces:
                        if other in pending:
                            pending.remove(other)
                            group.append(other)
        vertices = {v for f in group for v in f.verts}
        origin = sum((v.co for v in vertices), Vector()) / len(vertices)
        normal = sum((f.normal * f.calc_area() for f in group), Vector())
        if not normal.length_squared:
            return []
        normal.normalize()
        loop = group[0].loops[0]
        tangent = loop.link_loop_next.vert.co - loop.vert.co
        tangent -= normal * tangent.dot(normal)
        if not tangent.length_squared:
            return []
        tangent.normalize()
        result.append((group, origin, normal, tangent))
    return result


def bend(groups, walls, segments, length, angle, direction):
    if not angle:
        return True
    if abs(length) < 1e-10 or not groups:
        return False
    wall_edges = {e for f in walls if f.is_valid for e in f.edges}
    positions = {}
    for faces, origin, normal, tangent in groups:
        radial = Quaternion(normal, direction) @ tangent
        rotation_axis = normal.cross(radial).normalized()
        caps = {v for f in faces if f.is_valid for v in f.verts}
        mapped = {}
        for tip in caps:
            starts = [e for e in tip.link_edges if e in wall_edges and e.other_vert(tip) not in caps]
            if not starts:  # Interior vertices of a connected cap move with the cap.
                continue
            if len(starts) != 1:
                return False
            incoming = starts[0]
            rail = [tip, incoming.other_vert(tip)]
            while len(rail) < segments + 1:
                current = rail[-1]
                adjacent = set(incoming.link_faces)
                onward = [e for e in current.link_edges if e in wall_edges and e != incoming
                          and adjacent.isdisjoint(e.link_faces)]
                if len(onward) != 1:
                    return False
                incoming = onward[0]
                rail.append(incoming.other_vert(current))
            base = rail[-1].co.copy()
            for vertex in rail:
                t = max(0., min(1., (vertex.co-base).dot(normal)/length))
                mapped[vertex] = t
        if not mapped:
            return False
        mapped.update((v, 1.) for v in caps)
        for vertex, t in mapped.items():
            theta = angle*t
            offset = vertex.co-origin-normal*(length*t)
            center = origin + normal*(length*sin(theta)/angle) + radial*(length*2*sin(theta/2)**2/angle)
            positions[vertex] = center + Quaternion(rotation_axis, theta) @ offset
    for vertex, position in positions.items():
        vertex.co = position
    return True

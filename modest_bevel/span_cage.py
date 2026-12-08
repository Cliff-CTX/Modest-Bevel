"""Shape native bevel wall rails using the selected stage boundaries as a cage."""
from bisect import bisect_right
from math import fsum
from mathutils import Quaternion, Vector


def twist_span(caps, rails, fractions, angle):
    by_tip = {r[-1]:r for r in rails}
    pending = set(caps)
    while pending:
        group = [pending.pop()]
        for face in group:
            for edge in face.edges:
                for other in edge.link_faces:
                    if other in pending:
                        pending.remove(other)
                        group.append(other)
        vertices = {v for f in group for v in f.verts}
        region = [by_tip[v] for v in vertices if v in by_tip]
        normals = [f.normal * f.calc_area() for f in group]
        axis = Vector([fsum(n[i] for n in normals) for i in range(3)])
        if not region or not axis.length_squared:
            continue
        axis.normalize()
        for j, fraction in enumerate(fractions, 1):
            ring = [r[j] for r in region]
            pivot = Vector([fsum(v.co[i] for v in ring)/len(ring) for i in range(3)])
            rotation = Quaternion(axis, angle*fraction)
            for v in vertices if j == len(fractions) else ring:
                v.co = pivot + rotation @ (v.co-pivot)


def spaced_position(u, spacing, center):
    u = u/(u+(1-u)*4**(-spacing))
    x = 2*u-1
    return .5*(1+x/(abs(x)+(1-abs(x))*4**center))


def smooth_span(caps, walls, counts, strength, spacing, center, bias, twist=0., resets=None):
    cap = {v for f in caps for v in f.verts}
    bands = sum(counts)
    rails = []
    used = set()
    for edge in {e for f in walls for e in f.edges}:
        a, b = edge.verts
        if (a in cap) == (b in cap):
            continue
        tip, current = (a, b) if a in cap else (b, a)
        rail = [tip, current]
        incoming = edge
        while len(rail) <= bands:
            # Across a quad strip the opposite edge at a vertex is the only
            # continuation that does not share a face with the incoming edge.
            neighbors = set(incoming.link_faces)
            onward = [e for e in current.link_edges if e != incoming and
                      neighbors.isdisjoint(e.link_faces)]
            if len(onward) != 1:
                return False
            incoming = onward[0]
            current = incoming.other_vert(current)
            rail.append(current)
        if any(v in used for v in rail[1:-1]) or len(set(rail)) != len(rail):
            return False
        used.update(rail[1:-1])
        rails.append(rail[::-1])
    if not rails:
        return False

    boundaries = [0]
    lengths = []
    for n in counts:
        lo = boundaries[-1]
        hi = lo+n
        boundaries.append(hi)
        # One shared distance parameter keeps corresponding rings together.
        length = sum((r[hi].co-r[lo].co).length for r in rails)/len(rails)
        lengths.append(length)
    # A fixed epsilon disappears when added to a much longer previous stage.
    # Keep every interval distinct even after the normalized spacing transform.
    minimum_interval = max(1e-12, fsum(lengths)*1e-12)
    knots = [0.]
    for length in lengths:
        knots.append(knots[-1]+max(length, minimum_interval))
    samples = []
    fractions = []
    resets = resets or {}
    # Map each remaining suffix continuously from its unchanged boundary to the
    # cap when a later selection removes one or both spacing contributions.
    origin = mapped_origin = 0.
    base_spacing, base_center = spacing, center
    twist_stop = 1.
    for i, n in enumerate(counts):
        start = knots[i]/knots[-1]
        if i in (resets.get('L'), resets.get('C')):
            start_value = spaced_position(start, spacing, center)
            mapped_origin += (1-mapped_origin)*(start_value-origin)/(1-origin)
            spacing = 0. if i >= resets.get('L',len(counts)) else base_spacing
            center = 0. if i >= resets.get('C',len(counts)) else base_center
            origin = spaced_position(start, spacing, center)
        if i == resets.get('T'):
            twist_stop = mapped_origin + (1-mapped_origin)*(spaced_position(start, spacing, center)-origin)/(1-origin)
        for j in range(n):
            u = (knots[i]+(knots[i+1]-knots[i])*j/n)/knots[-1]
            u = mapped_origin + (1-mapped_origin)*(spaced_position(u, spacing, center)-origin)/(1-origin)
            distance = u*knots[-1]
            k = min(len(counts)-1, max(0, bisect_right(knots,distance)-1))
            t = (distance-knots[k])/(knots[k+1]-knots[k])
            corner = k if t < .5 else k+1
            radius = (.5*min(knots[corner]-knots[corner-1],knots[corner+1]-knots[corner])
                      if 0 < corner < len(counts) else 0.)
            delta = distance-knots[corner]
            # A quadratic corner roundover, tangent to both neighboring spans.
            weight = (strength*max(0.,1-abs(delta)/radius)**2*radius*.25
                      if radius else 0.)
            # The join itself belongs to the preceding stage.
            stage = i if j else max(0,i-1)
            if stage >= resets.get('S',len(counts)):
                weight = 0.
            if stage < resets.get('F',len(counts)):
                weight *= 1-max(0., (1-2*u)*bias, (2*u-1)*-bias)
            samples.append((k,t,corner,weight))
            if twist and len(samples) > 1:
                fractions.append(min(u,twist_stop))
    interior_samples = samples[1:]
    for rail in rails:
        points = [rail[idx].co.copy() for idx in boundaries]
        for v,(k,t,c,w) in zip(rail[1:-1], interior_samples):
            pos = points[k].lerp(points[k+1],t)
            if w:
                pos += w*((points[c+1]-points[c])/(knots[c+1]-knots[c]) -
                          (points[c]-points[c-1])/(knots[c]-knots[c-1]))
            v.co = pos
    if twist:
        twist_span(caps, rails, [*fractions, twist_stop], twist)
    return True

# SPDX-License-Identifier: GPL-3.0-or-later
"""Public built-in polylines, with drawing state owned by the bevel preview."""
from contextlib import contextmanager

import gpu


def edit_wire_color(context):
    # Theme colors are COLOR_GAMMA; POST_VIEW output is scene-linear.
    rgb = context.preferences.themes[0].view_3d.wire_edit
    return (*(c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4 for c in rgb),1.)


def line_projection(projection, view_distance, perspective='PERSP'):
    """Blender 5.2.3 GPU_polygon_offset_calc, unit offset used by edit edges.

    Only clip Z changes. This is projection-dependent, unlike a fixed NDC
    subtraction that becomes excessive as the view zooms out.
    """
    result = projection.copy()
    if projection[3][3] > .5:
        if perspective == 'CAMERA':
            view_distance = 1/max(abs(projection[0][0]),abs(projection[1][1]))
        offset = 5e-6 * view_distance
    else:
        offset = -.00125 * projection[2][3]
    result[2][3] -= offset
    return result


@contextmanager
def line_depth(region_data):
    """Change only the line pass; restore projection even after a draw failure."""
    with gpu.matrix.push_pop_projection():
        projection = line_projection(gpu.matrix.get_projection_matrix(),
                                     region_data.view_distance,region_data.view_perspective)
        gpu.matrix.load_projection_matrix(projection)
        yield


def bind_lines(shader, viewport, width, smooth):
    shader.bind()
    shader.uniform_float('viewportSize',viewport)
    shader.uniform_float('lineWidth',width)
    shader.uniform_bool('lineSmooth',smooth)

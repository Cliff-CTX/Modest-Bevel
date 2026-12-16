"""Compare real preview pixels with native applied faces in a disposable GUI session."""
import os
import sys
import tempfile
import traceback
from pathlib import Path

import bpy
import bmesh
import OpenImageIO as oiio
import numpy as np
from mathutils import Quaternion, Vector
from bpy_extras.view3d_utils import location_3d_to_region_2d

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
cases = [('MATCAP', 'metal_bronze.exr', 'PERSP'), ('MATCAP', 'basic_grey.exr', 'ORTHO'),
         ('MATCAP', 'metal_bronze.exr', 'NOSPEC'),
         ('STUDIO', 'paint.sl', 'PERSP'), ('STUDIO', 'paint.sl', 'WORLD'),
         ('FLAT', '', 'PERSP'), ('STUDIO', 'paint.sl', 'MATERIAL')]
results = []


def pixels():
    path = str(Path(tempfile.gettempdir()) / f'modest-shading-{os.getpid()}.png')
    bpy.ops.screen.screenshot(filepath=path)
    image = oiio.ImageInput.open(path)
    data = image.read_image()
    image.close()
    Path(path).unlink()
    samples = []
    for point in points:
        uv = location_3d_to_region_2d(region, area.spaces.active.region_3d, Vector(point))
        x, y = round(region.x + uv.x), data.shape[0] - 1 - round(region.y + uv.y)
        samples.append(data[y-2:y+3, x-2:x+3, :3].mean(axis=(0, 1)))
    return np.array(samples)


def context():
    return bpy.context.temp_override(window=window, area=area, region=region)


def begin():
    global tool, points
    from modest_bevel import polygon_bevel as poly
    mode, light, variant = cases[len(results)]
    with context():
        if bpy.context.object and bpy.context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.ops.mesh.primitive_cube_add()
        obj = bpy.context.object
        if variant == 'MATERIAL':
            mat = bpy.data.materials.new('Shading regression')
            mat.diffuse_color = (.3,.5,.7,1)
            mat.roughness, mat.metallic = .45, .2
            obj.data.materials.append(mat)
        for v in obj.data.vertices:
            v.co.x *= 7
            v.co.y *= 7
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.context.tool_settings.mesh_select_mode = (False, False, True)
        bm = bmesh.from_edit_mesh(obj.data)
        for f in bm.faces:
            f.select_set(all(v.co.z > 0 for v in f.verts))
        bm.select_flush_mode()
        bmesh.update_edit_mesh(obj.data)
        rv = area.spaces.active.region_3d
        rv.view_rotation = Quaternion((.73225689, .56317353, -.23344904, -.30354083))
        rv.view_location = (-12.66377, 21.25072, 17.60259)
        rv.view_distance = 160.66777
        rv.view_perspective = 'ORTHO' if variant == 'ORTHO' else 'PERSP'
        sh = area.spaces.active.shading
        sh.light = mode
        if light:
            sh.studio_light = light
        sh.show_shadows = sh.show_cavity = False
        sh.show_specular_highlight = variant != 'NOSPEC'
        sh.show_backface_culling = False
        sh.show_xray = False
        # Native Edit Mode face tint is a separate overlay, not surface lighting.
        area.spaces.active.overlay.show_faces = False
        sh.color_type = 'MATERIAL' if variant == 'MATERIAL' else 'SINGLE'
        sh.single_color = (.8, .8, .8)
        sh.use_world_space_lighting = variant == 'WORLD'
        sh.studiolight_rotate_z = .7 if variant == 'WORLD' else 0
        bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')
        tool = next(iter(poly._sessions.values()))
        tool.shift = 15.58906
        tool.refresh_shape()
        window.cursor_warp(region.x+40,region.y+40)
        camera = rv.view_rotation @ Vector((0, 0, rv.view_distance)) + rv.view_location
        points = [(7 if camera.x > 0 else -7, 0, 8),
                  (0, 7 if camera.y > 0 else -7, 8), (2, 1, 16.58906)]
        area.tag_redraw()
    return preview


def preview():
    global before
    with context():
        before = pixels()
        tool.finish(bpy.context, True)
        bm=bmesh.from_edit_mesh(bpy.context.object.data)
        for f in bm.faces:f.select_set(False)
        bm.select_flush_mode();bmesh.update_edit_mesh(bpy.context.object.data)
        area.tag_redraw()
    return applied


def applied():
    with context():
        after = pixels()
    error = float(abs(before-after).max())
    results.append((cases[len(results)], error))
    print('SHADING', results[-1], flush=True)
    if error > .045:
        print('Preview',before.tolist(),'Native',after.tolist(),flush=True)
    if len(results) < len(cases):
        return begin
    assert max(error for _, error in results) < .045, results
    print('PREVIEW SHADING PASSED', flush=True)
    os._exit(0)


next_step = None


def tick():
    global window, area, region, next_step
    try:
        if not globals().get('dismissed',False):
            globals()['dismissed']=True
            w=bpy.context.window_manager.windows[0]
            w.event_simulate(type='ESC',value='PRESS')
            w.event_simulate(type='ESC',value='RELEASE')
            return .4
        if next_step is None:
            window = bpy.context.window_manager.windows[0]
            area = next(a for a in window.screen.areas if a.type == 'VIEW_3D')
            region = next(r for r in area.regions if r.type == 'WINDOW')
            with context():
                bpy.ops.preferences.addon_enable(module='modest_bevel')
                prefs = bpy.context.preferences.addons['modest_bevel'].preferences
                prefs.automatic_update_checks = False
                prefs.polygon_bevel_surface_tint = (1, 1, 1)
                prefs.polygon_bevel_surface_brightness = 1
                prefs.polygon_bevel_hidden_opacity = 0
            next_step = begin
        else:
            next_step = next_step()
        return .6
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)


bpy.app.timers.register(tick, first_interval=1)

"""Disposable GPU regression: stable surface priority, unchanged depth/geometry."""
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy
import bmesh
import gpu
from mathutils import Matrix

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly
    bpy.context.preferences.addons['modest_bevel'].preferences.automatic_update_checks = False
    bm = bmesh.new()
    layer = bm.faces.layers.int.new(poly.PREVIEW_ORDER_LAYER)
    # Create the newer, dark face first. Stage priority must override native
    # primitive order. The other face is microscopically tilted through it.
    coords = [(-.8,-.8,0),(.8,-.8,0),(.8,.8,0),(-.8,.8,0)]
    new = bm.faces.new([bm.verts.new(co) for co in reversed(coords)])
    new[layer] = 2
    old = bm.faces.new([bm.verts.new((x,y,x*1e-6)) for x,y,_ in coords])
    old[layer] = 1
    bm.normal_update()
    before = [tuple(v.co) for v in bm.verts]
    shader = poly.make_preview_shader()
    # Give the competing faces distinct materials, independent of lighting.
    new.material_index, old.material_index = 0, 1
    materials = [SimpleNamespace(diffuse_color=(v,v,v,1),roughness=.4,metallic=0)
                 for v in (.21,.67)]
    tool = SimpleNamespace(obj=SimpleNamespace(matrix_world=Matrix.Identity(4),
                                             data=SimpleNamespace(materials=materials)),
                           preview_shader=shader, expanded_walls=None)
    batch = poly.MODESTBEVEL_OT_polygon_bevel.surface_batch(tool,bm,[new,old])
    offscreen = gpu.types.GPUOffScreen(96,96)
    depth_state = gpu.state.depth_test_get()
    mask_state = gpu.state.depth_mask_get()
    blend_state = gpu.state.blend_get()
    try:
        outputs = []
        with offscreen.bind():
            framebuffer = gpu.state.active_framebuffer_get()
            gpu.state.blend_set('NONE')
            shader.bind()
            shader.uniform_float('projectionView',Matrix.Identity(4))
            lighting = poly.SurfaceLighting()
            lighting.upload(shader,Matrix.Identity(4),2,False,override=False)
            shader.uniform_float('surfaceStyle',(1.,1.,1.,0.))
            for enabled in (False,True):
                gpu.state.depth_mask_set(True)
                framebuffer.clear(color=(0,0,0,1),depth=1.)
                poly.draw_preview_surfaces(shader,[batch],enabled)
                color = framebuffer.read_color(0,0,96,96,4,0,'FLOAT').to_list()
                depth = framebuffer.read_depth(0,0,96,96).to_list()
                outputs.append((color,depth))
        raw, clean = outputs
        assert raw[0][48][24][0] > .4 and raw[0][48][72][0] < .3, 'Fixture must expose competing surfaces'
        for y in range(24,73,8):
            for x in range(24,73,8):
                assert abs(clean[0][y][x][0]-.21) < .02, 'Newer surface must consistently win'
        assert clean[1] == raw[1], 'Cleanup must preserve true depth for orange edges'
        selection_shader = poly.make_selection_shader()
        tool.selection_shader = selection_shader
        tint_batch = poly.MODESTBEVEL_OT_polygon_bevel.selection_face_batch(tool,bm,{new})
        with offscreen.bind():
            gpu.state.depth_test_set('LESS_EQUAL')
            gpu.state.depth_mask_set(False)
            gpu.state.blend_set('ALPHA')
            selection_shader.bind()
            selection_shader.uniform_float('projectionView',Matrix.Identity(4))
            selection_shader.uniform_float('depthBias',8e-6)
            selection_shader.uniform_float('depthParameters',(1,0,1,0))
            selection_shader.uniform_float('color',(.25,.4,.6,.25))
            tint_batch.draw(selection_shader)
            tint = framebuffer.read_color(0,0,96,96,4,0,'FLOAT').to_list()
            assert framebuffer.read_depth(0,0,96,96).to_list() == clean[1]
        assert abs(tint[48][24][1]-tint[48][72][1]) < .01, 'Selection tint must also stay stable'
        assert [tuple(v.co) for v in bm.verts] == before
        # A fixed NDC bias exposes genuinely separate rear walls when zoomed
        # out. Same projection/depth pattern as the reported dark fringe.
        front = bm.faces.new([bm.verts.new(co) for co in
                              [(-20,-20,-40),(20,-20,-40),(20,20,-40),(-20,20,-40)]])
        rear = bm.faces.new([bm.verts.new(co) for co in
                             [(-20,-20,-40.05),(20,-20,-40.05),(20,20,-40.05),(-20,20,-40.05)]])
        front[layer],rear[layer] = 1,2
        front.material_index,rear.material_index = 1,0
        bm.normal_update()
        distant = poly.MODESTBEVEL_OT_polygon_bevel.surface_batch(tool,bm,[front,rear])
        n,f = .01,1000.
        projection = Matrix(((1,0,0,0),(0,1,0,0),
                             (0,0,-(f+n)/(f-n),-2*f*n/(f-n)),(0,0,-1,0)))
        with offscreen.bind():
            shader.bind()
            shader.uniform_float('projectionView',projection)
            lighting.upload(shader,Matrix.Identity(4),2,True,override=False,projection=projection,scale=2.)
            gpu.state.blend_set('NONE')
            gpu.state.depth_mask_set(True)
            framebuffer.clear(color=(0,0,0,1),depth=1.)
            poly.draw_preview_surfaces(shader,[distant],True)
            image = framebuffer.read_color(0,0,96,96,4,0,'FLOAT').to_list()
        assert image[48][48][0] > .6, 'Overlap cleanup must not reveal a separate rear surface when zoomed out'
    finally:
        gpu.state.depth_test_set(depth_state)
        gpu.state.depth_mask_set(mask_state)
        gpu.state.blend_set(blend_state)
        offscreen.free()
        bm.free()


def tick():
    try:
        window = bpy.context.window_manager.windows[0]
        area = next(a for a in window.screen.areas if a.type=='VIEW_3D')
        region = next(r for r in area.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=window,area=area,region=region):
            run()
        print('OVERLAP PREVIEW PASSED',flush=True)
        os._exit(0)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)


bpy.app.timers.register(tick,first_interval=1)

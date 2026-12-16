"""Real built-in GPU lines: AA coverage, surface readability and occlusion."""
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy
import gpu
import numpy as np
from mathutils import Matrix
from gpu_extras.batch import batch_for_shader

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from modest_bevel.bevel_lines import bind_lines, line_depth


def run():
    size = 160
    line = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    flat = gpu.shader.from_builtin('UNIFORM_COLOR')
    coords = [(-3,-.6,-10-.06*3),(3,.6,-10+.06*3)]
    wire = batch_for_shader(line,'LINES',{'pos':coords})
    surface = batch_for_shader(flat,'TRIS',{'pos':[
        (-4,-3,-10-.06*4),(4,-3,-10+.06*4),(4,3,-10+.06*4),
        (-4,-3,-10-.06*4),(4,3,-10+.06*4),(-4,3,-10-.06*4)]})
    occluder = batch_for_shader(flat,'TRIS',{'pos':[
        (-4,-3,-9.5),(4,-3,-9.5),(4,3,-9.5),
        (-4,-3,-9.5),(4,3,-9.5),(-4,3,-9.5)]})
    n,f = .01,1000.
    projection = Matrix(((1.5,0,0,0),(0,1.5,0,0),
                         (0,0,-(f+n)/(f-n),-2*f*n/(f-n)),(0,0,-1,0)))
    rv = SimpleNamespace(view_distance=10.,view_perspective='PERSP')
    offscreen = gpu.types.GPUOffScreen(size,size)
    depth,mask,blend = gpu.state.depth_test_get(),gpu.state.depth_mask_get(),gpu.state.blend_get()
    try:
        with offscreen.bind(),gpu.matrix.push_pop(),gpu.matrix.push_pop_projection():
            gpu.matrix.load_matrix(Matrix.Identity(4))
            gpu.matrix.load_projection_matrix(projection)
            framebuffer = gpu.state.active_framebuffer_get()

            def render(background=None,smooth=True,width=1,visible=True,hidden=False,color=(1,1,1,1)):
                gpu.state.depth_mask_set(True)
                framebuffer.clear(color=(0,0,0,0),depth=1)
                gpu.state.blend_set('NONE')
                if background:
                    gpu.state.depth_test_set('LESS_EQUAL')
                    flat.bind();flat.uniform_float('color',(0,0,0,1));background.draw(flat)
                gpu.state.depth_mask_set(False)
                baseline_depth = framebuffer.read_depth(0,0,size,size).to_list()
                with line_depth(rv):
                    bind_lines(line,(size,size),width,smooth)
                    gpu.state.blend_set('ALPHA')
                    if visible:
                        gpu.state.depth_test_set('LESS_EQUAL')
                        line.uniform_float('color',color);wire.draw(line)
                    if hidden:
                        gpu.state.depth_test_set('GREATER')
                        line.uniform_float('color',(*color[:3],.2));wire.draw(line)
                assert gpu.matrix.get_projection_matrix()==projection, 'Line projection must be restored'
                assert framebuffer.read_depth(0,0,size,size).to_list()==baseline_depth, 'Lines must not write depth'
                return np.array(framebuffer.read_color(0,0,size,size,4,0,'FLOAT').to_list())[:,:,:3]

            reference = render()
            on_surface = render(surface)
            retention = on_surface.sum()/reference.sum()
            print('LINE COVERAGE',float(retention),flush=True)
            assert retention > .9, 'Own surface must not swallow a thin line'
            assert render(occluder).max()==0, 'Unrelated front face must still occlude the line'
            hidden = render(occluder,hidden=True)
            assert .15 < hidden.sum()/reference.sum() < .25, 'Hidden-line opacity must remain independent'
            # A caller changing the shared built-in cannot disable our AA.
            line.bind();line.uniform_bool('lineSmooth',False)
            aa = render(smooth=True)
            hard = render(smooth=False)
            assert np.count_nonzero((aa[:,:,0]>.01)&(aa[:,:,0]<.99))>20, 'AA must generate fractional coverage'
            assert np.count_nonzero((hard[:,:,0]>.01)&(hard[:,:,0]<.99))==0
            styled = render(color=(.1,.4,.8,.6))
            totals = styled.sum(axis=(0,1))
            assert abs(totals[1]/totals[2]-.5)<.01 and abs(totals[0]/totals[2]-.125)<.01
            assert render(width=3).sum()>2*reference.sum(), 'Width styling must be retained'
            # Same visible geometry after zooming out, and orthographic view:
            # offset must remain useful without exposing an unrelated rear line.
            for mode in ('DISTANT','ORTHO','CAMERA'):
                if mode=='DISTANT':
                    gpu.matrix.load_matrix(Matrix.Diagonal((10,10,10,1)))
                    rv.view_distance,rv.view_perspective = 100.,'PERSP'
                else:
                    gpu.matrix.load_matrix(Matrix.Identity(4))
                    projection = Matrix(((.25,0,0,0),(0,.25,0,0),
                                         (0,0,-2/(f-n),-(f+n)/(f-n)),(0,0,0,1)))
                    gpu.matrix.load_projection_matrix(projection)
                    rv.view_distance,rv.view_perspective = 10.,mode
                reference = render()
                coverage = render(surface).sum()/reference.sum()
                print('LINE COVERAGE',mode,float(coverage),flush=True)
                assert coverage > .9, f'{mode} surface must not swallow a thin line'
                assert render(occluder).max()==0, f'{mode} must preserve occlusion'
            # The matrix stack must also recover if a pass raises.
            try:
                with line_depth(rv):raise RuntimeError('fixture')
            except RuntimeError:pass
            assert gpu.matrix.get_projection_matrix()==projection
    finally:
        gpu.state.depth_test_set(depth);gpu.state.depth_mask_set(mask);gpu.state.blend_set(blend)
        offscreen.free()


def tick():
    try:
        window=bpy.context.window_manager.windows[0]
        area=next(a for a in window.screen.areas if a.type=='VIEW_3D')
        region=next(r for r in area.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=window,area=area,region=region):run()
        print('PREVIEW LINES PASSED',flush=True);os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)


bpy.app.timers.register(tick,first_interval=1)

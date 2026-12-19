"""Disposable GUI: native smooth preview, masking, scopes and ID cleanup."""
import os
import sys
import traceback
import tempfile
import shutil
from pathlib import Path
from types import SimpleNamespace

import bpy
import bmesh
from mathutils.kdtree import KDTree

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly
    from modest_bevel.bevel_subdivision import ROLE_LAYER
    from modest_bevel.bevel_ui import source_signature
    prefs=bpy.context.preferences.addons['modest_bevel'].preferences
    from tests.bevel_fixture import enable_features
    enable_features(prefs)
    prefs.automatic_update_checks=False;prefs.bevel_controls='PRO'
    original_scene=bpy.context.scene
    bpy.ops.mesh.primitive_cube_add()
    obj=bpy.context.object
    mod=obj.modifiers.new('Subdivision','SUBSURF');mod.levels=2;mod.show_in_editmode=True
    if globals().get('WITH_SMOOTH_MODIFIER'):
        asset=Path(bpy.utils.system_resource('DATAFILES'))/'assets/nodes/geometry_nodes_essentials.blend'
        with bpy.data.libraries.load(str(asset)) as (data, target):
            target.node_groups=[n for n in data.node_groups if n=='Smooth by Angle']
        smooth=obj.modifiers.new('Smooth by Angle','NODES')
        smooth.node_group=target.node_groups[0]
        smooth.show_in_editmode=True
        from modest_bevel.bevel_subdivision import shading_only
        assert shading_only(smooth)
        smooth.name='A user-renamed shading modifier'
        assert shading_only(smooth), 'Recognition must use behavior rather than names'
        unsafe=smooth.node_group.nodes.new('GeometryNodeSetPosition')
        assert not shading_only(smooth), 'Geometry-changing nodes must remain guarded'
        smooth.node_group.nodes.remove(unsafe)
        for socket in smooth.node_group.interface.items_tree:
            if socket.item_type=='SOCKET' and socket.in_out=='INPUT' and socket.socket_type=='NodeSocketFloat':
                if hasattr(smooth,'properties'):
                    getattr(smooth.properties.inputs,socket.identifier).value=.45
                else:
                    smooth[socket.identifier]=.45
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.context.tool_settings.mesh_select_mode=(False,False,True)
    ctx=bpy.context;bm=bmesh.from_edit_mesh(obj.data)
    for f in bm.faces:f.select_set(f.normal.z>.5);f.smooth=True
    crease=bm.edges.layers.float.new('crease_edge')
    next(iter(bm.edges))[crease]=.65
    bm.select_flush_mode();bmesh.update_edit_mesh(obj.data)
    initial=(len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')=={'RUNNING_MODAL'}
    tool=next(iter(poly._sessions.values()))

    def send(key,value='PRESS',outside=False,delta=0,**mods):
        r=ctx.region;x=r.x+(r.width+10 if outside else 40+delta);y=r.y+40
        data=dict(type=key,value=value,mouse_x=x,mouse_y=y,mouse_region_x=x-r.x,
                  mouse_region_y=y-r.y,ctrl=False,alt=False,shift=False,oskey=False,is_repeat=False,ascii='')
        data.update(mods)
        return tool.modal(ctx,SimpleNamespace(**data))

    tool.shift=1.;tool.inset=.15;tool.segments=3;tool.refresh_shape()
    assert tool.subdiv_surface is not None,tool.action_hint
    assert tool.source_cage is not None
    assert tool.subdivision.face_count>100
    assert ctx.scene==original_scene and ctx.mode=='EDIT_MESH'
    assert all(f.hide for f in bmesh.from_edit_mesh(obj.data).faces)
    assert ROLE_LAYER not in bmesh.from_edit_mesh(obj.data).faces.layers.int.keys()
    # Capture the evaluated full result for Preview/Apply comparison.
    expected=[]
    with bpy.context.temp_override(scene=tool.subdivision.scene,view_layer=tool.subdivision.scene.view_layers[0]):
        deps=bpy.context.evaluated_depsgraph_get();ev=tool.subdivision.obj.evaluated_get(deps)
        mesh=ev.to_mesh(preserve_all_data_layers=True,depsgraph=deps)
        expected=[v.co.copy() for v in mesh.vertices]
        expected_normals=[n.vector.copy() for n in mesh.corner_normals]
        ev.to_mesh_clear()
    send('V')
    tool.subdivision.last_seconds = .09
    send('MOUSEMOVE','NOTHING',delta=20)
    first = tool.batch
    reduced = tool.subdivision.face_count
    for dx in range(21, 52):
        send('MOUSEMOVE','NOTHING',delta=dx)
    assert tool.batch is first, 'Rebuilt intermediate single-stage previews'
    angle = tool.bend_angle
    send('V','RELEASE',delta=51)
    assert angle == tool.bend_angle and tool.batch is not first
    assert tool.subdivision.face_count == (reduced if globals().get('WITH_SMOOTH_MODIFIER') else reduced*4)
    send('Z',ctrl=True);send('Z','RELEASE',ctrl=True)
    assert not tool.bend_angle
    send('R');send('R','RELEASE')
    tool.shift=.4;tool.refresh_shape()
    send('SPACE')
    send('V')
    tool.subdivision.last_seconds = .090  # deterministic slow frame
    send('MOUSEMOVE','NOTHING',delta=40)
    light = tool.subdivision.face_count
    assert mod.levels == 2
    tool.subdivision.last_seconds = .001
    send('MOUSEMOVE','NOTHING',delta=60)
    assert tool.subdivision.face_count == light
    send('V','RELEASE',delta=60)
    full = tool.subdivision.face_count
    assert full == (light if globals().get('WITH_SMOOTH_MODIFIER') else light*4), (light,full)
    assert mod.levels == 2
    send('SPACE','RELEASE')
    send('Z',ctrl=True)
    send('Z','RELEASE',ctrl=True)
    send('UP_ARROW');send('UP_ARROW','RELEASE')
    assert tool.active_stage_surface is not None
    assert tool.subdiv_surface is not None
    before=tool.selection_snapshot()['effective']
    send('D');send('MOUSEMOVE','NOTHING',delta=25);send('D','RELEASE',delta=25)
    after=tool.selection_snapshot()['effective']
    send('Z',ctrl=True)
    assert tool.selection_snapshot()['effective']==before and tool.subdiv_surface is not None
    send('Z',ctrl=True,shift=True)
    assert tool.selection_snapshot()['effective']==after and tool.subdiv_surface is not None
    # Scratch IDs disappear before external UI input; the GPU result stays drawn.
    send('MOUSEMOVE','NOTHING',outside=True)
    assert tool.subdivision.scene is None and tool.subdiv_surface is not None
    assert (len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))==initial
    assert source_signature(tool) is not None
    mod.levels=1
    send('MOUSEMOVE','NOTHING')
    assert tool.subdivision.scene is not None
    assert tool.subdivision.obj.modifiers[0].levels==1
    # Preview quality caps the temporary modifier, never the source modifier.
    mod.levels=5;tool.refresh_shape()
    assert mod.levels==5 and tool.subdivision.obj.modifiers[0].levels==3
    original_scene.render.use_simplify=True
    original_scene.render.simplify_subdivision=1
    tool.refresh_shape()
    assert tool.subdivision.obj.modifiers[0].levels==1
    original_scene.render.use_simplify=False;mod.levels=1
    send('MOUSEMOVE','NOTHING',outside=True)
    prefs.polygon_bevel_use_subdivision=False
    send('MOUSEMOVE','NOTHING')
    assert tool.subdiv_surface is None and tool.subdivision.scene is None
    assert any(not f.hide for f in bmesh.from_edit_mesh(obj.data).faces)
    send('MOUSEMOVE','NOTHING',outside=True)
    prefs.polygon_bevel_use_subdivision=True
    send('MOUSEMOVE','NOTHING')
    assert tool.subdiv_surface is not None,tool.action_hint
    # Save hooks remove evaluation IDs, restore the source, then rebuild safely.
    poly.before_save(None)
    assert tool.subdivision.scene is None
    assert (len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))==initial
    poly.after_save(None)
    assert tool.subdiv_surface is not None
    # Also exercise real Blender save handlers, then inspect the written IDs.
    saved=str(Path(tempfile.gettempdir())/f'modest-subdivision-save-{os.getpid()}.blend')
    bpy.ops.wm.save_as_mainfile(filepath=saved,check_existing=False)
    assert tool.subdiv_surface is not None
    inspection=saved+'.inspection.blend'
    shutil.copyfile(saved,inspection)
    with bpy.data.libraries.load(inspection) as (data,unused):
        assert not any(n.startswith('.Modest Bevel Preview') for n in data.scenes)
        assert not any(n.startswith('.Modest Bevel Preview') for n in data.objects)
        assert not any(n.startswith('.Modest Bevel Preview') for n in data.meshes)
    Path(saved).unlink()
    Path(inspection).unlink()
    tool.cleanup()
    assert (len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))==initial
    assert not any(f.hide for f in bmesh.from_edit_mesh(obj.data).faces)

    # Replay the first stage and compare its native final Subdivision result.
    mod.levels=2
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')=={'RUNNING_MODAL'}
    tool=next(iter(poly._sessions.values()))
    tool.shift=1.;tool.inset=.15;tool.segments=3;tool.refresh_shape()
    assert tool.subdiv_surface is not None,tool.action_hint
    tool.finish(ctx,True)
    assert (len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))==initial
    bm=bmesh.from_edit_mesh(obj.data)
    assert ROLE_LAYER not in bm.faces.layers.int.keys()
    assert poly.PREVIEW_ORDER_LAYER not in bm.faces.layers.int.keys()
    obj.update_from_editmode();ctx.view_layer.update()
    deps=ctx.evaluated_depsgraph_get();ev=obj.evaluated_get(deps)
    mesh=ev.to_mesh(preserve_all_data_layers=True,depsgraph=deps)
    try:
        assert len(mesh.vertices)==len(expected),(len(mesh.vertices),len(expected))
        assert len(mesh.corner_normals)==len(expected_normals)
        assert max((n.vector-e).length for n,e in zip(mesh.corner_normals,expected_normals))<1e-4, 'Preview/Apply corner normals differ'
        tree=KDTree(len(expected))
        for i,co in enumerate(expected):tree.insert(co,i)
        tree.balance()
        assert max(tree.find(v.co)[2] for v in mesh.vertices)<1e-5,'Preview/Apply must match native Subdivision'
    finally:ev.to_mesh_clear()

    # Mixed stacks defer edit display temporarily, restoring flags on cleanup.
    modifier=obj.modifiers.new('Bevel','BEVEL');modifier.show_in_editmode=True
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')=={'RUNNING_MODAL'}
    tool=next(iter(poly._sessions.values()));tool.shift=.2;tool.refresh_shape()
    assert tool.subdiv_surface is None and tool.subdivision.scene is None
    assert 'Base mesh preview' in tool.action_hint
    tool.cleanup()
    assert modifier in list(obj.modifiers)
    obj.modifiers.remove(modifier)

    # Full-object masking still preserves pre-existing hidden faces and foreign edits.
    bm=bmesh.from_edit_mesh(obj.data)
    hidden=next(f for f in bm.faces if not f.select)
    hidden.hide_set(True);bmesh.update_edit_mesh(obj.data)
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')=={'RUNNING_MODAL'}
    tool=next(iter(poly._sessions.values()));tool.shift=.2;tool.refresh_shape()
    assert tool.subdiv_surface is not None,tool.action_hint
    send('MOUSEMOVE','NOTHING',outside=True)
    bm=bmesh.from_edit_mesh(obj.data);bm.verts.new((77,77,77));bmesh.update_edit_mesh(obj.data)
    assert send('MOUSEMOVE','NOTHING')=={'CANCELLED'}
    bm=bmesh.from_edit_mesh(obj.data)
    assert any(tuple(v.co)==(77,77,77) for v in bm.verts)
    assert sum(f.hide for f in bm.faces)==1
    assert (len(bpy.data.scenes),len(bpy.data.objects),len(bpy.data.meshes))==initial


def tick():
    try:
        w=bpy.context.window_manager.windows[0];a=next(a for a in w.screen.areas if a.type=='VIEW_3D')
        r=next(r for r in a.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=w,area=a,region=r):run()
        print('SMOOTH MODIFIER PREVIEW PASSED' if globals().get('WITH_SMOOTH_MODIFIER') else 'SUBDIVISION PREVIEW PASSED',flush=True);os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)


bpy.app.timers.register(tick,first_interval=1)

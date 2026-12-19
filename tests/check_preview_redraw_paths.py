"""Disposable GUI: cached preview edits must repaint every supported reference view."""
import os,sys,time,traceback
from pathlib import Path
from types import SimpleNamespace
import bpy,bmesh
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
phase=0;step=0;tool=None;observer=None;painted={};target=None;deadline=0.;regions=[]
cases=('select','extend','current','repeat','remove','undo','redo','history','restore','transform','settings','appearance','single burst','bend burst')


def tick():
    global phase,step,tool,observer,painted,target,deadline,regions
    try:
        ctx=bpy.context;window=ctx.window_manager.windows[0]
        area=next(a for a in window.screen.areas if a.type=='VIEW_3D')
        region=next(r for r in area.regions if r.type=='WINDOW')
        with ctx.temp_override(window=window,area=area,region=region):
            if phase==0:
                window.event_simulate(type='ESC',value='PRESS');window.event_simulate(type='ESC',value='RELEASE')
                bpy.ops.screen.area_split(direction='VERTICAL',factor=.5)
                phase=1;return .3
            def stamp():
                return (tool.settings(),len(tool.previous_stages),tool.stage_selection.cursor,
                        tool.stage_selection.anchor,tool.stack_position,prefs.polygon_bevel_wire_opacity,
                        tuple(tuple(row) for row in tool.obj.matrix_world))
            def send(key,value='PRESS',shift=False,ctrl=False,outside=False,x=100):
                if outside:x=region.width+10
                return tool.modal(ctx,SimpleNamespace(type=key,value=value,mouse_x=region.x+x,mouse_y=region.y+100,
                    mouse_region_x=x,mouse_region_y=100,ctrl=ctrl,alt=False,shift=shift,oskey=False,is_repeat=False,ascii=''))
            if phase==1:
                bpy.ops.preferences.addon_enable(module='modest_bevel')
                from modest_bevel import polygon_bevel as poly
                from modest_bevel.bevel_stack_history import shelf
                from tests.bevel_fixture import enable_features
                prefs=ctx.preferences.addons['modest_bevel'].preferences;enable_features(prefs)
                prefs.automatic_update_checks=False
                bpy.ops.mesh.primitive_cube_add();obj=ctx.object
                sub=obj.modifiers.new('Subdivision','SUBSURF');sub.levels=1;sub.show_in_editmode=True
                bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.select_mode(type='FACE')
                bm=bmesh.from_edit_mesh(obj.data);bm.normal_update()
                for f in bm.faces:f.select_set(f.normal.z>.5)
                bm.select_flush_mode();bmesh.update_edit_mesh(obj.data)
                bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT');tool=next(iter(poly._sessions.values()))
                for _ in range(2):
                    tool.shift=.5;tool.refresh_shape();send('R');send('R','RELEASE')
                tool.shift=.5;tool.refresh_shape();assert tool.subdiv_surface is not None
                shelf.entries.clear();shelf.remember(tool.stack_recipe(ctx))
                regions=[next(r for r in a.regions if r.type=='WINDOW').as_pointer() for a in window.screen.areas if a.type=='VIEW_3D']
                def record_paint():
                    if 'pending_preview' in (tool.chain_gesture or tool.single_preview or {}):
                        return
                    if bpy.context.region.as_pointer() in regions:
                        painted.setdefault(bpy.context.region.as_pointer(),[]).append(stamp())
                observer=bpy.types.SpaceView3D.draw_handler_add(record_paint,(),'WINDOW','POST_PIXEL')
                window.cursor_warp(region.x+100,region.y+100)
                for a in window.screen.areas:a.tag_redraw()
                phase=2;return .3
            from modest_bevel import polygon_bevel as poly
            prefs=ctx.preferences.addons['modest_bevel'].preferences
            if phase==2:
                assert all(painted.get(r) for r in regions),'Initial reference views did not paint'
                painted.clear();before=stamp();case=cases[step]
                key,shift,ctrl={
                    'select':('UP_ARROW',False,False),'extend':('UP_ARROW',True,False),
                    'current':('DOWN_ARROW',False,False),'repeat':('R',False,False),
                    'remove':('BACK_SPACE',False,False),'undo':('Z',False,True),
                    'redo':('Z',True,True),'history':('WHEELDOWNMOUSE',True,False),
                    'restore':('WHEELUPMOUSE',True,False)}.get(case,(None,False,False))
                if key:
                    send(key,shift=shift,ctrl=ctrl);send(key,'RELEASE',shift=shift,ctrl=ctrl)
                elif case=='transform':
                    send('MOUSEMOVE','NOTHING',outside=True)
                    tool.obj.location.x+=.25;ctx.view_layer.update()
                    send('MOUSEMOVE','NOTHING')
                elif case=='settings':
                    klass=poly.MODESTBEVEL_OT_polygon_bevel_settings;original=klass.invoke
                    def check_settings(popup,context,event):
                        popup.session=tool;popup.mesh_key=tool.mesh_key;popup.initial=tool.settings();popup.remember_layout()
                        popup.inset,popup.shift,popup.segments,popup.individual=tool.settings()[:4]
                        popup.set_options(tool.inset_options());popup.shift+=.2
                        assert popup.check(context)
                        return {'FINISHED'}
                    try:
                        klass.invoke=check_settings
                        bpy.ops.mesh.modestbevel_polygon_bevel_settings('INVOKE_DEFAULT')
                    finally:klass.invoke=original
                elif case=='appearance':prefs.polygon_bevel_wire_opacity=.4
                elif case in ('single burst','bend burst'):
                    if case=='bend burst':send('SPACE')
                    send('V')
                    send('MOUSEMOVE','NOTHING',x=120)
                    first=tool.batch
                    for x in range(121,151):
                        send('MOUSEMOVE','NOTHING',x=x)
                    assert tool.batch is first and (tool.chain_gesture or tool.single_preview)['pending_preview']
                target=stamp();assert target!=before,('Case did not exercise a state change',case)
                deadline=time.monotonic()+1;phase=3;return .2
            if phase==3:
                missing=[r for r in regions if target not in painted.get(r,[])]
                if missing:
                    assert time.monotonic()<deadline,('Reference view did not repaint',cases[step],missing)
                    return .1
                print('PAINTED',cases[step],len(regions),'views',flush=True)
                if cases[step] in ('single burst','bend burst'):
                    gesture=tool.chain_gesture or tool.single_preview
                    assert gesture and 'pending_preview' not in gesture
                    send('V','RELEASE',x=150)
                    if cases[step]=='bend burst':send('SPACE','RELEASE',x=150)
                step+=1
                if step<len(cases):phase=2;return .1
                bpy.types.SpaceView3D.draw_handler_remove(observer,'WINDOW');tool.cleanup()
                print('PREVIEW REDRAW PATHS PASSED',flush=True);os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
    return .1


bpy.app.timers.register(tick,first_interval=1)

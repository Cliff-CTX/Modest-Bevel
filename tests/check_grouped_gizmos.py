"""Disposable GUI: hide during adjustment, reveal persistent session controls."""
import os,sys,traceback
from pathlib import Path
from types import SimpleNamespace
import bpy
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
errors=[]


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly,edge_bevel as edge,bevel_gizmo_groups as groups
    from modest_bevel.bevel_viewport import BevelViewport
    from modest_bevel.bevel_gestures import gizmo_scale,gizmo_hidden
    from tests.bevel_fixture import enable_features
    ctx=bpy.context;prefs=ctx.preferences.addons['modest_bevel'].preferences;enable_features(prefs)
    assert not prefs.bevel_show_shaping_gizmos
    prefs.bevel_show_shaping_gizmos=True
    original=BevelViewport.draw_handles
    def checked(self):
        try:original(self)
        except Exception:errors.append(traceback.format_exc())
    BevelViewport.draw_handles=checked
    bpy.ops.mesh.primitive_plane_add();bpy.ops.object.mode_set(mode='EDIT')
    ctx.tool_settings.mesh_select_mode=(False,False,True)
    bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')
    tool=next(iter(poly._sessions.values()));tool.shift=.4;tool.segments=5;tool.refresh_shape()
    def send(key,value='PRESS',point=(20,30),**mods):
        x,y=point;r=tool.region
        data=dict(type=key,value=value,mouse_x=r.x+x,mouse_y=r.y+y,mouse_region_x=x,mouse_region_y=y,
                  ctrl=False,alt=False,shift=False,oskey=False,is_repeat=False,ascii='')
        data.update(mods);result=tool.modal(ctx,SimpleNamespace(**data))
        assert 'CANCELLED' not in result,(key,result)
        return result
    def tap(key,**mods):send(key,**mods);send(key,'RELEASE',**mods)
    def layout():return groups.layout(tool,ctx,tool.handles(ctx),gizmo_scale(ctx))
    def actions():return {c.action for c in layout().controls} if layout() else set()
    def marker(action):
        group=layout();p=next(c.markers[0] for c in group.controls if c.action==action)
        assert groups.pick(group,p,gizmo_scale(ctx))==action
        return p.copy()
    assert not actions() and not gizmo_hidden(tool)
    # Hold: all handles hidden until the adjustment is released.
    send('T');send('MOUSEMOVE','NOTHING',point=(65,30))
    assert gizmo_hidden(tool) and not groups.visible(tool,prefs) and layout() is None
    yield
    send('T','RELEASE',point=(65,30))
    assert actions()=={'twist'} and not gizmo_hidden(tool)
    # Tap: stays hidden throughout the latched adjustment, then adds Bend together.
    tap('V');send('MOUSEMOVE','NOTHING',point=(80,30))
    assert layout() is None and tool.gizmo_added=={'twist'}
    yield
    tap('V',point=(80,30))
    assert actions()=={'twist','bend_angle','bend_direction'},(tool.gizmo_added,groups.state(tool),gizmo_hidden(tool),tool.held_adjustment,tool.axis)
    # Biases have no gizmos; Profile amount gets one after confirmation.
    tap('D');send('MOUSEMOVE','NOTHING',point=(60,30));tap('D',point=(60,30))
    expected={'twist','bend_angle','bend_direction','profile'}
    assert actions()==expected
    for action in ('profile_bias','segment_bias','mirrored_bias'):
        key=tool.physical_actions[action];tap(key);assert layout() is None
        send('MOUSEMOVE','NOTHING',point=(65,30));tap(key,point=(65,30))
        assert actions()==expected
    for action in expected:marker(action)
    # At viewport edges the whole arrangement moves together. Previously
    # independently clamped slots made Profile and Twist markers coincide.
    saved=tool.profile,tool.twist
    tool.profile=-.408*max(abs(tool.shift),abs(tool.inset),.001);tool.twist=.623
    for x,y in ((0,0),(tool.region.width,0),(0,tool.region.height),
                (tool.region.width,tool.region.height)):
        handles={'inset':(Vector((x,y)),Vector((1,0)),Vector((x+50,y)))}
        group=groups.layout(tool,ctx,handles,gizmo_scale(ctx))
        for control in group.controls:
            for p in control.markers:
                assert groups.pick(group,p,gizmo_scale(ctx))==control.action,(x,y,control.action)
        for control in group.controls:
            for path in control.paths:
                assert all(0<=p.x<=tool.region.width and 0<=p.y<=tool.region.height for p in path)
        full_profile=next(c for c in group.controls if c.action=='profile')
        tool.gizmo_added={'profile'}
        partial=groups.layout(tool,ctx,handles,gizmo_scale(ctx))
        assert partial.controls[0].markers==full_profile.markers
        tool.gizmo_added=expected.copy()
    tool.profile,tool.twist=saved
    yield
    # Reuse an added handle through the same gesture/Undo route.
    before=tool.bend_direction;p=marker('bend_direction')
    send('LEFTMOUSE',point=p);send('MOUSEMOVE','NOTHING',point=p+Vector((25,0)))
    assert layout() is None
    send('LEFTMOUSE','RELEASE',point=p+Vector((25,0)))
    assert tool.bend_direction!=before and actions()==expected
    tap('Z',ctrl=True)
    assert tool.bend_direction==before and actions()==expected
    tap('R');tap('UP_ARROW',shift=True)
    selected=tool.walking_scope();p=marker('profile')
    send('LEFTMOUSE',point=p);send('MOUSEMOVE','NOTHING',point=p+Vector((20,0)))
    send('LEFTMOUSE','RELEASE',point=p+Vector((20,0)))
    assert tool.walking_scope()==selected and actions()==expected
    prefs.bevel_show_shaping_gizmos=False
    assert layout() is None and not gizmo_hidden(tool)
    assert tool.picked_handle(ctx,tool.handles(ctx)['inset'][2])[0]=='inset'
    prefs.bevel_show_shaping_gizmos=True
    assert actions()==expected
    prefs.bevel_show_gizmo=False;assert layout() is None
    prefs.bevel_show_gizmo=True
    tool.cleanup()
    # Fresh sessions start with only the base gizmo, including remapped controls.
    prefs.bevel_key_bend_angle='H';prefs.bevel_key_bend_direction='J'
    bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT');tool=next(iter(poly._sessions.values()))
    tool.shift=.4;tool.segments=5;tool.refresh_shape();assert not actions()
    send('H');send('MOUSEMOVE','NOTHING',point=(70,30));send('H','RELEASE',point=(70,30))
    assert actions()=={'bend_angle','bend_direction'}
    p=marker('bend_direction');send('LEFTMOUSE',point=p)
    send('MOUSEMOVE','NOTHING',point=p+Vector((25,0)));send('LEFTMOUSE','RELEASE',point=p+Vector((25,0)))
    assert tool.bend_direction and tool.shortcut_labels['bend_direction']=='J'
    tool.cleanup()
    bpy.ops.object.mode_set(mode='OBJECT');bpy.ops.mesh.primitive_cube_add();bpy.ops.object.mode_set(mode='EDIT')
    for mode,name in (((False,True,False),'edge'),((True,False,False),'vertex')):
        ctx.tool_settings.mesh_select_mode=mode;bpy.ops.mesh.select_all(action='SELECT')
        getattr(bpy.ops.mesh,'modestbevel_'+name+'_bevel')('INVOKE_DEFAULT');tool=next(iter(edge._active.values()))
        tool.amount=.15;tool.edge_bevel_segments=4;tool.refresh();assert not actions()
        send('D');send('MOUSEMOVE','NOTHING',point=(65,30));assert layout() is None
        send('D','RELEASE',point=(65,30));assert actions()=={'profile'}
        p=marker('profile');before=tool.edge_bevel_profile
        send('LEFTMOUSE',point=p);send('MOUSEMOVE','NOTHING',point=p+Vector((20,0)))
        send('LEFTMOUSE','RELEASE',point=p+Vector((20,0)))
        assert tool.edge_bevel_profile!=before and actions()=={'profile'},(name,before,tool.edge_bevel_profile,groups.state(tool),tool.picked_handle(ctx,p),p,tool.handles(ctx))
        yield
        tool.cleanup()
    BevelViewport.draw_handles=original
    assert not errors,errors
    print('PERSISTENT SESSION GIZMOS PASSED',flush=True)


steps=run()
def tick():
    try:
        window=bpy.context.window_manager.windows[0];area=next(a for a in window.screen.areas if a.type=='VIEW_3D')
        region=next(r for r in area.regions if r.type=='WINDOW')
        if not globals().get('ready',False):
            globals()['ready']=True
            window.event_simulate(type='ESC',value='PRESS')
            window.event_simulate(type='ESC',value='RELEASE')
            window.cursor_warp(region.x+100,region.y+100)
            return .3
        with bpy.context.temp_override(window=window,area=area,region=region):next(steps)
    except StopIteration:os._exit(0)
    except Exception:
        traceback.print_exc();sys.stderr.flush();os._exit(1)
    return .2
bpy.app.timers.register(tick,first_interval=1)

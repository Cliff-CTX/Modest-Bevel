"""Disposable GUI regression for shared numeric entry, units and arithmetic."""
import math
import os
import sys
import traceback
from pathlib import Path
from types import SimpleNamespace

import bpy
import bmesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def run():
    bpy.ops.preferences.addon_enable(module='modest_bevel')
    from modest_bevel import polygon_bevel as poly, edge_bevel as edge, bevel_numbers as num, bevel_readout, bevel_gestures as gestures, bevel_viewport as viewport
    prefs = bpy.context.preferences.addons['modest_bevel'].preferences
    from tests.bevel_fixture import enable_features
    enable_features(prefs)
    prefs.automatic_update_checks = False
    prefs.polygon_bevel = prefs.edge_bevel = prefs.vertex_bevel = True
    prefs.bevel_controls = 'PRO'
    prefs.bevel_cursor_value = False
    context = bpy.context
    context.scene.unit_settings.system = 'NONE'
    for text, expected in [('25/2', .0125), ('(20+5)*2', .05), ('20mm+1cm', .03),
                           ('2*25mm', .05), ('1km/2', 500), ('2dam+3hm', 320),
                           ('1dm', .1), ('025', .025)]:
        assert math.isclose(num.calculate(text, 'mm')[0], expected)
    assert math.isclose(num.calculate('20mm', 'm', .01)[0], 2)
    for text, expected in [('1in',.0254), ('1ft 6in',.4572), ('1\'6"',.4572),
                           ('1inch+25.4mm',.0508), ('1yd',.9144), ('1mi',1609.344),
                           ('1000thou',.0254), ("-1ft 6in",-.4572)]:
        assert math.isclose(num.calculate(text,'m')[0],expected)
    for text in ('1/0','1**99999','__import__("os")','[1][0]','1e999','20watts',
                 '20mm/2cm','20mm*2cm'):
        try:
            num.calculate(text, 'mm')
        except ValueError:
            pass
        else:
            raise AssertionError(text)
    context.window.event_simulate(type='ESC',value='PRESS')
    yield

    bpy.ops.mesh.primitive_cube_add(size=.05)
    bpy.ops.object.mode_set(mode='EDIT')
    context.tool_settings.mesh_select_mode = (False, False, True)
    bm = bmesh.from_edit_mesh(context.edit_object.data)
    for f in bm.faces:
        f.select_set(f.normal.z > .5)
    bm.select_flush_mode()
    bmesh.update_edit_mesh(context.edit_object.data)
    assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT') == {'RUNNING_MODAL'}
    tool = next(iter(poly._sessions.values()))
    assert tool.numeric_size_unit == 'mm'
    prefs.bevel_numeric_units = 'IMPERIAL'
    assert num.distance_unit(tool,context)=='in'
    prefs.bevel_numeric_units = 'METRIC'
    assert num.distance_unit(tool,context)=='mm', (num.distance_unit(tool,context),prefs.bevel_numeric_units,
                                                context.scene.unit_settings.system,context.scene.unit_settings.length_unit)
    prefs.bevel_numeric_units = 'BOTH'
    context.scene.unit_settings.system = 'METRIC'
    context.scene.unit_settings.length_unit = 'CENTIMETERS'
    assert num.distance_unit(tool,context)=='cm'
    context.scene.unit_settings.system = 'NONE'
    for expression, unit, mode in (('1in','m','METRIC'),('25mm','in','IMPERIAL')):
        try:
            num.calculate(expression,unit,mode=mode)
        except ValueError:
            pass
        else:
            raise AssertionError(expression)

    def event(key, value='PRESS', x=40, y=40, ascii='', **mods):
        r = context.region
        data = dict(type=key,value=value,mouse_x=r.x+x,mouse_y=r.y+y,
                    mouse_region_x=x,mouse_region_y=y,ascii=ascii,is_repeat=False,
                    ctrl=False,alt=False,shift=False,oskey=False)
        data.update(mods)
        result = tool.modal(context,SimpleNamespace(**data))
        assert 'CANCELLED' not in result
        return result

    def text(s):
        for c in s:
            event('TEXTINPUT',ascii=c)

    def accept():
        event('NUMPAD_ENTER')
        event('NUMPAD_ENTER','RELEASE')
        assert tool.numeric_entry is None

    def choose_control(action):
        point=tool.handles(context)[action][2]
        event('LEFTMOUSE',x=point.x,y=point.y)
        event('LEFTMOUSE','RELEASE',x=point.x,y=point.y)

    def cancel():
        event('ESC')
        event('ESC','RELEASE')
        assert tool.numeric_entry is None

    assert event('NUMPAD_PERIOD') == {'PASS_THROUGH'}
    assert tool.numeric_entry is None
    before = tool.settings()
    assert event('MIDDLEMOUSE')=={'PASS_THROUGH'}
    assert event('MIDDLEMOUSE','RELEASE')=={'PASS_THROUGH'}
    assert tool.settings()==before and not tool.previous_stages
    assert not gestures.gizmo_hidden(tool)
    for size in (25,100,300):
        prefs.bevel_gizmo_scale = size
        for name,handle in tool.handles(context).items():
            start,direction,tip = handle
            assert math.isclose((tip-start).length,54*gestures.gizmo_scale(context),rel_tol=1e-5)
            assert viewport.picked_handle({name:handle},tip,gestures.gizmo_scale(context))[0]==name
    # A point inside the enlarged blue arrow was outside the old hit circles.
    from mathutils import Vector
    for ui_scale in (.5,1,2):
        for tip_scale in (.25,1,3):
            tip=Vector((0,54))*ui_scale
            handle=(Vector((0,0)),Vector((0,1)),tip)
            for name in ('shift','inset'):
                for polygon in viewport.tip_polygons(name,handle[1],tip,ui_scale*tip_scale):
                    for point in (sum(polygon,Vector((0,0)))/len(polygon), *polygon):
                        assert viewport.picked_handle({name:handle},point,ui_scale,tip_scale)[0]==name
    handle=(Vector((0,0)),Vector((0,1)),Vector((0,54)))
    assert viewport.picked_handle({'shift':handle},Vector((-14,14)),1,3)[0]=='shift'
    prefs.bevel_gizmo_scale = 100
    event('LEFTMOUSE')
    assert gestures.gizmo_hidden(tool)
    event('LEFTMOUSE','RELEASE')
    assert not gestures.gizmo_hidden(tool)

    tool.shift=.02
    tool.segments=4
    tool.refresh_shape()
    for action in ('bend_angle','bend_direction','profile','twist','profile_bias','segment_bias','mirrored_bias'):
        k=tool.physical_actions[action]
        original=tool.settings()
        event(k);event(k,'RELEASE')
        event('FOUR',ascii='4')
        assert tool.numeric_entry and tool.numeric_entry['prop']==action, action
        event('FIVE',ascii='5')
        if action=='bend_angle':
            accept()
            assert math.isclose(tool.bend_angle,math.pi/4,abs_tol=1e-6)
            event('Z',ctrl=True);event('Z','RELEASE',ctrl=True)
        else:
            cancel()
        assert tool.settings()==original and not tool.adjustment_activity(), action
    for action in ('profile','twist','profile_bias','segment_bias','mirrored_bias'):
        k=tool.physical_actions[action]
        event(k)
        event(k,'RELEASE')
        assert tool.held_adjustment and tool.adjustment.latched, action
        before=getattr(tool,action)
        event('MOUSEMOVE','NOTHING',x=100)
        assert getattr(tool,action)!=before, action
        event(k,x=100)
        event(k,'RELEASE',x=100)
        assert tool.held_adjustment is None and tool in poly._sessions.values()
        event(k)
        event(k,'RELEASE')
        event(k)
        event(k,'RELEASE')
        assert getattr(tool,action)==0 and tool.held_adjustment is None, action
    tool.inset=tool.shift=0
    tool.refresh_shape()
    tool.numeric_target=None
    event('NUMPAD_2')
    assert not tool.numeric_entry and tool in poly._sessions.values()
    choose_control('shift')
    event('NUMPAD_2')
    assert gestures.gizmo_hidden(tool)
    text('0mm')
    assert math.isclose(tool.shift,.02,rel_tol=1e-5)
    assert 'mm' in bevel_readout.label(tool,context,'shift') and tool.cursor_readout
    # Keep real focus inside the disposable viewport during this drawing tick;
    # leaving it deliberately closes numeric entry now.
    context.window.cursor_warp(context.region.x+40, context.region.y+40)
    yield  # Actually draw the bubble with the ordinary drag readout disabled.
    accept()
    assert not gestures.gizmo_hidden(tool)
    prefs.bevel_gizmo_scale = 180
    prefs.bevel_gizmo_width = 3
    prefs.bevel_gizmo_opacity = .45
    prefs.bevel_gizmo_inset_color = (.1,1.,.2)
    previous_blend = __import__('gpu').state.blend_get()
    tool.draw_handles()
    assert __import__('gpu').state.blend_get()==previous_blend
    yield
    for name in ('scale','width','opacity','inset_color'):
        prop = prefs.bl_rna.properties['bevel_gizmo_'+name]
        setattr(prefs,'bevel_gizmo_'+name,tuple(prop.default_array) if prop.is_array else prop.default)
    assert tool in poly._sessions.values() and num._distance_unit=='mm'
    r = context.region
    context.window.event_simulate(type='NUMPAD_2',value='PRESS',x=r.x+40,y=r.y+40)
    yield
    context.window.event_simulate(type='NUMPAD_2',value='RELEASE',x=r.x+40,y=r.y+40)
    yield
    event('FIVE',ascii='5')
    text('/2')
    assert math.isclose(tool.shift,.0125,rel_tol=1e-5)
    accept()
    event('Z',ctrl=True)
    event('Z','RELEASE',ctrl=True)
    assert math.isclose(tool.shift,.02,rel_tol=1e-5)
    event('NUMPAD_3')
    text('cm')
    assert math.isclose(tool.shift,.03,rel_tol=1e-5)
    cancel()
    assert math.isclose(tool.shift,.02,rel_tol=1e-5) and num._distance_unit=='mm'
    event('NUMPAD_2')
    text('/0')
    assert tool.numeric_entry['error']=='Division by zero'
    event('NUMPAD_ENTER')
    event('NUMPAD_ENTER','RELEASE')
    assert tool.numeric_entry
    event('BACK_SPACE')
    text('4')
    accept()
    assert math.isclose(tool.shift,.0005,rel_tol=1e-5)
    event('NUMPAD_9')
    event('WINDOW_DEACTIVATE','NOTHING')
    assert tool.numeric_entry is None and math.isclose(tool.shift,.0005,rel_tol=1e-5)
    event('R')
    assert tool.numeric_target[1] != tool.numeric_scope()
    event('NUMPAD_7')
    assert tool.numeric_entry is None
    tool.shift = .01
    tool.segments = 4
    tool.refresh_shape()
    tool.checkpoint()
    count = len(tool.previous_stages)
    event('T');event('T','RELEASE')
    event('NUMPAD_2');event('NUMPAD_0');accept()
    event('SPACE')
    event('NUMPAD_5')
    assert tool.numeric_target.chain and math.isclose(tool.twist,math.radians(25),abs_tol=1e-6)
    cancel();event('SPACE','RELEASE')
    event('SPACE')
    event('EQUAL',ascii='=')
    text('-45')
    assert all(math.isclose(stage[4][7],-math.pi/4,abs_tol=1e-6)
               for stage in tool.selection_snapshot()['effective'])
    accept();event('SPACE','RELEASE')
    event('Z',ctrl=True);event('Z','RELEASE',ctrl=True)
    assert math.isclose(tool.twist,math.radians(20),abs_tol=1e-6)
    event('Z',ctrl=True);event('Z','RELEASE',ctrl=True)
    event(tool.physical_actions['profile'])
    assert gestures.gizmo_hidden(tool)
    event('MOUSEMOVE','NOTHING',x=70)
    assert event('MIDDLEMOUSE')=={'PASS_THROUGH'}
    event(tool.physical_actions['profile'],'RELEASE')
    assert not gestures.gizmo_hidden(tool) and len(tool.previous_stages)==count
    event('SPACE')
    event('V');event('V','RELEASE')
    event('EQUAL',ascii='=')
    event('NUMPAD_4');event('NUMPAD_5')
    assert tool.numeric_entry['prop']=='bend_angle' and not tool.numeric_entry['absolute']
    assert math.isclose(sum(s[4][26] for s in tool.selection_snapshot()['effective']),math.pi/4,abs_tol=1e-6)
    assert tool.numeric_target.chain
    cancel()
    event('SPACE','RELEASE')
    event('SPACE')
    event(tool.physical_actions['twist'])
    event('MOUSEMOVE','NOTHING',x=70)
    event(tool.physical_actions['twist'],'RELEASE',x=70)
    event('SPACE','RELEASE')
    prefs.bevel_enable_twist = False
    event('NUMPAD_9')
    assert tool.numeric_entry is not None  # Active tool retains its feature snapshot.
    cancel()
    prefs.bevel_enable_twist = True
    event('NUMPAD_9')
    text('0')
    accept()
    assert math.isclose(tool.twist-tool.previous_stages[-1][-1][4][7],0,abs_tol=1e-5)
    assert tool.twist > math.pi/2 and tool.previous_stages[-1][-1][4][7] > math.pi/2
    event('Z',ctrl=True)
    event('Z','RELEASE',ctrl=True)
    assert tool.twist < 1
    event('UP_ARROW',shift=True)
    event('V');event('V','RELEASE')
    event('NUMPAD_4');event('NUMPAD_5')
    assert tool.numeric_entry['prop']=='bend_angle' and tool.numeric_entry['absolute']
    cancel()
    assert not tool.adjustment_activity()
    event('RIGHTMOUSE')
    event('MOUSEMOVE','NOTHING',x=60)
    event('RIGHTMOUSE','RELEASE',x=60)
    counts = tool.selected_counts()
    event('NUMPAD_6')
    assert tool.selected_counts()==[min(64,n+6-counts[0]) for n in counts]
    accept()
    event('DOWN_ARROW')
    # A unit letter must stay in the expression, even when C/D are modal actions.
    choose_control('inset')
    event('NUMPAD_2')
    text('*5cm')
    accept()
    assert math.isclose(tool.inset,.1,rel_tol=1e-5)
    event('NUMPAD_1')
    accept()
    assert math.isclose(tool.inset,.01,rel_tol=1e-5)
    # Finish normally and let the host perform its Undo boundary.
    event('RET')
    yield
    assert not poly._sessions

    for mode, invoke, prop in (
        ((False,True,False),bpy.ops.mesh.modestbevel_edge_bevel,'amount'),
        ((True,False,False),bpy.ops.mesh.modestbevel_vertex_bevel,'amount')):
        context.tool_settings.mesh_select_mode = mode
        bpy.ops.mesh.select_all(action='SELECT')
        assert invoke('INVOKE_DEFAULT')=={'RUNNING_MODAL'}
        tool = next(iter(edge._active.values()))
        assert event('NUMPAD_PERIOD') == {'PASS_THROUGH'}
        assert tool.numeric_entry is None
        count = tool.edge_bevel_segments
        event('D');event('D','RELEASE')
        event('PERIOD',ascii='.');event('NUMPAD_7')
        assert math.isclose(tool.edge_bevel_profile,.7,abs_tol=1e-6)
        cancel()
        scale = context.preferences.system.ui_scale
        event('RIGHTMOUSE')
        event('MOUSEMOVE','NOTHING',x=40+int(12*scale))
        assert tool.edge_bevel_segments == count
        event('MOUSEMOVE','NOTHING',x=40+math.ceil(18*scale))
        assert tool.edge_bevel_segments == count+1
        event('RIGHTMOUSE','RELEASE')

        assert not gestures.gizmo_hidden(tool)
        event('LEFTMOUSE')
        assert gestures.gizmo_hidden(tool)
        event('MOUSEMOVE','NOTHING',x=50)
        event('LEFTMOUSE','RELEASE',x=50)
        assert not gestures.gizmo_hidden(tool)
        k=tool.physical_actions['profile']
        event(k)
        event(k,'RELEASE')
        assert tool.drag and tool.adjustment.latched
        old_profile=tool.edge_bevel_profile
        event('MOUSEMOVE','NOTHING',x=100)
        assert tool.edge_bevel_profile!=old_profile
        event(k,x=100)
        event(k,'RELEASE',x=100)
        assert tool.drag is None and tool in edge._active.values()
        tool.numeric_target = num.NumericTarget(prop, tool.numeric_scope(), False)
        original = tool.amount
        event('NUMPAD_1')
        text('mm/2')
        assert math.isclose(tool.amount,.0005,rel_tol=1e-5)
        accept()
        assert tool in edge._active.values()
        event('Z',ctrl=True)
        event('Z','RELEASE',ctrl=True)
        assert tool.amount==original
        event(tool.physical_actions['profile'])
        assert gestures.gizmo_hidden(tool)
        assert event('MIDDLEMOUSE')=={'PASS_THROUGH'}
        event(tool.physical_actions['profile'],'RELEASE')
        assert not tool.drag and not gestures.gizmo_hidden(tool)
        event('RIGHTMOUSE')
        event('MOUSEMOVE','NOTHING',x=80)
        event('RIGHTMOUSE','RELEASE',x=80)
        event('NUMPAD_2')
        text('.5')
        assert 'whole number' in tool.numeric_entry['error']
        cancel()
        assert tool in edge._active.values()
        tool.cleanup()
        yield
    num._distance_unit = None


steps = run()
def tick():
    try:
        window = bpy.context.window_manager.windows[0]
        area = next(a for a in window.screen.areas if a.type=='VIEW_3D')
        region = next(r for r in area.regions if r.type=='WINDOW')
        with bpy.context.temp_override(window=window,area=area,region=region):
            next(steps)
    except StopIteration:
        print('BEVEL NUMBERS PASSED',flush=True)
        os._exit(0)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
    return .3

bpy.app.timers.register(tick,first_interval=1)

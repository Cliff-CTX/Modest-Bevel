"""Disposable Blender regression for walking and extending bevel stage selection."""
import os,sys,math,traceback
from pathlib import Path
from types import SimpleNamespace
import bpy,bmesh
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def geometry(bm):
 return len(bm.faces), sorted(tuple(round(v,6) for v in vert.co) for vert in bm.verts)

def run():
 if 'modest_bevel' not in bpy.context.preferences.addons:
  bpy.ops.preferences.addon_enable(module='modest_bevel')
 from modest_bevel import polygon_bevel as poly
 prefs=bpy.context.preferences.addons['modest_bevel'].preferences
 prefs.automatic_update_checks=False
 prefs.polygon_bevel=True
 prefs.bevel_controls='PRO'
 if bpy.context.mode=='EDIT_MESH':
  bpy.ops.object.mode_set(mode='OBJECT')
 bpy.ops.mesh.primitive_plane_add()
 bpy.ops.object.mode_set(mode='EDIT')
 bpy.context.tool_settings.mesh_select_mode=(False,False,True)
 ctx=bpy.context
 assert bpy.ops.mesh.modestbevel_polygon_bevel('INVOKE_DEFAULT')=={'RUNNING_MODAL'}
 tool=next(iter(poly._sessions.values()))
 def event(key,value='PRESS',x=30,y=40,**mods):
  r=ctx.region
  data=dict(type=key,value=value,mouse_x=r.x+x,mouse_y=r.y+y,mouse_region_x=x,mouse_region_y=y,ctrl=False,alt=False,shift=False,oskey=False,is_repeat=False,ascii='')
  data.update(mods)
  result=tool.modal(ctx,SimpleNamespace(**data))
  assert 'CANCELLED' not in result,(key,result)
  return result
 def tap(key,**mods):
  event(key,**mods)
  event(key,'RELEASE',**mods)
 def states():
  return poly.resolved_stages([h[-1] for h in tool.previous_stages]+[tool.settings()])
 for _ in range(3):
  tool.inset=.05;tool.shift=.5;tool.segments=4
  tool.refresh_shape()
  tap('R')
 tool.inset=.05;tool.shift=.5;tool.segments=4
 tool.refresh_shape()
 baseline=states()
 tap('UP_ARROW')
 assert tool.walking_scope()==(2,2)
 assert tool.active_stage_outline
 assert tool.active_stage_surface
 tap('UP_ARROW')
 assert tool.walking_scope()==(1,1)
 tap('UP_ARROW',shift=True)
 assert tool.walking_scope()==(0,1)
 tap('DOWN_ARROW',shift=True)
 assert tool.walking_scope()==(1,1)
 tap('DOWN_ARROW',shift=True)
 assert tool.walking_scope()==(1,2)
 assert tool.span_surface and tool.active_stage_surface
 assert states()==baseline
 key=tool.action_keys['profile']
 tap(key)
 event('MOUSEMOVE','NOTHING',x=65)
 tap(key)
 shaped=states()
 assert shaped[1][4][6]>0 and shaped[2][4][6]>0
 assert shaped[0]==baseline[0] and shaped[3]==baseline[3]
 for action,index in (('profile_bias',8),('segment_bias',9),('mirrored_bias',17)):
  key=tool.action_keys[action]
  tap(key)
  event('MOUSEMOVE','NOTHING',x=65)
  tap(key)
  assert all(states()[i][4][index]>0 for i in (1,2))
  tap(key);tap(key)
  assert all(states()[i][4][index]==0 for i in (1,2))
 assert states()==shaped
 # Draw the actual live settings popup and verify its edit scope.
 popup_class=poly.MODESTBEVEL_OT_polygon_bevel_settings
 original_invoke=popup_class.invoke
 popups=[]
 def capture_popup(self,context,item):
  popups.append(self)
  return original_invoke(self,context,item)
 popup_class.invoke=capture_popup
 assert bpy.ops.mesh.modestbevel_polygon_bevel_settings('INVOKE_DEFAULT')=={'RUNNING_MODAL'}
 yield
 popup=popups[-1]
 popup.profile_bias=.25
 assert popup.check(ctx)
 assert all(math.isclose(states()[i][4][8],.25,abs_tol=1e-6) for i in (1,2))
 ctx.window.event_simulate(type='ESC',value='PRESS')
 yield
 ctx.window.event_simulate(type='ESC',value='RELEASE')
 yield
 popup_class.invoke=original_invoke
 assert not tool.popup_open and poly._sessions
 tap(tool.action_keys['profile_bias']);tap(tool.action_keys['profile_bias'])
 assert states()==shaped
 tap('X')
 event('NUMPAD_2')
 event('TEXTINPUT',ascii='0cm')
 tap('NUMPAD_ENTER')
 assert math.isclose(states()[2][0],.2,abs_tol=1e-6)
 assert math.isclose(states()[1][0],.2,abs_tol=1e-6)
 assert states()[0][0]==baseline[0][0] and states()[3][0]==baseline[3][0]
 tap('Z',ctrl=True)
 assert states()==shaped
 tap('RIGHTMOUSE')
 # A second click resets the selected stages and cancels pending Apply.
 tap('RIGHTMOUSE')
 assert tool.selected_counts()==[1,1] and tool.apply_timer is None
 assert states()[0][2]==4 and states()[3][2]==4
 tap('Z',ctrl=True)
 assert tool.selected_counts()==[4,4]
 tap(tool.action_keys['profile_mode'])
 assert tool.walk_cage
 assert states()[2][4][19]=='CAGE'
 tap('Z',ctrl=True)
 assert not tool.walk_cage
 tap('Z',ctrl=True,shift=True)
 assert tool.walk_cage
 key=tool.action_keys['twist']
 tap(key)
 event('MOUSEMOVE','NOTHING',x=65)
 tap(key)
 assert states()[2][4][25]>0
 assert states()[0]==baseline[0] and states()[3]==baseline[3]
 tool.draw_wire()
 yield
 tap(tool.action_keys['profile_mode'])
 assert not tool.walk_cage
 tap(tool.action_keys['profile_mode'])
 assert tool.walk_cage
 # Walk back to the newest stage. Later stages have remained editable.
 tap('DOWN_ARROW')
 assert not tool.stage_selection.active
 assert len(tool.previous_stages)==3
 assert states()[1][4][6]>0 and states()[2][4][6]>0
 # Preview and Apply must agree after editing an earlier stage.
 captured=[]
 klass=poly.MODESTBEVEL_OT_polygon_bevel
 original=klass.surface_batch
 def capture(self,bm,*args):
  captured.append(geometry(bm))
  return original(self,bm,*args)
 klass.surface_batch=capture
 tool.preview()
 expected=captured[-1]
 klass.surface_batch=original
 event('RET')
 assert not poly._sessions
 assert geometry(bmesh.from_edit_mesh(ctx.edit_object.data))==expected
 yield

def tick():
 try:
  w=bpy.context.window_manager.windows[0]
  a=next(a for a in w.screen.areas if a.type=='VIEW_3D')
  r=next(r for r in a.regions if r.type=='WINDOW')
  with bpy.context.temp_override(window=w,area=a,region=r):
   next(steps)
 except StopIteration:
  print('STAGE SELECTION PASSED',flush=True);os._exit(0)
 except Exception:
  traceback.print_exc();sys.stderr.flush();os._exit(1)
 return .3
if __name__ == '__main__':
 steps=run()
 bpy.app.timers.register(tick,first_interval=1)

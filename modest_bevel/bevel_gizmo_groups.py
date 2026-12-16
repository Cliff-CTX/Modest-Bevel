# SPDX-License-Identifier: GPL-3.0-or-later
"""Session gizmo additions, revealed after finishing a shaping adjustment.

Drawing and picking share one layout. Native bevel gesture adapters continue
to own changes, scope, numeric entry and Undo.
"""
from dataclasses import dataclass
from math import cos, sin, pi, tanh

import gpu
from mathutils import Vector
from gpu_extras.batch import batch_for_shader

from .bevel_lines import bind_lines
from .bevel_readout import scope_label
from .bevel_bindings import undo_requested


GROUPS = {'profile':('PROFILE',('profile',)), 'twist':('TWIST',('twist',)),
          'bend_angle':('BEND',('bend_angle','bend_direction')),
          'bend_direction':('BEND',('bend_angle','bend_direction'))}
ALIASES = {'edge_bevel_profile':'profile','edge_bevel_segments':'segments',
           'miter_offset':'support','amount':'inset','percent':'inset',
           'span_profile':'profile','span_profile_bias':'profile_bias',
           'span_segment_bias':'segment_bias','span_bias':'mirrored_bias',
           'span_twist':'twist'}


@dataclass(frozen=True)
class GroupState:
    name: str
    active: str
    actions: tuple
    scope: str


@dataclass
class Control:
    action: str
    paths: tuple
    markers: tuple


@dataclass
class GroupLayout:
    state: GroupState
    center: Vector
    radius: float
    controls: tuple


def state(tool):
    """The active gesture, even while its gizmos are hidden."""
    chain=getattr(tool,'chain_gesture',None)
    held=getattr(tool,'held_adjustment',None)
    drag=getattr(tool,'drag',None)
    action=None
    if chain:
        action=tool.key_actions.get(chain['key'],chain['prop'])
    elif held:
        action=tool.key_actions.get(held[0])
    elif getattr(tool,'segment_drag',None) is not None:
        action='segments'
    elif isinstance(drag,dict):
        action=drag['axis'][0] if drag['axis'] else 'bevel'
    elif drag:
        handle=getattr(tool,'handle_drag',None)
        action=handle[0] if handle else 'bevel'
    if action is None:
        return None
    action=ALIASES.get(action,action)
    name,actions=GROUPS.get(action,('BEVEL',()))
    return GroupState(name,action,actions,scope_label(tool))


def completed(tool, previous, current, event):
    """Reveal a used function only after release/confirmation, not activation."""
    if previous is None or (current and previous.active==current.active):
        return
    if event and (event.type=='ESC' or undo_requested(event)):
        return
    if previous.active not in GROUPS:
        return
    if not getattr(tool,'supports_polygon_directions',False) and previous.active!='profile':
        return
    added=getattr(tool,'gizmo_added',None)
    if added is None:
        added=tool.gizmo_added=set()
    added.update(GROUPS[previous.active][1])


def visible(tool, prefs):
    from .bevel_gestures import gizmo_hidden
    return prefs.bevel_show_gizmo and not gizmo_hidden(tool)


def value(tool, action):
    if not getattr(tool,'supports_polygon_directions',False):
        return tool.edge_bevel_profile if action=='profile' else 0.
    if tool.stage_selection.active and action in tool.stack_option_names:
        return tool.selection_view()[4][tool.stack_option_names.index(action)]
    return getattr(tool,action,0.)


def layout(tool, context, handles, scale):
    prefs=context.preferences.addons[__package__].preferences
    if not handles or not prefs.bevel_show_shaping_gizmos or not visible(tool,prefs):
        return None
    added=getattr(tool,'gizmo_added',set())
    polygon=getattr(tool,'supports_polygon_directions',False)
    allowed={'profile'} if tool.enabled_features['profile'] else set()
    if polygon:
        if tool.enabled_features['twist']:allowed.add('twist')
        if tool.enabled_features['bend']:allowed.update(('bend_angle','bend_direction'))
    actions=added & allowed
    if not actions:
        return None
    padding=8*scale
    radius=min(max(28.,prefs.bevel_gizmo_length*.85)*scale,
               max(1.,(tool.region.width-2*padding)/6.85),
               max(1.,(tool.region.height-2*padding)/3.55))
    origin=next(iter(handles.values()))[0].copy()
    # Reserve every slot, even before it is added. Move the arrangement once
    # at viewport edges so controls never collapse onto one another or jump
    # when another function joins the session gizmo.
    anchor=Vector((max(3.8*radius+padding,min(origin.x,tool.region.width-3.05*radius-padding)),
                   max(2.8*radius+padding,min(origin.y,tool.region.height-.75*radius-padding))))
    controls=[]
    def center(dx,dy):
        return anchor+Vector((dx*radius,dy*radius))
    def circle(p,r,start=0.,sweep=2*pi):
        return tuple(p+Vector((r*cos(start+sweep*i/64),r*sin(start+sweep*i/64))) for i in range(65))
    if 'profile' in actions:
        p=center(-2.8,-.25)
        amount=value(tool,'profile')
        amount=(amount/max(abs(tool.shift),abs(tool.inset),.001) if polygon else (amount-.5)*2)
        bulge=.55*tanh(amount)
        path=tuple(p+Vector((bulge*sin(pi*i/32),-.85+1.7*i/32))*radius for i in range(33))
        marker=p+Vector((bulge+.35,0))*radius
        controls.append(Control('profile',(path,(p+Vector((bulge,0))*radius,marker)),(marker,)))
    if 'twist' in actions:
        p=center(-.3,-2.15);r=.6*radius;angle=value(tool,'twist')
        marker=p+Vector((cos(angle),sin(angle)))*r
        controls.append(Control('twist',(circle(p,r),),(marker,)))
    if 'bend_angle' in actions:
        p=center(2.25,-1.5)
        angle=max(-2*pi,min(2*pi,value(tool,'bend_angle')))
        direction=value(tool,'bend_direction')
        marker=p+Vector((cos(angle),sin(angle)))*radius*.43
        controls.append(Control('bend_angle',(circle(p,.43*radius,0,pi),circle(p,.43*radius,0,angle)),(marker,)))
        marker=p+Vector((cos(direction),sin(direction)))*radius*.78
        controls.append(Control('bend_direction',(circle(p,.78*radius),(p,marker)),(marker,)))
    return GroupLayout(GroupState('SESSION','',tuple(c.action for c in controls),scope_label(tool)),
                       origin,radius,tuple(controls))


def pick(group, mouse, scale, tip_scale=1., stem_width=1.4):
    markers=[((mouse-marker).length,c.action) for c in group.controls for marker in c.markers]
    if markers and min(markers)[0]<=max(10,6*tip_scale)*scale:
        return min(markers)[1]
    candidates=[]
    for control in group.controls:
        for path in control.paths:
            for a,b in zip(path,path[1:]):
                vector=b-a
                t=max(0.,min(1.,(mouse-a).dot(vector)/max(vector.length_squared,1e-12)))
                candidates.append(((mouse-a-vector*t).length,control.action))
    return min(candidates)[1] if candidates and min(candidates)[0]<=max(6,stem_width*.8+3)*scale else None


def _polygon(tool, points, color):
    positions=[(*point,0) for i in range(1,len(points)-1) for point in (points[0],points[i],points[i+1])]
    tool.surface_shader.bind()
    batch_for_shader(tool.surface_shader,'TRIS',{'pos':positions,'color':[color]*len(positions)}).draw(tool.surface_shader)


def draw(tool, context, group, scale):
    prefs=context.preferences.addons[__package__].preferences
    if not visible(tool,prefs):return
    blend,depth,mask=gpu.state.blend_get(),gpu.state.depth_test_get(),gpu.state.depth_mask_get()
    try:
        gpu.state.blend_set('ALPHA');gpu.state.depth_test_set('NONE');gpu.state.depth_mask_set(False)
        if getattr(tool,'gizmo_line_shader',None) is None:
            tool.gizmo_line_shader=gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        for control in group.controls:
            base=prefs.bevel_gizmo_shift_color if control.action in {'twist','bend_direction'} else prefs.bevel_gizmo_inset_color
            color=(*base,prefs.bevel_gizmo_opacity)
            shader=tool.gizmo_line_shader
            bind_lines(shader,gpu.state.viewport_get()[2:],prefs.bevel_gizmo_width*scale,context.preferences.system.use_edit_mode_smooth_wire)
            shader.uniform_float('color',color)
            points=[(*p,0) for path in control.paths for a,b in zip(path,path[1:]) for p in (a,b)]
            if points:batch_for_shader(shader,'LINES',{'pos':points}).draw(shader)
            for marker in control.markers:
                r=4*scale*prefs.bevel_gizmo_tip_scale/100
                _polygon(tool,tuple(marker+Vector((cos(i*pi/2),sin(i*pi/2)))*r for i in range(4)),color)
    finally:
        gpu.state.blend_set(blend);gpu.state.depth_test_set(depth);gpu.state.depth_mask_set(mask)


class GizmoEvent:
    def __init__(self, source, key):
        self.source,self.type=source,key
        self.original_type=getattr(source,'original_type',source.type)
    def __getattr__(self,name):return getattr(self.source,name)


def input_event(tool, context, event, scale):
    physical=getattr(event,'original_type',event.type)
    if physical in tool.gizmo_ignored_releases and event.value=='RELEASE':
        tool.gizmo_ignored_releases.remove(physical)
        return event,{'RUNNING_MODAL'}
    bridge=tool.gizmo_mouse_action
    if bridge and physical=='LEFTMOUSE' and event.value=='RELEASE':
        tool.gizmo_mouse_action=None
        return GizmoEvent(event,bridge),None
    prefs=context.preferences.addons[__package__].preferences
    if (not visible(tool,prefs) or physical!='LEFTMOUSE' or event.value!='PRESS'
            or event.ctrl or event.alt or event.shift or event.oskey):
        return event,None
    mouse=Vector((event.mouse_x-tool.region.x,event.mouse_y-tool.region.y))
    if tool.picked_handle(context,mouse):return event,None
    group=layout(tool,context,tool.handles(context),scale)
    if group is None:return event,None
    action=pick(group,mouse,scale,prefs.bevel_gizmo_tip_scale/100,prefs.bevel_gizmo_width)
    if action is None:return event,None
    tool.end_gizmo_adjustment()
    key=tool.action_keys[action]
    tool.gizmo_mouse_action=key
    return GizmoEvent(event,key),None

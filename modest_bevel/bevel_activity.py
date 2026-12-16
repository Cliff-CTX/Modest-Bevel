# SPDX-License-Identifier: GPL-3.0-or-later
"""Tool-owned adjustment activity shared by capture, gizmos and feedback.

This adapter is the only observer that understands the native tools' gesture
storage. Geometry, value changes and selection policies remain in the tools.
"""
from typing import NamedTuple

ALIASES = {'edge_bevel_profile':'profile','edge_bevel_segments':'segments',
           'miter_offset':'support','amount':'inset','percent':'inset',
           'span_profile':'profile','span_profile_bias':'profile_bias',
           'span_segment_bias':'segment_bias','span_bias':'mirrored_bias',
           'span_twist':'twist'}


class Activity(NamedTuple):
    action: str
    prop: object
    key: str
    latched: bool
    show_value: bool

    @property
    def capture_key(self):
        return None if self.latched else self.key

    @property
    def readout_property(self):
        return self.prop if self.show_value else None


class ReadoutValue(NamedTuple):
    value: object
    is_change: bool = False
    counts: tuple = ()


class AdjustmentOwner:
    def readout_value(self, prop):
        """Resolve display semantics without exposing native gesture storage."""
        gesture=getattr(self,'chain_gesture',None)
        selected_change=bool(gesture and gesture.get('selection'))
        value=gesture['delta'] if selected_change else getattr(self,prop)
        counts=(tuple(self.last_drag_counts)
                if prop=='segments' and getattr(self,'drag_counts',None) else ())
        return ReadoutValue(value,selected_change,counts)

    def adjustment_activity(self):
        chain=getattr(self,'chain_gesture',None)
        held=getattr(self,'held_adjustment',None)
        drag=getattr(self,'drag',None)
        if chain:
            key,prop=chain['key'],chain['prop']
            action=self.key_actions.get(key,prop)
            latched=self.chain_adjustment.key==key and self.chain_adjustment.latched
            show=chain['moved']
        elif held:
            key=held[0];prop=self.adjusted_property(key)
            action=self.key_actions.get(key,prop)
            latched=self.adjustment.key==key and self.adjustment.latched;show=self.adjustment.moved
        elif getattr(self,'segment_drag',None) is not None:
            key='RIGHTMOUSE';prop='cage_segments' if self.in_cage() else 'segments'
            action='segments';latched=False;show=self.segment_moved
        elif isinstance(drag,dict):
            key=drag['key'];prop=drag['axis'][0] if drag['axis'] else None
            action=prop or 'bevel';latched=self.adjustment.key==key and self.adjustment.latched;show=drag['moved']
        elif drag:
            key='LEFTMOUSE';handle=getattr(self,'handle_drag',None)
            prop=('inset' if handle[0]=='inset' else 'shift') if handle else {'Inset':'inset','Shift':'shift'}.get(self.axis or self.stroke_axis)
            action=handle[0] if handle else 'bevel'
            latched=self.adjustment.key==key and self.adjustment.latched;show=True
        else:
            return None
        return Activity(ALIASES.get(action,action),prop,key,latched,show)

    def end_gizmo_adjustment(self):
        from .bevel_bindings import CANONICAL
        activity=self.adjustment_activity()
        if activity and activity.capture_key:
            action=next((name for name,key in CANONICAL.items() if key==activity.key),None)
            physical=self.physical_actions.get(action,activity.key)
            if physical!='LEFTMOUSE':self.gizmo_ignored_releases.add(physical)
        if getattr(self,'chain_gesture',None):self.end_chain_gesture()
        self.checkpoint()
        self.adjustment.cancel()
        if hasattr(self,'chain_adjustment'):
            self.chain_adjustment.cancel();self.chain_tap=None
        self.drag=None
        if hasattr(self,'held_adjustment'):
            self.held_adjustment=self.segment_drag=self.handle_drag=None
            self.last_click=self.click_origin=None
            self.await_axis_press=True

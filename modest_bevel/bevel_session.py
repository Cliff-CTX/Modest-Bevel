# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared event lifecycle for live bevel sessions.

Tools own native handling, cleanup and whether their session is still alive.
This module owns routing order and the presentation updates after handling.
"""
from .bevel_bindings import translate
from .bevel_gestures import gizmo_hidden
from .bevel_gizmo_groups import state as gizmo_state
from .bevel_ui import route_interface, update_capture, gesture_context
from . import bevel_numbers, bevel_readout, bevel_feedback, bevel_status


def modal(tool, context, event):
    # Bevel uses the latest MOUSEMOVE, never the path between samples.
    # Keep captured drags private and leave other editors' samples alone.
    if event.type == 'INBETWEEN_MOUSEMOVE':
        return {'RUNNING_MODAL'} if getattr(tool, 'interface_drag_key', None) else {'PASS_THROUGH'}
    event = translate(tool, event)
    try:
        feedback_result = bevel_feedback.input_event(tool, context, event)
        if feedback_result is not None:
            if not feedback_result & {'FINISHED', 'CANCELLED'}:
                bevel_status.update(tool, context)
            return feedback_result
        routed = route_interface(tool, context, event)
        if routed is not None:
            return routed
        with gesture_context(tool, context):
            hidden = gizmo_hidden(tool)
            before_group = gizmo_state(tool)
            event, routed_gizmo = tool.gizmo_input(context, event)
            result = routed_gizmo if routed_gizmo is not None else tool.handle(context, event)
            if not result & {'FINISHED', 'CANCELLED'}:
                tool.update_gizmo_group(before_group, event)
            update_capture(tool, event, result)
            if tool.session_alive() and not event.type.startswith('TIMER'):
                if hidden != gizmo_hidden(tool) or before_group != gizmo_state(tool):
                    tool.region.tag_redraw()
                bevel_numbers.observe(tool)
                bevel_readout.update(tool, context, event)
                bevel_feedback.update(tool, context, event)
                if 'PASS_THROUGH' in result:
                    bevel_status.clear(tool)
                else:
                    bevel_status.update(tool, context)
            return result
    except Exception as exc:
        tool.cleanup()
        tool.report({'ERROR'}, str(exc))
        return {'CANCELLED'}

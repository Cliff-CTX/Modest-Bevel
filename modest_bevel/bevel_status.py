# SPDX-License-Identifier: GPL-3.0-or-later
"""Contextual native status-bar hints, shared by all three bevel operators."""
from . import bevel_gizmo_groups as groups, bevel_readout

_owner = None


def clear(tool):
    global _owner
    if _owner is not tool:
        return
    try:
        tool.status_workspace.status_text_set(None)
    except ReferenceError:
        pass
    tool.status_message = None
    _owner = None


def message(tool, context):
    keys = tool.shortcut_labels
    polygon = getattr(tool, 'supports_polygon_directions', False)
    title = 'Polygon Bevel' if polygon else tool.bl_label.removeprefix('Modo ')
    scope = bevel_readout.scope_label(tool)
    parts = [title]
    if scope not in {'Current stage', 'Selected edges', 'Selected vertices'}:
        parts.append(scope)
    if getattr(tool, 'feedback_drag', None):
        return 'Feedback Panel · Drag header to move · Release LMB to place · Esc restores position'
    if tool.numeric_entry:
        return ' · '.join(parts + ['Typing value / units / math', 'Enter Confirm', 'Esc Restore'])
    if getattr(tool, 'stack_current', None) is not None:
        return ' · '.join(parts + [f'Stack {tool.stack_position}/{len(tool.stack_entries)}',
            f'{tool.history_modifier.title()} + wheel Browse', 'Edit to adopt',
            f'{keys["apply"]} Apply', f'{keys["cancel"]} Current'])
    current = groups.state(tool)
    prop = None
    if current:
        action = current.active
        prop = {'support':'miter_offset', 'inset':'inset' if polygon else tool.amount_field(),
                'segments':'segments' if polygon else 'edge_bevel_segments',
                'profile':'profile' if polygon else 'edge_bevel_profile'}.get(action, action)
        if prop in tool.properties.bl_rna.properties:
            parts.append(bevel_readout.label(tool, context, prop))
        else:
            parts.append('Drag to choose axis')
        shaping = action in {'profile','profile_bias','segment_bias','mirrored_bias',
                             'twist','bend_angle','bend_direction'}
        if shaping:
            key = keys[action]
            chain = getattr(tool, 'chain_gesture', None)
            adjustment = tool.chain_adjustment if chain else tool.adjustment
            parts.append(f'{key}/{keys["drag"]} Confirm' if adjustment.latched else f'Release {key} Stop')
            parts.append(f'Double-{key} Reset')
        else:
            parts.append('Release to stop')
        if tool.snap_modifier != 'NONE':
            parts.append(f'{tool.snap_modifier.title()} Snap')
    else:
        parts.append(f'{keys["drag"]} ' + ('Inset / Extrude' if polygon else tool.properties.bl_rna.properties[tool.amount_field()].name))
        support = not polygon and tool.supports_strips and tool.enabled_features['support']
        parts.append(f'{keys["segments"]} ' + ('Segments / Support' if support else 'Segments'))
        if tool.enabled_features['profile']:
            parts.append(f'{keys["profile"]} Profile')
        if polygon and tool.enabled_features['twist']:
            parts.append(f'{keys["twist"]} Twist')
        if polygon and tool.enabled_features['bend']:
            parts.append(f'{keys["bend_angle"]}/{keys["bend_direction"]} Bend')
    parts.extend((f'{keys["apply"]} Apply', f'{keys["cancel"]} Cancel'))
    notice = getattr(tool, 'action_hint', '')
    if not notice and hasattr(tool, 'adjustment_hint'):
        notice = tool.adjustment_hint(prop)
    notice = notice or getattr(tool, 'support_note', '')
    if notice:
        # Prioritize the notice without repeating the full idle shortcut list.
        parts = [parts[0], notice.strip(), *parts[-2:]]
    return ' · '.join(parts)


def update(tool, context=None):
    global _owner
    if context is None:
        import bpy
        context = bpy.context
    workspace = getattr(tool, 'status_workspace', None)
    if workspace is None:
        tool.status_workspace = workspace = tool.window.workspace
    if (tool.popup_open or (getattr(tool, 'interface_paused', False) and not getattr(tool, 'feedback_drag', None))
            or tool.window.workspace != workspace):
        clear(tool)
        return
    text = message(tool, context)
    if _owner is not tool or getattr(tool, 'status_message', None) != text:
        workspace.status_text_set(text)
        tool.status_message = text
        _owner = tool

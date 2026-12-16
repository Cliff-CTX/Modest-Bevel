# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared action bindings, legacy migration and physical-to-modal event routing."""
import json

# Stable internal event codes; physical defaults can change independently.
SHAPING = {'profile':'D', 'twist':'T', 'profile_bias':'F', 'segment_bias':'S',
           'mirrored_bias':'C', 'bend_angle':'V', 'bend_direction':'Z'}
CANONICAL = {**SHAPING, 'all_stages':'SPACE', 'repeat':'R', 'remove_latest':'BACK_SPACE',
            'previous_stage':'UP_ARROW', 'next_stage':'DOWN_ARROW', 'apply':'RET',
            'cancel':'ESC', 'drag':'LEFTMOUSE', 'segments':'RIGHTMOUSE'}
DEFAULTS = {**CANONICAL, 'mirrored_bias':'Z', 'bend_direction':'C'}
LEGACY_DEFAULT_LAYOUT = 'DTFSCV_'
LABELS = {'profile':'Profile', 'twist':'Twist', 'profile_bias':'Profile Bias',
          'segment_bias':'Segment Spacing', 'mirrored_bias':'Center Bias',
          'bend_angle':'Bend Angle', 'bend_direction':'Bend Direction',
          'all_stages':'Hold for All Stages', 'repeat':'Repeat Stage',
          'remove_latest':'Remove Latest Stage', 'previous_stage':'Previous Stage',
          'next_stage':'Next Stage', 'apply':'Apply', 'cancel':'Cancel',
          'drag':'Inset / Extrude / Amount', 'segments':'Segments / Support Edge'}


def bindings(prefs):
    result = DEFAULTS.copy()
    legacy = getattr(prefs, 'bevel_key_layout', LEGACY_DEFAULT_LAYOUT)
    # The obsolete default layout is not a user override of new defaults.
    if legacy == LEGACY_DEFAULT_LAYOUT:
        legacy = ''
    for action, code in zip(('profile','twist','profile_bias','segment_bias','mirrored_bias',None,'all_stages'), legacy):
        if action and code in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ_':
            key = 'SPACE' if code == '_' else code
            owner = next((name for name, value in result.items() if value == key), None)
            if owner and owner != action:
                result[owner] = result[action]
            result[action] = key
    try:
        saved = json.loads(getattr(prefs, 'bevel_bindings', '') or '{}')
        if isinstance(saved, dict):
            for name in DEFAULTS:
                if isinstance(saved.get(name), str):
                    result[name] = saved[name]
    except (ValueError, TypeError):
        pass
    return result


def assign(prefs, action, key):
    current = bindings(prefs)
    other = next((name for name, value in current.items() if value == key and name != action), None)
    if other:
        current[other] = current[action]
    current[action] = key
    prefs.bevel_bindings = json.dumps(current, sort_keys=True)


class ModalEvent:
    def __init__(self, source, key):
        self.source = source
        self.type = key
        self.original_type = source.type

    def __getattr__(self, name):
        return getattr(self.source, name)


def translate(tool, event):
    if (tool.numeric_entry or event.type in tool.numeric_ignored_releases
            or undo_requested(event)):
        return event
    action = next((name for name, value in tool.physical_actions.items() if value == event.type), None)
    if action:
        return ModalEvent(event, CANONICAL[action])
    if event.type in CANONICAL.values():
        return ModalEvent(event, 'BEVEL_UNBOUND_' + event.type)
    return event


def undo_requested(event):
    """Undo belongs to the physical shortcut, not a shaping action's code."""
    return (getattr(event, 'original_type', event.type) == 'Z'
            and event.value == 'PRESS' and event.ctrl and not event.alt)


def key_label(key):
    return {'LEFTMOUSE':'LMB','RIGHTMOUSE':'RMB','RET':'Enter','ESC':'Esc',
            'SPACE':'Space','BACK_SPACE':'Backspace','UP_ARROW':'↑','DOWN_ARROW':'↓'}.get(key, key.replace('_',' ').title())

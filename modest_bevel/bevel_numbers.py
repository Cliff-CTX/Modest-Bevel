# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared numeric entry and bounded arithmetic for the live bevel tools."""
import ast
import math
import operator
import re
from typing import NamedTuple


METRIC = {'mm': .001, 'cm': .01, 'dm': .1, 'm': 1., 'dam': 10., 'hm': 100., 'km': 1000.}
LENGTH_UNITS = dict(METRIC, **{'in': .0254, 'ft': .3048, 'yd': .9144,
                              'mi': 1609.344, 'thou': .0000254})
ALIASES = {'inch':'in','inches':'in','foot':'ft','feet':'ft','yard':'yd','yards':'yd',
           'mile':'mi','miles':'mi','mil':'thou','"':'in', "'":'ft'}
SCENE_UNITS = {'MILLIMETERS': 'mm', 'CENTIMETERS': 'cm', 'METERS': 'm', 'KILOMETERS': 'km',
               'INCHES':'in','FEET':'ft','MILES':'mi'}
NUMPAD = {f'NUMPAD_{i}': str(i) for i in range(10)}
NUMPAD.update({'NUMPAD_PERIOD': '.', 'NUMPAD_MINUS': '-', 'NUMPAD_PLUS': '+',
               'NUMPAD_ASTERIX': '*', 'NUMPAD_SLASH': '/'})
_distance_unit = None


_number = r'(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?'
_quantity = re.compile(r'(' + _number + r""")\s*([a-zA-Z]+|["'])?""")
_binary = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def allowed_units(mode):
    if mode == 'METRIC':
        return set(METRIC)
    if mode == 'IMPERIAL':
        return set(LENGTH_UNITS)-set(METRIC)
    return set(LENGTH_UNITS)


def calculate(expression, unit='', scale_length=1., mode='BOTH'):
    """Return a value in Blender units and the last explicitly typed length unit."""
    if not expression.strip():
        raise ValueError('Type a number')
    if len(expression) > 128:
        raise ValueError('Expression is too long')
    suffixes = [ALIASES.get(m.group(2).lower(),m.group(2).lower())
                for m in _quantity.finditer(expression) if m.group(2)]
    if suffixes and unit not in LENGTH_UNITS:
        raise ValueError('Unit suffixes apply to distances')
    if suffixes and any(s not in LENGTH_UNITS for s in suffixes):
        raise ValueError('Use a length unit such as mm, cm, m, in or ft')
    if any(s not in allowed_units(mode) for s in suffixes):
        raise ValueError('Unit is disabled in Numeric Units preferences')
    chosen = suffixes[-1] if suffixes else unit
    quantities = {}

    def quantity(match):
        number, suffix = match.groups()
        if not suffix:
            return repr(float(number))
        name = f'_distance_{len(quantities)}'
        suffix = ALIASES.get(suffix.lower(),suffix.lower())
        quantities[name] = float(number)*LENGTH_UNITS[suffix]/LENGTH_UNITS[chosen]
        return ' ' + name + ' '

    source = _quantity.sub(quantity, expression)
    # Native-style compound lengths such as 1ft 6in or 1'6".
    source = re.sub(r'_distance_\d+(?:\s+_distance_\d+)+',
                    lambda match: '(' + '+'.join(match.group().split()) + ')', source)
    try:
        tree = ast.parse(source.strip(), mode='eval')
        if sum(1 for _ in ast.walk(tree)) > 64:
            raise ValueError('Expression is too long')

        def evaluate(node):
            if isinstance(node, ast.Constant) and type(node.value) in {int, float}:
                return float(node.value), False
            if isinstance(node, ast.Name) and node.id in quantities:
                return quantities[node.id], True
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
                value, distance = evaluate(node.operand)
                return (-value if isinstance(node.op, ast.USub) else value), distance
            if isinstance(node, ast.BinOp) and type(node.op) in _binary:
                left, left_distance = evaluate(node.left)
                right, right_distance = evaluate(node.right)
                if isinstance(node.op, ast.Mult) and left_distance and right_distance:
                    raise ValueError('Multiply a distance by a plain number')
                if isinstance(node.op, ast.Div) and right_distance:
                    raise ValueError('Divide by a plain number')
                return _binary[type(node.op)](left, right), left_distance or right_distance
            raise ValueError('Use numbers, +, -, *, / and parentheses')

        value, _ = evaluate(tree.body)
    except ZeroDivisionError:
        raise ValueError('Division by zero') from None
    except (SyntaxError, OverflowError, RecursionError):
        raise ValueError('Complete the expression') from None
    if not math.isfinite(value):
        raise ValueError('Enter a finite number')
    if chosen in LENGTH_UNITS:
        value *= LENGTH_UNITS[chosen] / scale_length
    elif chosen == 'deg':
        value = math.radians(value)
    if not math.isfinite(value):
        raise ValueError('Enter a finite number')
    return value, suffixes[-1] if suffixes else None


def initialize(tool):
    tool.numeric_entry = None
    tool.numeric_target = None
    tool.numeric_ignored_releases = set()


def sample_unit(tool, context):
    """Eight cached bounding-box corners, sampled once per tool invocation."""
    from mathutils import Vector
    corners = [tool.obj.matrix_world @ Vector(c) for c in tool.obj.bound_box]
    size = max(max(c[i] for c in corners)-min(c[i] for c in corners) for i in range(3))
    size *= context.scene.unit_settings.scale_length
    tool.numeric_size_unit = 'mm' if size < .1 else 'cm' if size < 1 else 'm' if size < 1000 else 'km'
    tool.numeric_size_unit_imperial = 'in' if size < .9144 else 'ft' if size < 1609.344 else 'mi'


class NumericTarget(NamedTuple):
    prop: str
    scope: tuple
    chain: bool

    def valid_for(self, tool):
        return self.scope == tool.numeric_scope()


class NumericEdit(NamedTuple):
    snapshot: object
    absolute: bool = False


def observe(tool):
    """Remember an owned target before releasing its adjustment."""
    if tool.numeric_entry:return
    prop=tool.readout_property()
    if prop:tool.numeric_target=tool.numeric_target_for(prop)


def distance_unit(tool, context):
    units = context.scene.unit_settings
    mode = context.preferences.addons[__package__].preferences.bevel_numeric_units
    allowed = allowed_units(mode)
    fixed = SCENE_UNITS.get(units.length_unit) if units.system != 'NONE' else None
    if _distance_unit in allowed:
        return _distance_unit
    if fixed in allowed:
        return fixed
    imperial = mode == 'IMPERIAL' or (mode == 'BOTH' and units.system == 'IMPERIAL')
    return tool.numeric_size_unit_imperial if imperial else tool.numeric_size_unit


def begin(tool, context, prop, chain=False):
    field = tool.properties.bl_rna.properties[prop]
    units = context.scene.unit_settings
    unit = ''
    if field.subtype == 'DISTANCE':
        unit = distance_unit(tool, context)
    elif field.subtype == 'ANGLE':
        unit = 'rad' if units.system_rotation == 'RADIANS' else 'deg'
    edit = tool.numeric_begin(prop, chain)
    tool.numeric_target = NumericTarget(prop, tool.numeric_scope(), chain)
    tool.numeric_entry = dict(absolute=edit.absolute, prop=prop, chain=chain, text='', error='Type a number', unit=unit,
                              scale=units.scale_length, snapshot=edit.snapshot, explicit=None,
                              mode=context.preferences.addons[__package__].preferences.bevel_numeric_units)
    tool.region.tag_redraw()


def validate(tool, entry, value):
    field = tool.properties.bl_rna.properties[entry['prop']]
    if field.type == 'INT':
        rounded = round(value)
        if not math.isclose(value, rounded, abs_tol=1e-8, rel_tol=0):
            raise ValueError('Segments need a whole number')
        value = rounded
    # All Stages numbers are deltas, which can be negative.
    if (not entry['chain'] or entry.get('absolute') or entry['text'].startswith('=')) and not field.hard_min <= value <= field.hard_max:
        raise ValueError(f'Allowed range {field.hard_min:g} to {field.hard_max:g}')
    return value


def revise(tool):
    entry = tool.numeric_entry
    expression = entry['text'].removeprefix('=')
    if not expression:
        tool.numeric_restore(entry)
        entry['error'] = 'Type a number'
        entry['explicit'] = None
        return
    try:
        value, explicit = calculate(expression, entry['unit'], entry['scale'], entry['mode'])
        value = validate(tool, entry, value)
    except ValueError as exc:
        entry['error'] = str(exc)
        return
    entry['error'], entry['explicit'] = '', explicit
    tool.numeric_apply(entry, value)


def close(tool, accept):
    global _distance_unit
    entry = tool.numeric_entry
    if accept:
        if entry['explicit']:
            _distance_unit = entry['explicit']
    else:
        tool.numeric_restore(entry)
    tool.numeric_entry = None
    tool.numeric_end(entry, accept)
    tool.region.tag_redraw()


def input_character(event):
    char = NUMPAD.get(event.type, getattr(event, 'ascii', ''))
    return '.' if char == ',' else char


def handle(tool, context, event):
    if tool.popup_open:
        return None
    key, press = event.type, event.value == 'PRESS'
    if key in tool.numeric_ignored_releases:
        if event.value == 'RELEASE':
            tool.numeric_ignored_releases.discard(key)
        return {'RUNNING_MODAL'}
    entry = tool.numeric_entry
    if entry is None:
        if not press or event.ctrl or event.alt or event.oskey:
            return None
        char = input_character(event)
        if key not in NUMPAD and (not char or char not in '0123456789.-+='):
            return None
        activity = tool.adjustment_activity()
        if activity and activity.latched and activity.prop:
            target = tool.numeric_target_for(activity.prop)
        elif key in NUMPAD or char == '=':
            observe(tool)
            target = tool.numeric_target
        else:
            return None
        if target is None or not target.valid_for(tool):
            from .bevel_gestures import bound_command
            if bound_command(context, event, '3D View', {'view3d.view_selected', 'view3d.view_all'}):
                return None  # Let the tool frame its source selection.
            if hasattr(tool, 'action_hint'):
                tool.action_hint = 'Adjust a bevel control before typing'
                tool.header()
            else:
                tool.report({'INFO'}, 'Drag a bevel control before typing')
            return {'RUNNING_MODAL'}
        # Space may have widened the scope since the last adjustment ended.
        if not target.chain:
            target = tool.numeric_target_for(target.prop)
        if not tool.numeric_allowed(context, target.prop, target.chain):
            tool.report({'INFO'}, 'Enable this feature in Modest Bevel preferences to edit it')
            return {'RUNNING_MODAL'}
        begin(tool, context, target.prop, target.chain)
        entry = tool.numeric_entry
    if key == 'WINDOW_DEACTIVATE':
        close(tool, False)
        return {'RUNNING_MODAL'}
    if press and key in {'RET', 'NUMPAD_ENTER'}:
        if not entry['error'] and entry['text']:
            close(tool, True)
        tool.numeric_ignored_releases.add(key)
        return {'RUNNING_MODAL'}
    if press and key == 'ESC':
        close(tool, False)
        tool.numeric_ignored_releases.add(key)
        return {'RUNNING_MODAL'}
    if press and key == 'BACK_SPACE':
        entry['text'] = entry['text'][:-1]
        revise(tool)
    elif press and not (event.ctrl or event.alt or event.oskey):
        char = input_character(event)
        if char == '=' and not entry['text']:
            entry['text'] = '='
        elif char and all(c in """0123456789.+-*/() abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"'""" for c in char):
            if len(entry['text']) < 128:
                entry['text'] += char
                revise(tool)
    tool.region.tag_redraw()
    return {'RUNNING_MODAL'}


def label(tool):
    entry = tool.numeric_entry
    field = tool.properties.bl_rna.properties[entry['prop']]
    scope_name = 'Selected stages' if entry.get('absolute') else 'All Stages'
    absolute = entry.get('absolute') or entry['text'].startswith('=')
    name = field.name + ((' · ' if absolute else ' change · ') + scope_name if entry['chain'] else '')
    unit = entry['explicit'] or entry['unit']
    text = f'{name}  {entry["text"]}▏'
    if unit:
        text += f'  [{unit}]'
    if entry['error']:
        text += '  ·  ' + entry['error']
    return text

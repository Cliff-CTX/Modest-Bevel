# SPDX-License-Identifier: GPL-3.0-or-later
"""Session-only polygon recipes and non-destructive browsing of the working stack.

No meshes, Blender IDs or preferences live in the recipe shelf. The operator owns
preview rebuilding and supplies its existing stage resolver/checkpoint type.
"""
from dataclasses import dataclass


LIMIT = 6
SHAPE_FIELDS = {'profile', 'twist', 'profile_bias', 'segment_bias', 'mirrored_bias',
                'bend_angle', 'bend_direction'}
RECIPE_FIELDS = SHAPE_FIELDS | {'use_even_offset', 'use_relative_offset', 'use_boundary',
                               'use_edge_rail', 'use_interpolate', 'wall_material'}


def canonical(stages, names, defaults):
    """Store effective geometry once, excluding selected-span bookkeeping."""
    result = []
    for inset, shift, count, individual, options, active in stages:
        if not active:
            continue
        options = tuple(value if name in RECIPE_FIELDS else default
                        for name, value, default in zip(names, options, defaults))
        result.append((inset, shift, count, individual, options, True))
    return tuple(result)


@dataclass(frozen=True)
class Recipe:
    stages: tuple
    materials: tuple

    @classmethod
    def capture(cls, stages, names, material_names, scale):
        """Distances use scene-scaled units; wall slots travel as material names."""
        result, materials = [], []
        for inset, shift, count, individual, options, active in stages:
            options = list(options)
            slot = names.index('wall_material')
            index = options[slot]
            materials.append(material_names[index] if 0 <= index < len(material_names) else
                             '' if index >= 0 else None)
            options[slot] = -1
            options[names.index('profile')] *= scale
            result.append((inset*scale, shift*scale, count, individual, tuple(options), active))
        return cls(tuple(result), tuple(materials))

    def decode(self, names, material_names, scale):
        result, missing = [], False
        for state, material in zip(self.stages, self.materials):
            inset, shift, count, individual, options, active = state
            options = list(options)
            options[names.index('profile')] /= scale
            slot = material_names.index(material) if material and material in material_names else -1
            options[names.index('wall_material')] = slot
            missing |= material is not None and slot < 0
            result.append((inset/scale, shift/scale, count, individual, tuple(options), active))
        return tuple(result), missing

    @property
    def key(self):
        # RNA stores floats at native precision. Avoid duplicate recipes caused
        # solely by unit-conversion round trips at that precision.
        def stable(value):
            if isinstance(value, float):
                return float(f'{value:.7g}')
            if isinstance(value, tuple):
                return tuple(stable(item) for item in value)
            return value
        return stable((self.stages, self.materials))


class RecipeShelf:
    def __init__(self):
        self.entries = []  # Newest first; independent of mesh Undo and file loads.

    def remember(self, recipe):
        if not recipe.stages:
            return
        self.entries[:] = [recipe, *(item for item in self.entries if item.key != recipe.key)][:LIMIT]


shelf = RecipeShelf()


@dataclass
class WorkingStack:
    state: tuple
    history: list
    position: int
    previous: tuple
    next: tuple
    selection: tuple
    strokes: list
    mouse_axis: object
    numeric_target: object
    hint: str

    @classmethod
    def capture(cls, tool):
        return cls(tool.settings(), list(tool.history), tool.history_pos,
                   tuple(tool.previous_stages), tuple(tool.next_stages),
                   (tool.stage_selection.cursor, tool.stage_selection.anchor),
                   list(getattr(tool, 'mouse_strokes', [])), tool.last_mouse_axis,
                   tool.numeric_target, tool.action_hint)


class PolygonStackHistory:
    """Integrate recipe browsing without replacing ordinary adjustment history."""
    def initialize_stack_history(self):
        self.stack_current = self.stack_preview = None
        self.stack_entries = ()
        self.stack_position = 0
        self.stack_loading = False
        self.stack_readout = ''

    def stack_states(self):
        stages = self.stack_resolve([h[-1] for h in self.previous_stages] + [self.settings()])
        return canonical(stages, self.stack_option_names, self.stack_defaults())

    def stack_defaults(self):
        return tuple(self.properties.bl_rna.properties[name].default for name in self.stack_option_names)

    def stack_recipe(self, context, snapshot=None):
        states = (self.stack_resolve([h[-1] for h in snapshot.previous] + [snapshot.state])
                  if snapshot else self.stack_states())
        states = canonical(states, self.stack_option_names, self.stack_defaults())
        materials = [slot.material.name if slot.material else '' for slot in self.obj.material_slots]
        return Recipe.capture(states, self.stack_option_names, materials, context.scene.unit_settings.scale_length)

    def stack_stop_controls(self):
        self.clear_apply_timer()
        self.adjustment.cancel()
        self.chain_adjustment.cancel()
        self.drag = self.segment_drag = self.handle_drag = self.held_adjustment = None
        self.chain_started = self.chain_gesture = self.chain_tap = None
        self.chain_initial_prefix = ()
        self.last_click = self.click_origin = None
        self.await_axis_press = True

    def restore_working_stack(self, snapshot):
        self.stack_loading = True
        try:
            self.stack_stop_controls()
            self.history = list(snapshot.history)
            self.history_pos = snapshot.position
            self.previous_stages = list(snapshot.previous)
            self.next_stages = list(snapshot.next)
            self.restore_settings(snapshot.state)
            self.stage_selection.cursor, self.stage_selection.anchor = snapshot.selection
            self.mouse_strokes = list(snapshot.strokes)
            self.last_mouse_axis = snapshot.mouse_axis
            self.numeric_target = snapshot.numeric_target
            self.action_hint = snapshot.hint
            self.replay_prefix.clear()
            self.rebuild_chain_base()
            self.refresh_shape()
        finally:
            self.stack_loading = False

    def load_stack_recipe(self, context, recipe):
        materials = [slot.material.name if slot.material else '' for slot in self.obj.material_slots]
        states, missing = recipe.decode(self.stack_option_names, materials, context.scene.unit_settings.scale_length)
        defaults = self.stack_defaults()
        previous = []
        for state in states:
            neutral = (0., 0., 1, state[3], defaults, False)
            history = [neutral, self.stack_checkpoint(state, tuple(previous))]
            previous.append(history)
        snapshot = WorkingStack(states[-1], previous[-1], 1, tuple(previous[:-1]), (),
                                (0, 0), [], None, None,
                                'Wall material unavailable; inheriting source materials' if missing else '')
        self.restore_working_stack(snapshot)
        self.stack_preview = WorkingStack.capture(self)

    def leave_stack_history(self):
        current = self.stack_current
        self.stack_current = self.stack_preview = None
        self.stack_entries = ()
        self.stack_position = 0
        if current is not None:
            self.restore_working_stack(current)
        self.stack_readout = 'Current Stack'
        self.header()

    def adopt_stack_history(self, context, *, force=False):
        if self.stack_loading or self.stack_current is None:
            return
        preview = self.stack_preview
        baseline = canonical(self.stack_resolve([h[-1] for h in preview.previous] + [preview.state]),
                             self.stack_option_names, self.stack_defaults())
        if not force and self.stack_states() == baseline:
            return
        current = self.stack_current
        shelf.remember(self.stack_recipe(context, current))
        # Keep the original stroke history, then append the recalled baseline.
        # The next normal checkpoint records the edit itself as a separate step.
        history = list(current.history[:current.position+1])
        before = self.stack_checkpoint(current.state, current.previous)
        before.stack_selection = current.selection
        history[-1] = before
        adopted = self.stack_checkpoint(preview.state, preview.previous)
        adopted.stack_selection = preview.selection
        history.append(adopted)
        self.history, self.history_pos = history, len(history)-1
        self.next_stages.clear()
        self.stack_current = self.stack_preview = None
        self.stack_entries = ()
        self.stack_position = 0
        self.stack_readout = ''

    def remove_adopted_stage(self, context):
        """Backspace is a geometry edit, not a jump to the pre-adoption root."""
        if self.stack_current is not None:
            self.adopt_stack_history(context, force=True)
        if not any(hasattr(state, 'stack_selection') for state in self.history):
            return False
        if not self.has_value and not self.previous_stages:
            self.action_hint = 'No bevel stage to remove'
            self.header()
            return True
        self.checkpoint()
        previous = list(self.previous_stages)
        if not self.has_value and previous:
            previous.pop()  # Ignore an empty trailing stage, then remove a real one.
        if previous:
            state = previous.pop()[-1]
        else:
            state = (0., 0., 1, self.individual, self.stack_defaults(), False)
        self.previous_stages = previous
        self.restore_settings(state)
        self.stage_selection.clear()
        self.next_stages.clear()
        self.rebuild_chain_base()
        self.checkpoint()
        self.refresh_shape()
        return True

    def stack_history_input(self, context, event):
        if self.numeric_entry or self.popup_open:
            return
        if self.stack_current is not None and event.value == 'PRESS':
            if event.type == 'ESC':
                self.leave_stack_history()
                return {'RUNNING_MODAL'}
            if event.type == 'Z' and event.ctrl and not event.alt:
                self.leave_stack_history()  # Ordinary Undo/Redo handles this same event.
        if not self.enabled_features['stack_history'] or event.type not in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE'}:
            return
        modifier = self.history_modifier.lower()
        if not getattr(event, modifier) or any(getattr(event, name) for name in ('shift','ctrl','alt','oskey') if name != modifier):
            return
        if event.value != 'PRESS':
            return {'RUNNING_MODAL'}
        if (self.drag or self.segment_drag or self.held_adjustment or self.chain_started is not None
                or self.chain_gesture or self.adjustment.latched or self.chain_adjustment.latched):
            return
        entries = self.stack_entries if self.stack_current is not None else tuple(shelf.entries)
        if not entries:
            self.action_hint = 'No saved stacks yet; apply a Polygon Bevel first'
            self.header()
            return {'RUNNING_MODAL'}
        position = max(0, min(len(entries), self.stack_position + (1 if event.type == 'WHEELDOWNMOUSE' else -1)))
        if position == self.stack_position:
            self.stack_readout = 'Current Stack' if not position else f'Stack History · {position}/{len(entries)} · Oldest'
            self.header()
            return {'RUNNING_MODAL'}
        if self.stack_current is None:
            self.checkpoint()
            self.stack_current = WorkingStack.capture(self)
            self.stack_entries = entries
        if not position:
            self.leave_stack_history()
        else:
            self.stack_position = position
            try:
                self.load_stack_recipe(context, entries[position-1])
            except Exception:
                self.leave_stack_history()
                self.action_hint = 'Stack preview unavailable on this selection; Current restored'
                self.header()
                return {'RUNNING_MODAL'}
            self.stack_readout = f'Stack History · {position}/{len(entries)}'
            self.header()
        return {'RUNNING_MODAL'}

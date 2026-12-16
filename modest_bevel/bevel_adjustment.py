# SPDX-License-Identifier: GPL-3.0-or-later
"""Tap, hold, reset and confirmation decisions for shaping-key adjustments.

Tool adapters retain their values, reset defaults, selection scope and Undo.
Times and input events are supplied by the caller so the same event sequences
can be tested without a viewport or a Blender timer.
"""


class AdjustmentGesture:
    def __init__(self):
        self.cancel()

    def cancel(self):
        self.key = None
        self.tap = None
        self.latched = False
        self.moved = False

    def forget_tap(self):
        self.tap = None

    def rebase(self, event):
        """Move the mouse anchor without restarting a moved/latched gesture."""
        self.x, self.y = event.mouse_x, event.mouse_y

    def begin(self, event, now, interval):
        reset = bool(self.tap and self.tap[0] == event.type and now-self.tap[1] <= interval)
        self.tap = None
        self.key = event.type
        self.started = now
        self.x, self.y = event.mouse_x, event.mouse_y
        self.latched = self.moved = False
        self.can_latch = not reset
        return reset

    def handle(self, event, now, interval, threshold, *, snap_event=False,
               adjustment_keys=(), horizontal=True):
        if self.key is None:
            return None
        key, press = event.type, event.value == 'PRESS'
        if self.latched and press:
            if key == 'LEFTMOUSE' or (key == self.key and not event.is_repeat and
                                     (self.moved or now-self.started > interval)):
                self.cancel()
                return 'CONFIRM'
            if not event.is_repeat and key in adjustment_keys:
                self.key = None
                return 'SWITCH'
        if key == self.key and event.value == 'RELEASE':
            if self.can_latch and not self.moved and now-self.started <= interval:
                self.tap = self.key, self.started
                self.latched = True
                self.x, self.y = event.mouse_x, event.mouse_y
                return 'LATCH'
            self.key = None
            return 'RELEASE'
        if key == 'MOUSEMOVE' or snap_event:
            dx, dy = event.mouse_x-self.x, event.mouse_y-self.y
            distance = abs(dx) if horizontal else max(abs(dx), abs(dy))
            self.moved |= distance >= threshold
            return 'MOVE' if self.moved else 'WAIT'
        return None if key == 'ESC' else 'WAIT'

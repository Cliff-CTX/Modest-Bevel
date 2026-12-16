# SPDX-License-Identifier: GPL-3.0-or-later
"""Contiguous stage selection with a fixed anchor and a movable active stage."""


class StageSelection:
    def __init__(self):
        self.clear()

    def clear(self):
        self.cursor = self.anchor = 0  # Depth from the newest stage.

    @property
    def active(self):
        return bool(self.cursor or self.anchor)

    def bounds(self, count):
        return count-1-max(self.cursor, self.anchor), count-1-min(self.cursor, self.anchor)

    def step(self, direction, extend, count):
        cursor = max(0, min(count-1, self.cursor + direction))
        changed = cursor != self.cursor or (not extend and self.anchor != cursor)
        self.cursor = cursor
        if not extend:
            self.anchor = cursor
        return changed

    def clamp(self, count):
        self.cursor = min(self.cursor, max(0, count-1))
        self.anchor = min(self.anchor, max(0, count-1))

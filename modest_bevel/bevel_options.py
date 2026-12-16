# SPDX-License-Identifier: GPL-3.0-or-later
"""Named stage options with the existing ordered tuple as the storage boundary."""
from enum import IntEnum
from typing import NamedTuple


class StageOptions(NamedTuple):
    use_even_offset: bool = True
    use_relative_offset: bool = False
    use_boundary: bool = True
    use_edge_rail: bool = False
    use_interpolate: bool = True
    wall_material: int = -1
    profile: float = 0.
    twist: float = 0.
    profile_bias: float = 0.
    segment_bias: float = 0.
    join_bands: str = ''
    span_bias: float = 0.
    span_profile: float = 0.
    span_profile_bias: float = 0.
    span_twist: float = 0.
    stage_resets: str = ''
    slice_counts: str = ''
    mirrored_bias: float = 0.
    span_segment_bias: float = 0.
    profile_mode: str = 'STAGE'
    cage_smooth: float = 1.
    cage_spacing: float = 0.
    cage_center: float = 0.
    cage_bias: float = 0.
    cage_segments: int = 1
    cage_twist: float = 0.
    bend_angle: float = 0.
    bend_direction: float = 0.

    @classmethod
    def read(cls, values):
        """Pad older histories at their original boundary, including frozen cage fields."""
        if isinstance(values, cls):
            return values
        values = tuple(values)
        return cls(*values, *cls()[len(values):])


# Mutable replay lists use names too; the layout is defined only by StageOptions.
Option = IntEnum('Option', {name.upper(): index for index, name in enumerate(StageOptions._fields)})

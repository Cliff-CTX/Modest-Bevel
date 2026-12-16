# Span Cage — frozen

Frozen on 2026-12-09 at Morris's request while developing Bend.
These files are reference material, excluded from the runtime extension.

- `span_cage.py`: the original continuous smoothing and rail deformation.
- `polygon_bevel_before_bend.py`: its former integration and controls.
- The two archived tests preserve the former cage interaction scenarios.

Stage selection remains active. V now adjusts Bend Angle; Z adjusts Bend
Direction. Shared bend shapes the selected run as one circular arc. It does
not re-enable the old cage smoothing mode.

Old indexed cage property slots remain hidden and inert for history/redo
compatibility. Any future cage redesign requires a new workshop.

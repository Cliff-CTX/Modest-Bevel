# Modest bevel feature reference

Prepared 15 November 2026 for the developer of an enhanced Modo bevel tool.
Modest is a modular Blender addon inspired by Modo. This describes its current
beta behavior and the ideas being discussed for future work. Physical keys below
are defaults. Several modal keys and the snapping modifier are configurable.

## Terms

A stroke is one press-drag-release adjustment.
A stage is one inset/extrusion operation, potentially containing many slices.
A chain is the sequence of stages built during one Polygon Bevel session.
A selected span is a contiguous range between a fixed selection anchor and the active stage.
Segments or slices subdivide the walls inside a stage.

## Polygon Bevel

### Persistent, direction-locked interaction

Press B in face selection mode. The default interaction begins idle with a gizmo.
LMB drag horizontally for signed inset/outset, or vertically for extrusion.
The initial drag direction locks the axis for that stroke. Release stops adjusting
and leaves the tool active. Start another drag to work on either parameter again.

The gizmo has a red stem ending in a small cube for inset/outset, and a blue stem
ending in a half-arrow for extrusion. Dragging a handle explicitly chooses its axis.
An optional older interaction starts axis adjustment immediately and uses clicks
to switch axes.

Connected regions and individual faces are supported. I toggles individual mode.
Inset sensitivity is adjustable separately from extrusion sensitivity.

### Repeated stages and history

R repeats the current stage, copying its settings.
Shift-LMB begins a fresh stage. Its inset, extrusion, profile, twist and biases
start at zero, with one segment.

Ctrl-Z and Ctrl-Shift-Z traverse adjustment history while the tool stays active,
including moving back into earlier stages.
Backspace removes the latest whole stage, including all its slices. Repeated
Backspace reaches the original face selection with the tool still active.
During typed numeric entry, Backspace erases a digit.

B, Enter or a plain RMB click applies. Esc cancels the current provisional stage
and materializes the earlier stages. Selection-mode switches apply the tool.
Accepted stages are materialized with Blender Undo boundaries.

Double-LMB rolls back the latest inset or extrusion stroke. This restores the
value before that stroke, allowing a small correction to be removed while
retaining earlier shaping.

### Slices and shape controls

RMB drag horizontally adds or removes wall slices, from 1 to 64.
Intermediate rings remain procedural during the session.

Hold a shape key and move the mouse horizontally to adjust. Release stops
adjusting. Double-tap the same key to reset its property.

| Default key | Control | Behavior |
|---|---|---|
| D | Profile Amount | Signed bow of the wall, anchored at the base and cap. Curvature needs intermediate rings. |
| T | Twist | Rotate the cap, distributing the rotation through the wall rings. |
| F | Profile Bias | Move the profile peak toward the base or cap. Range -1 to +1. |
| S | Segment Spacing | Gather intermediate rings toward the base or cap. Range -2 to +2. |
| C | Center Bias | Symmetrically gather intermediate rings toward the middle or both ends. Range -2 to +2. |

Segment Spacing and Center Bias can combine. Existing segment rings sample the
shape. Increasing their count refines that sampling.

### Selected spans, Per Stage mode

Up/Down Arrow walks through stages and selects one at a time. Shift-arrows extend or shrink the selection from its fixed anchor. The active stage has yellow outlines and the selected range has cyan rings. Later stages remain in place when earlier stages are edited.
Cyan rings show the start, joins and end of the selected span.
Returning to one stage restores the ordinary appearance.

Profile and bias adjustments affect the included stages. Profile is applied
independently inside each stage, keeping its boundary rings anchored.
Span twist is distributed over the included stages in proportion to their
segment counts.

RMB drag changes each selected stage by the same segment-count increment.
For example, stages with 2, 4 and 6 segments become 3, 5 and 7.

Double-tapping a shape key clears that property throughout the selected span,
including earlier contributions. Double-RMB sets each selected stage to one
segment. These resets also make span selection useful for clearing a run of
previous shaping. Undo restores a reset as one edit.

### Selected spans, Span Cage mode

With multiple stages selected, V switches between Per Stage and Span Cage.
The stage joins become a control cage for a continuous flowing shape across
the selected span. This supports shaping a multi-stage extrusion as a whole.

D controls cage smoothing. F biases smoothing toward an end. S redistributes
samples along the span. C gathers samples toward the middle or both ends.
T twists across the cage. RMB changes resolution per stage, initially one.
Switching back recovers the Per Stage settings and segment counts.
Explicit span-wide resets clear the targeted property across both modes.

Cage shaping expects continuous quad walls. Unsupported wall arrangements
produce a notification.

### Temporary All Stages adjustment

In ordinary mode, hold Space and use a bevel gesture to edit the whole chain.
Release Space to return to adjusting the latest stage. Cyan rings and an
All Stages header identify the temporary scope.

Inset, extrusion, slices, profile, twist and both biases support this interaction.
Each stage receives the same delta from its own initial value, within its limits.
Earlier geometry changes carry later stages along through replay.
A gesture is one internal Undo step.

Space plus a double-tapped shape key clears that property across the chain.
Space plus double-RMB sets all stages to one segment.
Space plus double-LMB zeros the most recently dragged inset or extrusion axis
throughout the chain. Other properties retain their values.

A quick tap of Space applies and invokes the user's existing Space command.
Morris binds that command to Cycle Selection Mode.
The All Stages hold key can be reassigned in preferences.

### Native geometry options

The settings popup exposes Offset Even, Offset Relative, Inset Open Edges,
Edge Rail, Interpolate Face Data and a wall material slot.
Native inset interpolation supplies face-corner data. A pure extrusion can
produce zero-area wall UVs, so automatic strip UVs remain a future investigation.

X/Y enable typed inset/extrusion values. The user's Adjust Last Operation
shortcut opens a live settings popup with numeric fields. Morris uses §.
Dismissing that popup retains its changes.

## Edge Bevel

B in edge selection mode opens Modo Edge Bevel.
Geometry updates directly on the mesh throughout the operation.

LMB horizontal drag changes bevel amount.
RMB horizontal drag changes segments. RMB vertical drag changes Support Edge.
Initial direction locks each RMB stroke. Hold D for native profile shape,
with double-D restoring the configured default.

Support Edge adds an offset support boundary beside the finished bevel.
It is a separate control from Blender's corner miter options.
Supported connected runs and pointed endpoints are handled with custom logic.
Unsupported cases are skipped with feedback.

Endpoint topology has three choices.

- Native retains Blender's endpoint topology, including triangle fans.
- Single Face dissolves suitable endpoint spokes into one polygon.
- Prefer Quads pairs adjacent endpoint triangles where possible. An odd triangle
  can remain.

Native options include Offset, Width, Depth, Percent and Absolute amount modes,
segments, superellipse profile, Clamp Overlap, Loop Slide, outer and inner
corner miters, inner arc spread, intersection method, Harden Normals, seams,
sharp edges and wall material.
Defaults are configurable in preferences.

## Vertex Bevel

B in vertex selection mode opens a basic vertex-only bevel.
LMB adjusts inset amount, RMB horizontal drag changes segments, and hold D
adjusts profile. Geometry updates directly on the mesh.
The popup includes Clamp Overlap and a material slot.
It shares Edge Bevel's interaction and internal Undo machinery.

## Shared presentation and configuration

The selection-aware B entry point is a native addon keymap binding and can be
remapped through Blender. Polygon, Edge and Vertex features have separate toggles.
Settings live under a collapsible Modo Bevel section with shared controls.

Modal shape bindings are shared by action. Reassigning Profile changes its key
wherever Profile is supported. Its hold behavior and double-tap reset move
together. Occupied action bindings swap.
Ctrl snaps applicable adjustments. The snap modifier can be changed.

A small value label follows the cursor during adjustment and stays inside the
viewport boundaries. One preference controls it for all three tools, and the
same toggle is exposed in their settings popups.

Polygon Bevel draws a shaded ghost result so earlier stages remain revisitable.
Hidden cap outlines stay orange. Other occluded bevel lines have configurable
opacity, default 40%, and configurable line thickness or Blender's line width.
These preview effects operate while the tool is active.

Frame All and Frame Selected follow the user's Blender keymap and keep the tool
active. Polygon framing uses the source mesh for its bounds.
Orbit/navigation remains available.
Arbitrary external pies and commands during bevel are still under discussion.

Short header notifications explain ineffective adjustments, such as requesting
profile shaping with too few rings or reaching segment-count limits.

## Implementation approach

Native BMesh inset and subdivision provide Polygon Bevel topology. Python handles
interaction, replay, ring shaping, span controls and preview drawing.
Edge and Vertex Bevel wrap Blender's native bevel operation. Support boundaries
and optional endpoint cleanup add custom geometry processing.
The design prefers native host behavior where it serves the interaction.

## Future workshop ideas

These items are proposals.

- Bend with separate angle and direction, inspired by the supplied Twist Bevel
  Polygon Tool demonstration. Explore combinations with profile and twist.
- Free translation, rotation and scale during bevel, provisionally on W/E/R.
  Determine how rings and subsequent stages follow the transformed cap.
- Profile easing for distributing bend and transforms along the stage.
  Linear, ease-in, ease-out and ease-in/out are initial workshop examples.
- Preference disclosure levels, provisionally Basic, Extended and Pro.
- Revisit and edit an individual earlier stage while later stages follow.
- Additional wall UV-generation options.
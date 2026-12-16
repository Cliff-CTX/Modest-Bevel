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

### Bend across a selected run

V adjusts Bend Angle; Z adjusts Bend Direction. The total turn is distributed
by extrusion length to make one continuous arc. Later stages follow the turned
cap. Both controls support tap/hold, numbers, snapping and double-tap reset.
First bend raises one-segment stages to 8; double-V resets angle and segments
to 1 in the affected scope. Space extends bending to the whole chain.

Span Cage was frozen on 2026-12-09. Its source and former integration are
archived under `freezer/span-cage/`, outside the installable extension.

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
Releasing it retains the snapped result and re-anchors continued mouse movement
there. The adjustment key/button and snap modifier can be released in either
order. This also applies to selected stages and All Stages, without introducing
another Undo step or shortening the original mouse-stroke reset baseline.

A small value label follows the cursor during adjustment and stays inside the
viewport boundaries. One preference controls it for all three tools, and the
same toggle is exposed in their settings popups.

Polygon Bevel draws a shaded ghost result so earlier stages remain revisitable.
Hidden cap outlines stay orange. Other occluded bevel lines have configurable
opacity, default 40%, and configurable line thickness or Blender's line width.
These preview effects operate while the tool is active.

Preview lines use Blender's built-in polyline shader, explicitly following the
Edit Mode Smooth Wires preference. Native-style projection depth separation
improves readability against their own faces while retaining visible/hidden
colors, opacity, thickness and stage highlights. Line drawing does not write
depth and restores the viewport projection after each pass.

Surface shading follows the viewport MatCap (including perspective sampling and
the specular toggle), or its Studio light preset and world rotation. Flat shading
and material, object and single display colors are also supported. Surface Tint
and Brightness remain independent artistic controls. Preview shading stays linear
and lets Blender perform display conversion. Native screen-space cavity, shadows,
random/attribute/texture colors are not reproduced. The raw control-mesh preview
does not reproduce custom split normals.
Clean Overlap Preview uses a model-relative separation projected through the
current camera, rather than a fixed depth-buffer offset. This prevents the
cleanup pass exposing separate rear faces as dark fringes when zoomed out.

Modifier Preview (beta), under Appearance → Polygon Surface, evaluates the
whole temporary mesh with supported native modifiers, retaining the
editable cage and generated stage lines. Solid reference views also show this
result. Native corner normals, creases, modifier settings and Simplify are used;
the actual source mesh and modifier remain untouched. Existing smooth/flat face
shading is respected.

Preview Level Limit defaults to 3; it only limits the temporary preview. The
applied result uses the original modifier's levels. On Morris's captured 240-face
mesh, a roughly 15,600-face level-3 preview took about 43–45 ms per update;
matching its level-5 modifier produced roughly 250,000 faces and took about
0.5 seconds before readback optimization. These are fixture measurements, not
general performance guarantees.

The beta supports visible Edit Mode stacks of Subdivision, Mirror, Solidify,
Array, Weighted Normal, Normal Edit, Simple Deform, Lattice, Armature, Shrinkwrap
and verified shading-only Geometry Nodes on an unshared mesh. Supported modifiers
run in their original order. Unsupported stacks or dependencies use a consistent
base-mesh preview with a status-bar notification. Controls remain on the source
cage. See the bundled Manual for per-modifier options and fallback conditions.
Excessively dense previews also fall back rather than allocating unbounded
geometry. Temporary evaluation IDs are removed before save, native Undo
boundaries, external UI handoff and cleanup; file-save and Preview/Apply
equivalence are covered by the focused `tests/check_*preview.py` checks.
Parented source/reference transforms preserve affine shear. Saving while the tool
is paused over another editor keeps the cached display without reevaluating
modifiers or recreating temporary data; return to the viewport to resume.

Frame All and Frame Selected follow the user's Blender keymap and keep the tool
active. Polygon framing uses the source mesh for its bounds.
Orbit/navigation remains available.
Held mouse or shaping-key adjustments continue across neighboring editors until
the initiating button/key is released. That release ends the adjustment and keeps
the bevel live. Subsequent idle input belongs to the editor under the pointer;
tap-latched shaping controls do not retain outside input. Window deactivation
still pauses safely. The pointer is not warped or grabbed for the whole session.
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
- Persistent stack favourites and optional selection-relative recipe scaling. Source-selection replacement is also an experiment to workshop.
- Revisit and edit an individual earlier stage while later stages follow.
- Additional wall UV-generation options.

## Global feature sections (2026-12-09)

Basic / Standard / Pro were replaced by independent feature switches. Each
feature has a checkbox in its closed preference header and contains its own
shortcuts. Profile & Spacing, Twist, Bend, Support Edge, Stage Selection and All
Stages were initially enabled during development; the 0.3.0 handoff beta
defaults all optional features, including Stack History, off for fresh installs. Disabling a feature preserves its stored
geometry/settings, removes its bindings on the next bevel and hides its live
operation controls. Unused keys follow the existing apply-and-pass-through
policy so outside modeling commands cannot corrupt provisional geometry.

Core Bevel remains available and contains per-tool enable/default settings,
launch and lifecycle bindings, global continuous-drag sensitivity, inset's
additional sensitivity, and increment snapping. Segment counts remain discrete.
Distance/angle snap increments of zero use the native grid/rotation increments;
bias and native bevel profile use the shared factor increment. Native vertex and
edge profile defaults live in Profile & Spacing. Appearance has its own Gizmo
checkbox; selection highlight colors live with Stage Selection. Appearance
changes redraw live; feature switches and bindings are read on next invocation.
Stack History now contains its enable checkbox and configurable browse modifier.


## Session stack recipes (2026-12-09)

Implemented the workshop's six-recipe shelf for Polygon Bevel only. Completed
stacks save effective stage settings with selected-span bookkeeping resolved
once. No BMesh, source selection or Blender datablock is retained by the shelf.
Distances are scene-scaled and converted on recall. Explicit wall materials
travel by name; only existing destination slots are used, with inheritance and
an unobtrusive notification when no match exists.

Shift-wheel down goes into newest-to-oldest history; up returns toward Current.
Current is separate from the six saved entries and there is no wrap. Browsing
snapshots the full working adjustment history, stage cursor/anchor, redo stages,
stroke reset data and numeric target. Returning or Esc restores these. A recall
starts at its latest stage. All preview/apply geometry uses existing native
bevel and shaping replay, including subdivision preview.

An actual edit adopts the recipe, saves displaced nonempty Current, and grafts
an adoption checkpoint after Current's existing adjustment history. Normal edit
checkpoints then follow it. Prefix length as well as identity is compared when
restoring stages: adoption may switch between different stage counts. Backspace
remains a stage deletion, with a reversible checkpoint across adoption. Applying
a historical preview without editing performs the same adoption before applying.
Ctrl-Z/Redo during browsing first restores Current and acts on it in one press.
Shelf entries are independent of geometry Undo; repeats deduplicate and move to
newest; entry seven drops the oldest. Cancelled operations do not save recipes,
although a displaced Current already saved through adoption remains available.

Only idle, exact-modifier wheel events in the owning viewport browse. Gestures,
latched shaping, typing, popup UI, All Stages holds, other editors and unmodified
wheel keep their existing routing. Edge/Vertex wheel behavior is unchanged.
The header always identifies history position; the existing value bubble also
shows it when enabled. Global preferences/feature switches are never recalled.

Validation: recipe capacity/deduplication, units and material names; GUI replay
with 1–3 stages, full Current restoration, adoption Undo/Redo, Backspace,
modifier remapping, busy-state exclusion, disabled shape controls, missing
materials, Preview/Apply geometry equivalence and native mesh Undo. Existing
stage Undo, preferences, UI handoff and subdivision save/cleanup checks passed.
On the copied 240-face fixture, 18 wheel steps measured median 10.43 ms for cage
preview and 60.35 ms with subdivision capped at 3 (max 12.27 / 100.71 ms).
These CPU timings include preview rebuild, not an interactive frame-rate claim.


## Review fixes (2026-12-09)

Global drag sensitivity is applied once to distance-based Profile adjustments,
matching selected-stage and All Stages scaling. GUI regressions cover 50%, 100%
and 200% in Polygon, selected spans, All Stages, Edge and Vertex.

Feature switches, the Stack History toggle and browse modifier are captured
with shared bindings at invocation. Active handlers, headers, live settings and
numeric eligibility all use that snapshot. Appearance continues to redraw live.
Preferences changes affect the next bevel and preserve the current operation.

On UI re-entry, a changed object matrix rebuilds Polygon's world-space prefix
and current-stage batches without touching geometry settings or adjustment Undo.
An unchanged raw preview keeps its cache. Native live Edge/Vertex geometry
continues to follow the object transform normally.

StageOptions defines named fields in the existing 28-slot tuple layout. The
RNA field order is asserted against it, old histories receive missing defaults,
and mutable replay lists use named Option indices. Bend activation uses one
policy for normal adjustments, selected/all-stage runs and numeric popups:
first nonzero bend supplies eight segments when starting at one; later manual
segment reductions remain possible; angle reset restores one segment.


## Grouped gizmos (2026-12-09)

Implemented the workshop grouping: Profile amount+bias, Spacing+Center Bias+
Segments, Bend Angle+Direction, Twist, and the existing Bevel pair. Related
keys reveal the same screen-space group and highlight the active action.
Native Edge/Vertex show only their supported Profile/Segments controls; Edge
support rejoins the amount/support pair on vertical RMB drag.

A click on a sibling routes through the existing canonical action and gesture
adapter. The mouse release maps to that action's release; the old held key's
release is ignored once so it cannot interrupt the replacement adjustment.
Count controls never interpret a plain click as RMB Apply. Selected-stage and
All Stages scope are retained and checkpoints use the existing adjustment Undo.
Rings remain horizontal-drag controls. A group anchor stays fixed in local
space through adjustments and same-group switches, while camera projection
and object transforms still update it. Controls use the same paths/markers for
drawing and picking, with native polyline AA and shared gizmo appearance.

Drawing never copies/evaluates the mesh. Stage/history indicators stay in their
existing roles. Numeric input, popups and the master gizmo checkbox control
visibility. Cleanup, UI handoff and focus loss release mouse-action bridging.
Disposable GUI checks cover actual draw callbacks, every group, picking,
latched/held lifetime, sibling switches, Undo/Redo, selected/all-stage scope,
count click/drag, remapping, native Edge/Vertex and cross-editor mouse release.

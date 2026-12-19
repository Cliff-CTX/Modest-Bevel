# Bevel user feedback TODO

## XenWildman — 2026-11-16

Reported by XenWildman and discussed with guidance from Morris.

- [x] Remove MMB Repeat from Polygon Bevel. MMB passes through for Blender navigation across all three bevels, interrupting active mouse or held-key adjustments. R remains Repeat.
- [x] Hide the bevel gizmo while engaging modal adjustments. Show it again when the adjustment ends and the bevel tool returns to idle. Value/numeric bubbles stay visible. This also covers segments, held shape keys and numeric entry.
- [x] Add shared gizmo size and appearance preferences. Gizmo Appearance controls size, stem thickness, opacity, inset/amount color and extrusion/support color. Picking scales with the handles.
- [x] Add a permanent Polygon Drag Direction option, Modo Behavior or Follow Gizmo, following workshop with Morris. XenWildman reported different directions between Shift-LMB, handles and empty-space LMB and preferred the gizmo behavior. Modo Behavior remains the default. Shift-LMB follows the chosen interaction and can explicitly pick a handle. Follow Gizmo snapshots directions per stroke and uses displayed left/up fallback handles at ambiguous viewing angles.
  - At the time of the report, freehand used screen-horizontal inset and screen-vertical extrusion. Handle dragging projected motion onto the displayed handle direction, with the inset sign reversed along the red stem.
  - Shift-LMB previously bypassed handle picking. It now starts a fresh stage and can pick a handle, while preserving the distinction from editing the current stage.
  - Follow Gizmo matches direction, sign and sensitivity between handle and freehand drags. It applies to Polygon inset/extrusion, including selected spans and All Stages.
  - Reference supplied by Morris, [BlenderModoBevel_Feedback02.mp4](<D:/downloads 2021/BlenderModoBevel_Feedback02.mp4>).
- [ ] Parked for future workshop, potentially in Pro — follow Blender's snapping UI. XenWildman clarified, “Snapping just needs to be whatever is set in Blender's UI.” He uses the original Blender keymap. His video demonstrates expecting vertex references while extruding, getting increment snapping with Ctrl, and finding that enabling the header Snap toggle has no effect during the bevel modal.
  - Current implementation rounds values to increments while the configured modifier is held. It does not use Blender's enabled snap state or chosen geometry targets.
  - Investigate respecting the header toggle, modifier behavior and selected snap targets together. Define how geometry references determine constrained extrusion, inset and bevel amounts.
  - Morris considers this valid feedback but chose to defer the work. Pro is a possible future placement, pending workshop.
  - Reference video supplied by Morris, [snapping_feedback.mp4](<D:/downloads 2021/snapping_feedback.mp4>).

## Information and native tool identity — 2026-12-09

- [x] Replace the cramped viewport-header information with shorter contextual
  shortcut hints in Blender's bottom status bar. Keep values in cursor bubbles
  and expanded information in the optional Feedback Panel. Use actual bindings;
  yield hints to other editors/popups and clear them when the operation ends.
- [ ] Workshop Modest Bevel as a native workspace tool. Parked while improving
  information display. Define B activation, clicks before/after an operation,
  Apply/Cancel persistence, switching tools, workspace/mode changes and cleanup.
  A toolbar entry is the supported registration route; there is no documented
  hide flag. Investigate a hidden entry only if it can avoid internal APIs.
  Tool identity alone does not grant modal input ownership or improve geometry speed.

## Blender workflow options

- [ ] Explore an optional modifier to start numeric entry so plain numpad keys
  retain Blender view shortcuts. Cover Frame Selected, Local View, zoom, and
  arithmetic after entry starts. Check conflicts with snapping and navigation.
- [ ] Workshop an optional Blender-style confirmation and cancellation scheme
  across Polygon, Edge and Vertex. Decide how to distinguish an RMB cancel
  click from a segment or support drag, how LMB confirms alongside adjustment
  drags, and whether Esc cancels the entire polygon stack or the current stage.

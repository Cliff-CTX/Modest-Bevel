# Review fixes

Status: implemented

Fix all five findings from the whole-tree review against extraction 0c4bd2a.

- Apply global Profile sensitivity once, with linear 50/100/200% behavior across
  Polygon, selected/all stages, Edge and Vertex scopes.
- Rebuild cached world-space Polygon batches after an external object transform,
  retaining local geometry, working stack and Undo; keep unchanged caches.
- Snapshot feature switches and the history modifier alongside shared bindings,
  with handlers, header, popup and numeric checks using that same lifetime.
- Use named stage-option fields/indices without changing existing tuple layout.
- Centralize first-bend/reset segment activation for all entry points.

Validated in disposable Blender GUI sessions: review regressions, bend controls,
stack history, numeric entry, snapping, subdivision lifecycle, editor handoff,
feature preferences and stage Undo. Pure schema compatibility checks also pass.

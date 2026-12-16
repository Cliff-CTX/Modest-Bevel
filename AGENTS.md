# Modest Bevel

Runtime source is in `modest_bevel/`. Build with `python tools/build.py`.
The extension package is independent of the full Modest addon.

Before changing gestures, compare Polygon, All Stages, Edge and Vertex behavior.
Shared bindings live in `bevel_gestures.py`, shaping-key lifetime decisions in
`bevel_adjustment.py`, and drawing/picking geometry in `bevel_viewport.py`.
Native bevel geometry and selection scope remain owned by the tool modules.

`bevel_session.py` owns modal event ordering for Polygon and LiveBevel.
`bevel_activity.py` owns adjustment activity observed by gizmos, capture and
feedback; observers must not decode gesture storage themselves.
Numeric edit targets and scope validity are supplied by each tool. Numeric
entry treats their snapshots as opaque and uses the tool's absolute/delta policy.

Run the focused checks for the behavior being changed. Blender GUI regressions
use disposable factory sessions. Verify the intended visible Blender instance
before live edits, preserving unsaved work.

Cached GPU preview builders own redraw invalidation when replacing or clearing
batches. Do not rely on mouse movement or an unrelated tool action to repaint.
Visual-update regressions must observe actual draw callbacks, not only model state.

Build or publish distribution ZIPs when Morris requests a release. Every
published tag must match the extension manifest version. Release assets use
`modest_bevel-X.Y.Z.zip`, which the updater validates before native installation.
The project is licensed GPL-3.0-or-later. Preserve third-party license notices
and include the full license text in distribution packages.

When controls change, update `Modest-Bevel-Quickstart.txt` and the reference in
`Modest-Bevel-Manual.txt`. Before each release, review both against current
bindings and defaults. The build assembles the bundled Help guide and refreshes
the standalone text files and checksum; do not hand-edit help inside a ZIP.

## Agent skills

### Issue tracker

Track specs and tickets locally. See `docs/agents/issue-tracker.md`.

### Triage labels

Use the default triage roles. See `docs/agents/triage-labels.md`.

### Domain docs

Use one glossary and ADR directory. See `docs/agents/domain.md`.

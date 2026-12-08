# Bevel interaction audit

Current defaults, 2026-11-14. Update the binding columns when controls move. The shared Modo Bevel launch shortcut is remappable. Edit the five held-action keys and Snap Modifier in Modest preferences under Modo Bevel → Bevel Shared Controls → Modal Shortcuts. Each new session reads those preferences. The tables show factory defaults.

Across Modest, the same user-facing action should use the same modal gesture wherever it exists. Define the action once and have participating tools resolve its binding centrally. Reassigning an action applies to every participating tool, including its hints and any associated release or double-tap behavior. Keep the present gestures until a new binding is chosen. Track existing discrepancies for that decision.

The first centralized bindings are held adjustments in `modest/bevel_gestures.py` (`ACTION_KEYS`). Profile bias and segment bias are separate examples. Edge Bevel currently has neither. When moving a binding, check all participating handlers, key collisions, selected-stage behavior, viewport hints and the shortcut manual.

| Action | Polygon Bevel | Edge Bevel |
|---|---|---|
| Launch | B in face mode | B in edge mode |
| Adjust primary geometry | LMB X inset, LMB Y extrusion | LMB X amount |
| Refine segmentation | RMB X segments | RMB X segments, RMB Y Support Edge |
| Adjust profile | Hold D and move horizontally | Same |
| Segment spacing / center bias / profile bias / twist | Hold S / C / F / T and move horizontally | — |
| End a stroke | Release and keep tool active | Release and keep tool active |
| Confirm | Launch shortcut (B), Enter or RMB click | Same |
| Adjust numerically | Active Adjust Last Operation shortcut (§ here) | Same |
| Undo a stroke | Ctrl-Z, Ctrl-Shift-Z for redo | Same |
| Cancel | Esc discards current stage and keeps accepted prefix | Esc restores whole operation |

## First review

Vertex Bevel uses B in vertex mode. Drag LMB horizontally for inset and RMB horizontally for segments. It shares Edge Bevel’s Profile key, snap modifier, popup, stroke Undo and whole-operation cancel. Modo’s Vertex Bevel assigns horizontal LMB to Inset and horizontal RMB to Round Level. A single corner of a cube yielded 7, 9 and 18 total faces at Modo levels 0, 1 and 2. Modest uses Blender’s native vertex bevel and segment counts, starting at one segment for a flat cut.

- **Profile adjustment (resolved).** Both tools share the held Profile key. Double-tap resets Polygon to neutral and Edge to its configured default.

- **MMB (resolved 2026-11-16).** Polygon, Edge and Vertex pass MMB to Blender for navigation. Polygon repeats with R.
- **Snap while adjusting.** Hold Ctrl during continuous adjustments in both bevels. Release it to resume unsnapped adjustment.
- **Cancellation scope.** The current shortcuts match, but their rollback boundaries differ. Keep the boundary explicit when reviewing repeated stages. See the Poly finish method and Edge Escape handler.
- **Intentional preview difference.** Edge edits one live operation. Poly uses a ghost preview to revisit multiple provisional stages.

These findings come from source and existing manuals. They are discussion items, not approved behavior changes.

## Workshop ideas from the 2026-11-15 audit

- During a drag, lead the header with the property being changed, its current value, and its scope. A narrow viewport could show “Center Bias −0.40 · 3 stages” while the full shortcut list stays available in §.
- In §, show the selected stages’ segment count range when their resolutions differ. “3 stages · 2–6 segments” would make the effect of an equal RMB adjustment or a whole-span reset easier to predict.

# Modest Bevel

**0.4.0 beta:** optional feature sections start unchecked on a fresh install.
Core Polygon, Edge and Vertex Bevel remain enabled. Open Preferences to add
features at your own pace; saved explicit preferences are respected.
The Help button at the bottom of preferences opens the bundled offline
quickstart and manual in your default text viewer.

While a bevel is live, moving outside its viewport pauses the current gesture
and releases input to Blender's menus, Preferences and other editors. Returning
continues the same bevel; unfinished numeric entry is reverted on leaving.
Object moves, rotations and scales made elsewhere refresh the polygon preview
on return. Bevel gestures and internal Undo remain local to the modeling viewport.
If the mesh changes while you are elsewhere, returning closes the bevel and
preserves those changes. Edge and vertex bevel keep their live result; polygon
bevel removes its provisional preview. Preview hiding uses temporary mesh
attributes that are removed on exit and before saving.

Selected-stage preview caches one unchanged prefix before the selected span.
The cache is rebuilt when that prefix changes and freed when the tool ends.
Arrow-selected stages also show translucent face tints: the active stage uses
the active-stage color and the rest uses the selected-span color. Visible and
occluded tint strengths live under Stage Selection.
No stage selection keeps the ordinary preview appearance.

**Appearance → Polygon Surface → Clean Overlap Preview** stabilizes overlapping
preview faces, favoring newer stages and the current cap. Overlap Separation
adjusts its strength.
This changes preview color drawing only: mesh coordinates and the true depth
used by the orange outlines stay unchanged. Applied mesh overlaps still need
normal modeling cleanup.

Independent Blender extension for interactive polygon, edge and vertex beveling.
Requires Blender 5.2.3 or newer. This is beta software.

## Install

Use the supplied `modest_bevel-<version>.zip`, or download it from this
repository's public Releases page.
In Blender, use Preferences → Get Extensions → Install from Disk and enable
Modest Bevel. The archive has its extension manifest at the archive root.

In mesh Edit Mode, select vertices, edges or faces and press **B**.
Settings live in Preferences → Add-ons → Modest Bevel.
The B binding is editable in Blender's Mesh keymap.

## Controls

- Polygon LMB drag adjusts inset/outset or extrusion, locking to the initial direction.
- Choose Modo Behavior or Follow Gizmo for drag direction.
- Release the mouse to stop adjusting and keep the bevel active.
- R repeats a stage. Shift-LMB starts a fresh stage. Backspace removes the latest stage.
- RMB horizontal drag changes segments. Edge RMB vertical drag adjusts Support Edge.
- Tap D for Profile, T for Twist, F for Profile Bias, S for Segment Spacing, C for Center Bias.
- Move the mouse after tapping. LMB or the same key confirms the adjustment.
- Hold a shaping key and drag to adjust only while held. Double-tap resets it.
- Polygon Up/Down walks stages. Shift-arrows extend or shrink the selection.
- The active stage has yellow outlines and the selected span has cyan rings by default.
- V adjusts Bend Angle; Z adjusts Bend Direction. Both use tap/hold and double-tap reset.
- Bending selected stages makes one arc, distributing the total turn by extrusion length. Space extends the scope to the whole chain.
- The first nonzero bend raises one-segment stages to 8. RMB can reduce that afterward. Double-V resets angle and segments to 1; double-Z resets direction.
- Hold Space for All Stages adjustments when that feature is enabled.
- Edge and Vertex share the Profile gesture. Other shaping controls belong to Polygon.
- After adjusting, type on the numpad for exact values, units and arithmetic.
- Enter accepts typed input. Esc restores the value from before typing.
- B or Enter applies the bevel. RMB click also applies, with a brief span double-click window.
- Esc cancels the current operation. Polygon keeps earlier completed stages.
- Ctrl-Z and Ctrl-Shift-Z undo and redo adjustments while beveling.
- F9, or your Adjust Last Operation shortcut, opens the live settings popup.
- MMB remains navigation. Ctrl snaps applicable adjustments to increments.

Preferences use feature sections rather than Basic / Standard / Pro levels.
Profile & Spacing, Twist, Bend, Support Edge, Stage Selection and All Stages each
have an enable checkbox beside their disclosure arrow. All optional sections,
including Stack History, default off on a fresh install. Controls and shortcuts
live with their feature. Disabled features release their shortcuts on the next
bevel; existing shaping is preserved. Stack History holds six session-only recipes; Shift + wheel browses live previews.

Core Bevel contains launch and core shortcuts, Polygon/Edge/Vertex defaults,
global drag sensitivity and increment snapping. Distance and angle increments
of zero follow Blender's grid and rotation increments. Appearance contains
surface, line and gizmo styling; Stage Selection owns its highlight colors.
Numeric units and the value bubble live under Numbers & Value Display.

Each remapped action carries its tap/hold/reset behavior. Occupied bindings swap,
and individual reset buttons plus Restore Control Defaults are available. Launch
uses Blender's native Mesh keymap. Numeric entry keeps Enter/Esc;
Ctrl-Z/Shift-Ctrl-Z and MMB navigation are preserved.

Span Cage is frozen and removed from the active controls. Its implementation
and old regressions are archived in `docs/freezer/span-cage/` for future design.
Ordinary stage selection, profiles, biases and All Stages remain active.

Full details and development notes are in `docs/`.

The live settings menu focuses on the current operation: main values stay
visible, with collapsible Profile & Spacing, Geometry Options and Surface
sections. Drag behavior, numeric display and appearance live in preferences.
Enabled features determine which shape controls appear in the live menu.
Extrusion is the field formerly labeled Shift.

## Stack History

Enable Stack History, then apply a Polygon Bevel to save its whole stack.
While a new bevel is idle,
**Shift + wheel down** previews saved stacks, newest first. **Shift + wheel up**
returns toward **Current**, which sits above the six saved entries. There is no
wrapping. Change the modifier or disable history in its preference section.

Esc restores Current without dropping bevel. Editing a recalled recipe adopts
it and saves the displaced Current; B/Enter can also apply the preview directly.
Undo reverses the edit, then adoption. Ctrl-Z/Shift-Ctrl-Z while browsing return
to Current and perform its Undo/Redo in the same press. Merely scrolling adds no
Undo steps. Recipes survive geometry Undo, but disappear when Blender closes.

Recipes carry geometry settings and exact scene-scaled distances. They replay
on the current source faces, not a stored mesh. Material names match existing
destination slots; missing names inherit source materials with a notification.
Shortcuts, appearance and feature switches are preserved.

## Updates

The extension checks this repository's GitHub Releases on startup when Blender's
Allow Online Access setting is enabled. Automatic installation is enabled by
default and waits for active bevel tools to finish. Both settings can be changed
under Modest Bevel → Updates. Manual Check and Download & Install are available.

Downloads are checked against GitHub's SHA-256 digest and installed through
Blender's native extension installer. Only published versioned ZIP releases are used.

The repository and release downloads are public; no GitHub account or token is
required. Optional tokens can still be used for authenticated API requests.
Tokens entered in Blender are excluded from saved preferences.

When upgrading from 0.2.0, install the new ZIP once using Install from Disk.
That older updater does not recognize the bundled manual. Later versions can
update through the built-in updater.

## Migration from Modest

The development extraction copies existing bevel preferences into this extension
and retires the embedded bevel registration from Modest. The other Modest tools
remain available. Compatibility operators support existing `mesh.modest_bevel`
and individual Modest bevel keymap entries when those names are free.

With an older full Modest installation, disable its bevel shortcut and feature
toggles before using this extension. Remove the older standalone addon if it is
also installed. The new extension uses package ID `modest_bevel`.

## Development

The source of truth is `modest_bevel/` in this repository. It builds independently
of the former Modest workspace.

```powershell
python tools/build.py
python -B tests/check_adjustment_gestures.py
python -B tests/check_updates.py
```

GUI regressions run in a disposable Blender session with `--factory-startup
--enable-event-simulate --python tests/check_bevel_numbers.py`, and similarly for
the direction, stage-selection and `check_bevel_interface.py` scripts.
`check_replay_prefix.py` runs in background Blender and compares native replay
geometry and UVs with and without caching. See AGENTS.md for project guidance.

To publish a release, update `modest_bevel/blender_manifest.toml`, commit
the change, then run `python tools/release.py --publish`. The publisher builds
the ZIP, creates the matching `vX.Y.Z` tag and publishes the GitHub release.

## License

Modest Bevel is licensed under the GNU General Public License, version 3
or (at your option) any later version (`GPL-3.0-or-later`). See [LICENSE](LICENSE).
You may use, modify, redistribute and sell it under those terms. It is provided
without warranty; see the license for the full conditions.

The Workbench lighting references in `modest_bevel/bevel_surface.py` are from
Blender (Blender Authors, GPL-2.0-or-later). Their attribution and license notices
are retained; the combined extension is distributed under GPL-3.0-or-later.


## Release help

Update `Modest-Bevel-Quickstart.txt` when controls change and review the full
reference in `Modest-Bevel-Manual.txt` before a release. The build combines the
current quickstart and reference into the Help file, updates its version and
installer filename, and refreshes the standalone text files and ZIP checksum.

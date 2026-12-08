# Modest Bevel

Independent Blender extension for interactive polygon, edge and vertex beveling.
Requires Blender 5.2.3 or newer. This is beta software.

## Install

Download `modest_bevel-<version>.zip` from this repository's Releases page.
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
- V switches a selected span between Per Stage and Span Cage in Pro controls.
- Hold Space for All Stages adjustments in Pro controls.
- Edge and Vertex share the Profile gesture. Other shaping controls belong to Polygon.
- After adjusting, type on the numpad for exact values, units and arithmetic.
- Enter accepts typed input. Esc restores the value from before typing.
- B or Enter applies the bevel. RMB click also applies, with a brief span double-click window.
- Esc cancels the current operation. Polygon keeps earlier completed stages.
- Ctrl-Z and Ctrl-Shift-Z undo and redo adjustments while beveling.
- F9, or your Adjust Last Operation shortcut, opens the live settings popup.
- MMB remains navigation. Ctrl snaps applicable adjustments to increments.

Basic, Standard and Pro expose progressively more controls. Shared modal keys,
the snap modifier and custom drawing are editable in preferences. Appearance
groups polygon preview, stage selection, gizmo and floating value-bubble settings.

Full details and development notes are in `docs/`.

## Updates

The extension checks this repository's GitHub Releases on startup when Blender's
Allow Online Access setting is enabled. Automatic installation is enabled by
default and waits for active bevel tools to finish. Both settings can be changed
under Modest Bevel → Updates. Manual Check and Download & Install are available.

Downloads are checked against GitHub's SHA-256 digest and installed through
Blender's native extension installer. Only published versioned ZIP releases are used.

While this repository is private, GitHub authentication is needed. The updater
uses the token entered in its session-only password field, an environment token
(`MODEST_BEVEL_GITHUB_TOKEN`, `GH_TOKEN`, or `GITHUB_TOKEN`), or an existing
`gh auth login` session. Tokens entered in Blender are excluded from saved preferences.
People without repository access cannot download private releases or updates.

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
the direction and stage-selection scripts. See AGENTS.md for project guidance.

To publish a release, update `modest_bevel/blender_manifest.toml`, commit
the change, then run `python tools/release.py --publish`. The publisher builds
the ZIP, creates the matching `vX.Y.Z` tag and publishes the GitHub release.
The inherited beta license identifier remains `LicenseRef-Modest-Beta`.

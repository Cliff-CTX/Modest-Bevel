# Modo Polygon Bevel

Select faces in Edit Mode, then press **B**.

Preferences use **global feature sections**, replacing control levels. Check/uncheck Profile & Spacing, Twist, Bend, Support Edge, Stage Selection and All Stages directly in their closed headers. Open a section to remap its shortcuts. Disabling controls preserves existing shaping and releases bindings on the next bevel. **Core Bevel → Global Sensitivity & Snapping** owns shared drag sensitivity and snap increments. Optional features default off in 0.3.0. Enable the sections you want; Stack History then remembers six polygon recipes for the Blender session.

| Input | Action |
|---|---|
| LMB drag left/right | Inset / outset |
| LMB drag up/down | Extrude |
| Drag a handle | Adjust its axis |
| Double-LMB | Roll back the latest inset/extrusion stroke |
| Ctrl during a drag | Snap; releasing Ctrl retains the snapped value and continues smoothly |
| Shift-LMB | Start a fresh stage |
| R | Repeat the current stage |
| MMB | Navigate using Blender’s keymap |
| Backspace | Remove the latest whole stage and keep beveling. On the first stage, return to the starting faces. During numeric entry, erase a digit. |
| Hold Space + gesture | In normal mode, adjust inset, extrusion, slices, profile, twist, or either bias across all stages. Each stage gets the same change. |
| Space + double-tap / double-click | Reset that property across the chain. Double-RMB sets slices to one. Double-LMB zeros the last dragged axis. |
| Tap Space | Apply and run the current Space binding (Cycle Selection Mode in Morris’s keymap). |
| RMB drag left/right | Add / remove segments |
| Hold D + move left/right | Profile amount |
| Hold T + move left/right | Twist |
| Hold F + move left/right | Profile bias |
| Hold S + move left/right | Space rings toward the base or cap (−2 to +2) |
| Hold C + move left/right | Center Bias, toward both ends or the middle (−2 to +2) |
| Tap/hold V | Bend Angle; a selected run bends as one arc |
| Tap/hold Z | Bend Direction; Ctrl-Z stays Undo |
| Double-tap D / T / F / S / C | Reset that property |
| ↑ / ↓ | Walk through bevel stages, selecting one at a time |
| Shift-↑ / Shift-↓ | Extend or shrink a contiguous stage selection |
| Ctrl-Z / Ctrl-Shift-Z | Undo / redo while beveling |
| § | Numeric settings, using your Adjust Last Operation shortcut |
| X / Y, then type | Enter inset / extrusion numerically |
| Numpad digit, decimal or minus after adjusting | Type an exact value or arithmetic into the value bubble |
| Enter during numeric entry | Accept the value and keep beveling |
| Esc during numeric entry | Restore the value from before typing and keep beveling |
| I | Toggle individual faces |
| B, RMB click or Enter | Apply |
| Esc | Cancel the current stage |
| G | Apply and pass G to Blender (Move when bound) |
| Selection-mode shortcut | Apply and switch mode, including the current mode |

Each LMB stroke locks to its initial direction. Release and drag again to choose another axis.

**Drag Direction**, in Polygon Bevel preferences and at the top of §, offers
**Modo Behavior** (default) and **Follow Gizmo**. Modo Behavior uses horizontal
inset/outset and vertical extrusion. Follow Gizmo chooses the nearest displayed
handle direction after a small dead zone and locks that axis for the stroke.
Dragging along the red stem expands the cap, matching the red handle.
Ambiguous diagonal movement waits for a clearer direction.
At edge-on or nearly overlapping projected directions, Follow Gizmo draws a
leftward red handle and upward blue handle. Those displayed fallback axes also
govern the drag. Directions remain fixed throughout the stroke.
The choice applies to Polygon inset/extrusion in ordinary, selected-span and All
Stages operation. Shift-LMB starts a fresh stage using that choice. Shift-clicking
a handle explicitly chooses its axis. The legacy immediate direction-lock mode
is available under Modo Behavior.

Frame All and Frame Selected use your 3D View shortcuts and keep the bevel active.
A numpad framing shortcut (such as Numpad Decimal) frames until you have a numeric target.
After adjusting a value, the decimal starts numeric entry.

Numeric entry works in Polygon, Edge and Vertex Bevel. Start with the numpad,
then either digit row can type. Top-row selection-mode shortcuts retain their
ordinary behavior outside numeric entry. Enable Num Lock for numpad digits.
Letters form unit suffixes during entry, including C and D. Backspace edits the
expression. A second Enter after accepting can apply the bevel as usual.

Arithmetic supports +, -, *, / and parentheses. Examples include 25/2,
(20+5)*2, 20mm+1cm and 25mm/2. Add distances or multiply/divide by plain numbers.
Segments require whole-number results. Incomplete expressions and division by
zero show a hint while retaining the last valid preview.

Distances accept mm, cm, dm, m, dam, hm and km, plus in, ft, yd, mi and thou.
**Numeric Units** under Numbers & Value Display selects Metric, Imperial or Both.
Both is the default and accepts mixed expressions such as 1in + 5mm.
The other choices restrict suffixes and initial guesses to that system.
Inch/inches, foot/feet, yard/yards and mile/miles are also accepted.
Compound lengths work as 1ft 6in or 1'6".
An accepted explicit suffix is
remembered across the three bevel tools for the Blender session. Until then, a
fixed scene length unit takes priority. Otherwise, the tool samples eight
object bounding-box corners once at startup and guesses mm below 0.1 m, cm below
1 m, m below 1 km, or km above that. Imperial scenes guess in below 3 ft,
ft below 1 mi, and mi above that. The bubble shows the interpreted unit while
typing. Scene unit scale is included in conversion. Angles use the scene angle
unit. Biases and native profile values take ordinary numbers.

Ordinary numeric entry sets the targeted value. A selected span's segment entry
sets the current stage's count and changes the other selected counts by the same
amount, within limits. After an All Stages gesture, numeric entry is a shared
change from each stage's value, labeled All Stages in the bubble. Accepted entry
is one internal Undo step. Esc or loss of window focus restores the state from
before entry. Typing remains visible when the ordinary cursor readout is disabled.
Change Space under **All Stages → Hold for All Stages**.

Toggle **Show Value Near Cursor** in **Modest Bevel → Numbers & Value Display**. The same setting applies to all three bevels.

While adjusting, related grouped gizmos replace the ordinary handles. The
active control is highlighted; confirmation or release restores ordinary handles.
Numeric entry and settings popups hide the gizmos. The value bubble stays available.
**Appearance → Gizmo** sets size, stem thickness, opacity,
inset/amount color and extrusion/support color for all three bevels. Picking scales
with the handles. MMB interrupts an adjustment and hands navigation to Blender.

In a selected span, cyan rings mark the selected stages. The active stage has yellow outlines. Plain arrows move the active stage and select it alone. Shift-arrows keep a fixed anchor, shrinking or extending the selection as you walk. Down Arrow to the newest stage with no Shift restores the ordinary look. Later stages remain in place while you edit earlier ones.

Bend uses **V** for Angle and **Z** for Direction. Selected stages form one arc,
with the turn distributed by extrusion length; Space extends the scope to all
stages. The first nonzero bend raises one-segment stages to 8. RMB can reduce
that afterward. Double-V resets angle and segments to 1 throughout the scope;
double-Z resets direction. A fresh stage continues from the bent cap with zero
additional bend, while Repeat copies the bend. Span Cage is frozen; see
`freezer/span-cage/` for the archived implementation.

With earlier stages included, double-tap D, F, S, C or T to clear just that property throughout the selected span, including contributions from older stages. Ctrl-Z restores it as one edit. Double-RMB resets the selected stages to one segment. Single-RMB Apply waits briefly for a possible second click.

Profile needs at least two segments. Settings stay when you dismiss §. Fresh stages reset shape values; Repeat copies them.

Tap any shaping key (D, T, F, S, C, V or Z), release it, then move the mouse to adjust.
LMB confirms that value and leaves bevel active. Hold the key and drag to adjust
only while held. Double-tap still resets the property. These gestures follow
remapped keys and apply to selected spans, plus Edge and Vertex
Profile. With Space held, shaping keys also support tap-to-engage for All Stages.

While a tapped shaping control is active, tap its key again to confirm the value.
LMB also confirms. A quick double-tap before adjusting still resets the property.

When entering an exact value on a stage selection, the number sets the active stage’s value and changes the other selected stages by the same amount, within limits. The live settings popup also edits the selected stages.

**Modo Bevel → Appearance** groups the custom drawing
settings into Polygon Surface, Polygon Lines & Occlusion, and Gizmo. Stage
Selection owns its highlight colors; Numbers & Value Display owns the bubble.
Appearance changes redraw live. Gizmo length and tip-size changes also update
picking. Surface Tint and Surface Brightness affect the shaded polygon preview;
Follow Viewport MatCap chooses whether that preview uses the viewport MatCap.
Right-click a preference and choose Reset to Default to restore that setting.


## Remapping

Each feature section contains its shortcuts. Core Bevel owns launch, mouse,
repeat/remove, apply/cancel and shared sensitivity/snapping controls. Each action
keeps tap/hold/double-tap when rebound.
Occupied bindings swap; reset icons restore one action and Restore Control
Defaults restores all internal controls. Launch uses Blender's native Mesh
keymap. Ctrl-Z/Shift-Ctrl-Z, numpad entry and MMB navigation stay available.
Bindings are read when starting the next bevel.


## Stack History

- Enable Stack History, then apply a polygon stack to save it. Six distinct recipes are kept, newest first.
- While idle, **Shift + wheel down** enters history; **Shift + wheel up** returns
  toward **Current** at the top. No wrapping. The modifier is configurable.
- Every notch previews the recipe on your current source faces. The header and
  optional value bubble display its position.
- **Esc** returns to Current, including its stage selection and stroke history.
- Start an adjustment to adopt the preview. The displaced nonempty Current is
  saved, and Undo can undo the edit, then adoption.
- **B / Enter** applies a historical preview directly, also saving Current.
- **Ctrl-Z / Shift-Ctrl-Z** while browsing restore Current and undo/redo it in
  the same keypress. Browsing itself never enters adjustment Undo.
- Duplicate recipes move to newest. A seventh distinct recipe drops the oldest.
- History is shared across objects and files in this Blender session; geometry
  Undo does not erase it. No recipes are written into the blend file.
- Recipes preserve dimensions, stage options and shape values. Material names
  map existing destination slots; missing names inherit with a notification.
- Wheel browsing stays inactive during drags, latched adjustments, number entry,
  popups and All Stages holds. Plain wheel navigation stays available.


## Grouped adjustment gizmos

- Profile amount / bias share a group (D/F).
- Segment spacing / center bias / slice count share Spacing (S/C/RMB drag).
- Bend angle / direction share Bend (V/Z).
- Twist has its own ring (T).
- Inset / extrusion and Edge amount / support keep their familiar paired handles.

Groups appear on press and remain during a tap-engaged adjustment. The active
control is highlighted. Click a related handle and drag horizontally to switch;
a short click on a shape handle tap-engages it. Clicking empty space confirms.
Count handles are click-drag controls; a plain click never applies the bevel.
Group titles show Current Stage, Selected Stages or All Stages. Stage Selection
and Stack History remain scope/history indicators. Color/size/opacity use the
existing Gizmo preferences, and the master checkbox hides both ordinary and
grouped handles. Only supported, enabled controls are shown. Physical remaps,
reset, snapping, internal Undo and cross-editor drag capture remain shared.

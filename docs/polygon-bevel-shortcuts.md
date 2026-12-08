# Modo Polygon Bevel

Select faces in Edit Mode, then press **B**.

**Controls** at the top of Modo Bevel preferences and at the bottom of the live settings popup sets the level for all three bevels. Basic is the fresh-install default. Choose Standard for polygon profile, twist, biases, selected spans, and advanced mesh settings. Pro also enables Span Cage and All Stages. You can switch during a bevel and preserve the shape.

| Input | Action |
|---|---|
| LMB drag left/right | Inset / outset |
| LMB drag up/down | Extrude |
| Drag a handle | Adjust its axis |
| Double-LMB | Roll back the latest inset/extrusion stroke |
| Ctrl during a drag | Snap |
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
| Tap V | Toggle Per Stage / Span Cage on the selected span |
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
**Numeric Units** under Bevel Shared Controls selects Metric, Imperial or Both.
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
Change Space under **Bevel Shared Controls → Modal Shortcuts → Hold for All Stages**.

Toggle **Show Value Near Cursor** in § or in **Modest → Modo Bevel → Bevel Shared Controls**. The same setting applies to all three bevels.

The bevel gizmo hides while adjusting a value and returns on release. The value
bubble remains available during adjustments and numeric entry.
**Bevel Shared Controls → Gizmo Appearance** sets size, stem thickness, opacity,
inset/amount color and extrusion/support color for all three bevels. Picking scales
with the handles. MMB interrupts an adjustment and hands navigation to Blender.

In a selected span, cyan rings mark the selected stages. The active stage has yellow outlines. Plain arrows move the active stage and select it alone. Shift-arrows keep a fixed anchor, shrinking or extending the selection as you walk. Down Arrow to the newest stage with no Shift restores the ordinary look. Later stages remain in place while you edit earlier ones.

With two or more stages selected using Shift-arrows, tap **V** or open **§ → Profile Mode → Span Cage**. The cyan joins act as control rings for a continuous profile. D adjusts smoothing, S distributes samples along the span, C gathers them toward the middle or both ends, and F biases smoothing toward one end. RMB drag changes the cage resolution from its initial one segment per stage. Switch to **Per Stage** to recover the original stage settings and segment counts. Hold T to twist across the whole cage. Double-T resets cage twist.

With earlier stages included, double-tap D, F, S, C or T to clear just that property throughout the selected span, including contributions from older stages and cages. The reset carries across both profile modes. Ctrl-Z restores it as one edit. Double-RMB resets the selected stages to one segment. Single-RMB Apply waits briefly for a possible second click.

Profile needs at least two segments. Settings stay when you dismiss §. Fresh stages reset shape values; Repeat copies them.

Tap any shaping key (D, T, F, S or C), release it, then move the mouse to adjust.
LMB confirms that value and leaves bevel active. Hold the key and drag to adjust
only while held. Double-tap still resets the property. These gestures follow
remapped keys and apply to selected spans and Span Cage, plus Edge and Vertex
Profile. With Space held, shaping keys also support tap-to-engage for All Stages.

While a tapped shaping control is active, tap its key again to confirm the value.
LMB also confirms. A quick double-tap before adjusting still resets the property.

When entering an exact value on a stage selection, the number sets the active stage’s value and changes the other selected stages by the same amount, within limits. The live settings popup also edits the selected stages.

**Modo Bevel → Bevel Shared Controls → Appearance** groups the custom drawing
settings into Polygon Preview, Stage Selection, Gizmo, and Value Bubble.
Appearance changes redraw live. Gizmo length and tip-size changes also update
picking. Surface Tint and Surface Brightness affect the shaded polygon preview;
Follow Viewport MatCap chooses whether that preview uses the viewport MatCap.
Right-click a preference and choose Reset to Default to restore that setting.

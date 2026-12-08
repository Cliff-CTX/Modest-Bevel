# Modo Edge Bevel workshop

Use Modo Edge Chamfer as the behavioral reference. Build native Blender functionality first. Display name: Modo Edge Bevel. B should invoke it in edge selection mode and Polygon Bevel in face selection mode. Future shortcut assignment should use Blender's native keymap infrastructure.

## User hands-on observations and intended behavior

Morris tested Modo **Edge Bevel in Inset mode**, not Edge Chamfer. Treat these as observations of that tool and likely shared interaction conventions, pending any Chamfer-specific differences.

- Handle appears on activation.
- Held LMB horizontal adjusts inset amount; vertical adjusts Mitering Offset.
- Initial drag direction locks the stroke. Release stops adjustment and leaves the tool live.
- Undo reverts the latest adjustment while the tool remains active, like Polygon Bevel.
- Pressing B again drops the tool.
- Switching selection mode drops the tool.
- Other keys, including Escape, appeared to drop the tool and keep the result. This is an observation with uncertain breadth, not an exhaustive key rule.
- Desired wrapper behavior: Escape should cancel the whole current tool operation. Define the boundary across repeated stages before changing Polygon Bevel's existing current-stage cancellation.
- Space-to-properties is not a desired interaction priority. Native shortcut assignability remains the goal.

Shared bevel TODO: a modifier for free two-axis dragging that temporarily bypasses per-stroke axis locking, consistent across bevel modes. Choose the modifier after checking existing navigation and snap gestures.

Selection-mode memory belongs to the separate [component selection workshop](component-selection-workshop.md).

Design direction agreed with Morris: build the best robust bevel with Modo interaction roots. Include useful Blender-specific capabilities, and choose the more capable or reliable behavior when the applications differ. Exact Modo parity is a reference, not the product's limit. Evaluate native offset modes, custom profiles, independent inner/outer miters, intersection methods, normal handling and seam/sharp controls for inclusion.

For untested interactions shared with Polygon Bevel, use its established behavior as a working assumption where applicable. Label assumptions and refine through ordinary user testing. Preserve verified Edge Chamfer-specific gestures such as MMB Depth.

## Native-first scope

The shared Mesh shortcut runs mesh.modest_bevel and prefers Edge in mixed edge/face mode when enabled. Explicit Edge and Polygon commands each open their own tool. The default B binding is editable in Blender's Keymap preferences. When Keymapper owns the binding, disable Register Default Bevel Shortcut under Bevel Shared Controls and assign Modo Bevel in Keymapper.

Modo Edge Bevel owns the modal, live settings and Blender redo entry. It starts idle with handles. Freehand LMB horizontal drag adjusts amount. RMB locks each stroke horizontally for segments or vertically for Support Edge. Hold D and move horizontally to adjust profile. Hold Ctrl during a continuous adjustment to snap. Double-tap D to restore the configured Edge profile. Release ends each stroke. Ctrl-Z undoes a stroke and Ctrl-Shift-Z redoes it. Enter or the launch shortcut applies. A short LMB click keeps the tool active. A plain RMB click applies. MMB is available for navigation. Freehand LMB strokes and handle picking use the same direction lock as Polygon Bevel. Another keyboard shortcut applies and continues into its Blender action. Modifier keys alone and viewport navigation keep the bevel active. Esc cancels. The current Adjust Last Operation shortcut opens numeric settings during or after beveling. Edge Bevel updates the actual edit meshes with Blender native bevel on each changed setting. Apply keeps the displayed geometry. Esc restores the original meshes and selection. Polygon Bevel retains its ghost preview for multi-stage adjustments. Support Edge (Modo Mitering Offset) follows the finished bevel boundary on supported convex planar faces. Closed outlines use a native even inset. Adjacent strips share crossing vertices. Each connected run clamps to its available clearance or skips as a unit. The header reports clamping and skipped runs. Inner Arc Spread remains a separate numeric setting. Concave and nonplanar supports, oblique corner parity and the Modo Depth curve remain open.

Preferences use one Modo Bevel foldout, separated Edge/Poly groups and a Bevel Shared Controls group at the bottom. Edge defaults expose measurement modes, segments, profile, overlap clamping, Loop Slide, miters, intersection, normal handling, seam/sharp marking and material slot.

Expose native bevel amount and measurement modes, segments, profile, custom profiles, overlap clamping, material assignment, inner and outer miters, intersection method, Loop Slide, seam/sharp marking, Harden Normals and face strength where useful.

These are native capabilities, not established one-to-one Modo equivalents. Verify measurements and visible results before presenting them as matches.

## Modo interaction probes

Use disposable fixtures and preserve the user's scene. Investigate through the Modo connector.

- Idle activation, first click, freehand drag axes, handle direction and release behavior.
- Segment and depth gestures, modifier keys, double clicks and key repeat.
- Selection after application, selected chains versus separate edges, and same-mode shortcuts dropping the tool.
- Repeat, cancellation and Undo while active.
- Single edge, loop, three-edge junction, concave corner and open boundary.
- Zero amount, excessive width, nonuniform object scale, UV seams and material boundaries.

## Features requiring special care

- Modo Inset/Width versus Blender Offset/Width measurements, especially at oblique angles.
- Modo Depth percentage versus Blender Profile. Establish geometric correspondence.
- Round/Square/Sharp shape mapping and profile reversal.
- Offset in Parallel and Offset along Coplanar Edge versus offset modes and Loop Slide.
- Stop at Edge versus Clamp Overlap at junctions.
- Auto Weld scope and tolerance. Avoid merging unrelated nearby geometry.
- Sharp Corner and Profile/Triangle Fan end treatments versus native miters and intersection topology.
- Mitering Offset adds coplanar strips beside the bevel. Blender miter choices address corner intersections; extra strips need separate geometry.
- Coplanar Flatness threshold and boundary extension behavior.
- Custom-profile editing, storage, reverse depth/direction and redo support.
- Compare preview, final application, internal Undo and host Undo with native geometry.

## References

- [Modo Edge Chamfer](https://learn.foundry.com/modo/content/help/pages/modeling/vert_edge_poly_comp_tools/edge_chamfer.html)
- [Modo Edge Bevel](https://learn.foundry.com/modo/content/help/pages/modeling/vert_edge_poly_comp_tools/edge_bevel.html)

Installed Blender API inspected during workshop. Native options include OFFSET/WIDTH/DEPTH/PERCENT/ABSOLUTE, SUPERELLIPSE/CUSTOM profiles, outer SHARP/PATCH/ARC, inner SHARP/ARC and ADJ/CUTOFF intersections.

Modo gestures and topology parity remain unverified at this checkpoint. Live edge.chamfer attributes have been inspected.

## Initial live probes — 2026-11-14

Disposable scene Untitled (2), scene.set index 3, holds probe meshes. Original protobevels.lxo scene was restored active after testing. No original geometry was edited.

Single edge of a unit cube, offset 0.1:

- Mode 0 is Inset. Endpoints land 0.1 along each adjacent face.
- Mode 1 is Width. Endpoints land 0.07071068 along each face, giving a 0.1 diagonal bevel width at this right angle.
- Segments 1 gives 10 vertices and 7 faces. Segments 3 gives 14 vertices and 9 faces. Segments 0 behaves like 1.
- At 3 segments and Depth 1, an intermediate cross-section coordinate is (0.01339746, 0.05). At Depth 0 it is (0.03169873, 0.06830127), on the flat chord. At Depth -1 it is (0.05, 0.08660254), on a concave arc.
- The intermediate depth samples fit interpolation through the flat chord between rounded and concave states. This is not evidence of a direct Blender profile-number conversion.
- Scripted apply/off reported zero selected edges afterward. Confirm intended interactive selection before adopting that result.
- MeshGeometry vertex wrappers returned stale coordinates after topology edits. Read coordinates through geometry.provider.meshFromMeshChannel(item.internalItem), then its PointAccessor. Layer-service queries also retained stale layer state in these probes.
- Viewport capture confirmed a cube fixture, but the beveled edge was on the underside and the capture did not visually validate the cross-section. Numeric accessor measurements establish the geometry findings above.

Mouse drag mappings, handle behavior, interactive Undo, junctions, UVs and overlap behavior still require tests. No UI automation was used.

## Geometry comparison groundwork

Recorded 40 scripted Chamfer fixtures in tests/edge-chamfer-modo-results.json and native Blender results in tests/edge-chamfer-comparison.json. Reproduction scripts are probe_edge_chamfer_modo.py and compare_edge_chamfer_blender.py. Scripts create separate scratch scenes, restore the active scene, and do not modify the installed addon. Repeated probe runs left multiple scratch scenes open.

The comparison uses native OFFSET/WIDTH, 3 segments, round profile 0.5 and Clamp Overlap. It measures symmetric nearest-vertex distance and vertex/face counts. Matching counts and coordinate sets do not establish identical face connectivity, UVs or shading.

### Findings

- Single edges, a cube loop, a two-edge chain and separate edges matched counts and vertex positions within 5e-9 local units.
- A right-angle concave L-prism edge matched within 1.2e-7 local units.
- A three-edge cube corner matched counts (28 vertices, 22 faces), with vertex differences up to 0.00358 at offset 0.1. Native corner filling is a useful foundation but not identical.
- Acute/obtuse wedges at 45/135 degrees produced matching counts but different positions. Inset comparison differed by up to 0.01155/0.00326. Width differed more. Do not promise oblique-angle measurement parity without further conversion work.
- Large offsets demonstrate a difference between Modo Stop at Edge and Blender Clamp Overlap. On the tested three-edge corner, changing Modo Stop at Edge changed positions by up to 0.12560.
- Boundary extension is a definite gap. Modo with extension off leaves a boundary unchanged; with extension on it adds three strips (4 to 10 vertices, 1 to 4 faces). Native Blender edge bevel leaves this open boundary unchanged.
- Zero and negative amount leave the fixture unchanged and preserve the selected edge in scripted Modo application.
- Round versus Square/Sharp changes topology. Round generated 14 vertices/9 faces; the other modes generated 12/10. They are not merely synonyms for a Blender profile value.
- A skewed three-edge corner distinguishes Parallel on/off (up to 0.00709 coordinate difference).
- Mitering Offset 0.05 added geometry: single-edge result changed from 14/9 to 18/11. The wrapper matches all 18 recorded positions on this fixture within 3e-8 local units.
- Coplanar-edge fixtures were exercised with the coplanar switch both ways. Same counts do not establish equivalence on mixed faceted topology.
- Auto Weld on/off at a collapsing loop both produced 17/17. This case did not isolate a distinct Auto Weld effect.
- Edge End 0/1 and Sharp Corner on/off did not distinguish geometry on these simple fixtures. More demanding endpoint/nonmanifold cases remain needed before implementing exact parity.
- Nonuniform item scale (2,3,1) left local generated coordinates identical. The amount is model-space in this direct-modeling fixture, so displayed world widths scale with the object.
- Material override assigned ProbeWall to precisely the three new strip faces and retained neighboring SideA/SideB tags.
- UV seams were seeded as separate per-face islands and exported after Chamfer. Native Blender's resulting corner UV multiset differed. Preserve native interpolation in the first beta and treat Modo UV parity as separate work. The deliberately artificial UV islands do not establish texture quality.
- Captured the scratch corner fixture to inspect visible geometry. Restored protobevels.lxo active afterward.

### Live interaction mapping

Installed inmapdefault.cfg supplies additional evidence: B invokes conditionalCommand foundry_bevel 1; Q invokes tool.drop; Ctrl-Z/Ctrl-Shift-Z invoke app.undo/app.redo; Escape invokes escape. In this installed version Space opens MiniProps and Alt-Shift-Space invokes select.nextMode. These are factory bindings, not proof of the user's effective bindings or tool outcomes. Do not infer classic Space-to-drop from older manuals.

qa.attr.haul returns mappings only after edge.chamfer is active:

| Attribute | Live mapping |
|---|---|
| Offset | lmb / x |
| Segments | rmb / x |
| Depth | mmb / x |
| Mitering Offset | lmb / y |

These are configured mappings, not physical mouse tests. Per-stroke direction locking, idle handle behavior, modifier effects, repeat, cancel and interactive Undo still need user-driven confirmation. Scripted apply generally drops generated edge selection; it must not silently decide the wrapper's preferred selection behavior.

### Hands-on confirmation checklist

Use a disposable cube, select one visible edge, and activate Edge Chamfer explicitly.

1. Before clicking, does a handle appear and does mouse movement alone change anything?
2. Drag horizontally with LMB, release, then move without buttons. Does adjustment stop on release?
3. Make a vertical LMB stroke. Does it change Mitering Offset? Try a diagonal stroke and report whether it locks an axis or changes both.
4. RMB horizontal should change Segments and MMB horizontal should change Depth. Does a plain click on either button apply, repeat, reset, or do nothing?
5. Make two distinct adjustments, then Ctrl-Z twice. Does each Undo revert a stroke while the tool remains active? What does redo restore?
6. After making a bevel, test Q and Escape separately on fresh runs. Does each keep the mesh, restore it, or merely drop selection? Report whether the tool stays active.
7. Test Shift-LMB and a repeated B on separate fresh runs. Do they start a new operation, repeat, or toggle the tool?
8. Press the current edge-mode shortcut with the tool active. Does it apply/drop while keeping edge mode? Switch to face mode and inspect resulting selection.

Record observations in small batches. These questions concern Modo behavior; final wrapper choices can follow the user's preferred Polygon Bevel interaction.

### First-beta decisions supported by this groundwork

#### Parked — Support End Fill (2026-11-16)

Morris chose to defer additional filling options for the surrounding end faces.
Possible future choices are Polygon, Triangles and Prefer Quads. Preserve the
bevel and support boundaries, check quad shape quality, and investigate which
existing corner a triangle fan would use. Revisit if normal use reveals repeated
manual cleanup cuts worth automating.

#### Open ends on a faceted ring (2026-11-15)

Tested classic Edge Bevel and Edge Chamfer on a 16-sided band with two rows of quads, selecting parts of its raised center ridge. Compared a single edge and two runs separated by one or two unselected edges. At amount 0.1, classic Round formed a pointed end even with Mitering Offset zero. At support 0.05 the existing bevel tip stayed fixed. An additional point split the outgoing unselected edge, and two quads joined the upper and lower support rails to that point. The gap retained its center edge. Increasing Round Level kept this same local arrangement.

Chamfer's Edge End setting matters here. Profile terminated at the original endpoint cross-section. Triangle Fan put a tip into the gap and a second point beyond it with support enabled. Classic Square and Sharp produced identical face geometry on the tested raised band but differed from Round. Zero Depth changed the surface while preserving the measured tip positions. Chamfer's parallel toggle produced identical geometry on this symmetric fixture.

At support 0.19 on the one-edge gap, the two classic support tips passed each other along the original edge. Chamfer's Stop at Edge and Auto Weld toggles produced identical face geometry to its large-support baseline here. For Modest, explore support quads around existing pointed ends and constrain opposing tips along a short shared edge before splitting it. Tip creation for a blunt native bevel is a separate endpoint decision.

Use Blender's native geometry, profiles, miters, overlap clamp and data interpolation, with clearly named native settings. Amount/segment/depth gestures can follow the verified Modo mappings. Keep Modo boundary extension, extra miter strips, exact Depth/shape conversion, coplanar semantics and UV parity in the special-care queue. Establish the gesture details with the user before implementation.

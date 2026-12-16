# Modo Polygon Bevel — options TODO

Reference for future additions to the § popup. Geometry options belong to the current bevel stage and should participate in preview, Undo, redo, and repeat. The beta already covers signed Shift and Inset, grouped or individual faces, and linear Segments.

Shared bevel design direction: Modo-rooted interaction with useful Blender-specific capabilities. Choose the most capable, robust approach when behaviors differ. Evaluate native features alongside Modo options; exact source-tool parity does not limit the finished tool.

Shared interaction TODO: a held modifier for free two-axis dragging that temporarily bypasses stroke direction locking, consistently across bevel tools. Check conflicts with snapping and navigation before assigning it.

Escape semantics workshop: Morris prefers cancellation of the whole current tool operation. Polygon Bevel currently cancels the current stage while preserving accepted stages. Agree on the operation boundary before changing it.

Future separate module: a Modo-style wrapper for Blender’s native Edge Bevel.

Stage selection TODO: offer a whole-span bias option. Measure across all selected stages with one shared midpoint so join rings can move. The current per-stage bias keeps the join rings anchored and spaces cuts around each stage’s own midpoint.

Future separate module: Modo Loop Slice. Workshop its interactive behavior in Modo before implementation.

![Modo Polygon Bevel tool properties](modo-polygon-bevel-options.png)

## Native options available in the beta

The § popup exposes Offset Even, Offset Relative, Inset Open Edges, Edge Rail, Interpolate Face Data, and an optional wall material slot. Inset Open Edges and Edge Rail apply to grouped regions. The options below use Blender's own behavior; Modo comparisons are reference cases.

| Candidate | Native Blender starting point | Comparison before adding to the popup |
|---|---|---|
| Offset Even | Both BMesh inset operations expose `use_even_offset`. Modest currently passes true. | Compare both settings on a trapezoid. On Modo’s 45° corner, a 100 mm even inset moved the vertex 261 mm. With Even off it traveled 100 mm. |
| Open Boundary | Region inset exposes `use_boundary`. Modo’s switch means leave exposed mesh edges open, so the candidate mapping is inverted. | Compare a cut ring with two physical border edges. The Modo test made 16 walls with Open Boundary off and 14 with it on. Individual inset has no boundary parameter. |
| Edge Rail | Grouped inset exposes `use_edge_rail`. Modo follows an internal edge and prefers the one closest to perpendicular to the contour. | Compare a skewed grid and a corner with two candidate rails. Expose for groups if the result matches. |
| Use Material / Material Name | Use the object's material slots and assign face material indices to the new walls, including segmented walls. | Preserve source-cap materials. Check two adjacent materials, a repeated bevel, and Cancel. |

Foundry documents the geometry options and their dependencies. The BMesh arguments above were also queried from the installed Blender 5.2.3 LTS runtime. [Modo Polygon Bevel](https://learn.foundry.com/modo/content/help/pages/modeling/vert_edge_poly_comp_tools/polygon_bevel.html) · [Blender Inset Faces](https://docs.blender.org/manual/en/5.2/modeling/meshes/editing/face/inset_faces.html)

## Make UVs

Modest uses native inset with `use_interpolate=True`; additional segments subdivide the wall edges. Blender's UV result depends on the movement. In an isolated 5.2.3 test, two adjacent unit quads shared a geometric edge, with their cap UV islands separated into U ranges 0–1 and 3–4. Each row began from that same mesh.

| Operation | Walls with nonzero UV area | Resulting cap U ranges |
|---|---:|---|
| Native region extrude, translated 0.25 along the normal | 0 of 6 | 0–1 and 3–4 |
| Modest grouped Shift 0.25, Inset 0 | 0 of 6 | 0–1 and 3–4 |
| Same Shift, Inset 0.1 | 6 of 6 | 0.1–1 and 3–3.9 |
| Same bevel, 3 segments | 18 of 18 | 0.1–1 and 3–3.9 |
| Individual, Inset 0.1, Shift 0.25 | 8 of 8 | 0.1–0.9 and 3.1–3.9 |

Keep native interpolation as the baseline. A depth-only extrusion can stretch a texture from a line of UVs on each wall. This is the strongest reason to investigate optional **U / V strips**. Nonzero area alone does not establish good packing or distortion.

- [ ] Compare wall loop UV coordinates in all three Modo modes on the same seam fixture. The supplied UI labels the first mode **Connected**; the manual calls the default **None**. The running tool reports default enum index 0. Foundry describes U and V as creating new UVs in negative UV space along the chosen axis.
- [ ] Before implementing strips, compare Blender's existing UV operations on the new walls only. Check seam placement, aspect ratio, multiple UV layers, a mesh without a UV map, and a second bevel. Preserve the caps and unrelated UV islands. [Foundry UV options](https://learn.foundry.com/modo/content/help/pages/modeling/vert_edge_poly_comp_tools/polygon_bevel.html)

## Blender features to consider next

| Candidate | Native starting point | Decision before adding |
|---|---|---|
| Select the new walls on finish | Blender Inset Faces calls this **Select Outer**. Modest already tracks the generated walls. | Keep the caps active during repeat. Decide whether final selection includes every wall band or only the last stage. |
| Outset around a selection | BMesh region inset offers **use_outset**. It operates on the surrounding region and differs from signed negative thickness. | Compare an isolated face and a face surrounded by neighbors. Start with grouped mode and check which faces become the working caps. |
| UV strips for long extrusions | Blender's Follow Active Quads can lay out connected quads in UV space. | Compare it on newly created walls only; define the seam and seed quad, and preserve untouched UV islands. |
| Face strength on generated walls | Blender's mesh face-strength tools and Weighted Normal modifier use face strength for shading. | Try weak walls and a strong cap on a hard-surface mesh with an existing Weighted Normal modifier. |
| Mark the lip sharp or as a seam | Blender stores sharpness and UV seams on mesh edges. | Decide which perimeter gets marked on repeat. Internal segment rings should remain separately addressable. |
| Profiled sidewalls | Blender's edge bevel has segment and profile controls. Polygon Bevel already owns the wall rings. | Compare profiles on a planar cap before deciding whether to reuse a native edge operation or position the existing rings. |

These are candidates for future work. The native inset controls above already ship in the popup.

## Other reference controls

### Bend beta — implemented 2026-12-09

- [x] Bend Angle (V) and Bend Direction (C), tap/hold, numbers, snapping and reset.
- [x] Ordinary stage, selected run as one circular arc, and Space for All Stages.
- [x] Preserve centerline length; downstream stages follow the turned cap.
- [x] First nonzero bend raises one-segment stages to 8; double-V resets angle and segments to 1.
- [x] Native inset/extrude topology and UV interpolation, followed by custom ring positioning.
- [x] Grouped/individual faces, signed bends, reverse extrusions, profile/twist/spacing, Undo/Redo and Preview/Apply checked.
- [ ] Continue hands-on testing and refine the feel and mixed-direction/irregular geometry cases.

### Span Cage — freezer

- [ ] Revisit its design only after a new workshop. Implementation and old tests
  live in `freezer/span-cage/`; the active V shortcut belongs to Bend Angle.

### Restore Stack — parked for a deeper workshop

Idea recorded 2026-12-09; no implementation decision yet. Select an applied
stack's cap or walls, recognize the stack, recover its original source patch,
and reopen it as an editable live bevel. Esc would restore the applied mesh as
it was before Restore; applying would replace it with the edited result.

- [ ] Explore matching the current selection against known stack recipes.
  A recipe alone does not reliably recover the original source geometry.
- [ ] Consider an optional restoration record saved when Modest applies a
  stack: recipe, original mesh patch and enough result identity to validate
  that restoration is still safe. This is a candidate approach, not agreed scope.
- [ ] Define how cap/wall selections identify a stack, including ambiguous,
  partial, overlapping or nested stacks and geometry edited since application.
- [ ] Preserve unrelated edits, UVs, materials, seams, selection and other mesh
  data; define cancellation, native Undo/Redo and interaction with modifiers.
- [ ] Decide storage cost, persistence in blend files, record invalidation and
  whether restoration survives the recipe leaving the six-entry session history.
- [ ] Treat recognition without saved restoration data as a separate research
  question. Workshop the design before implementing or assigning a shortcut.

### Tentative workshop — W/E/R transforms while beveling

Morris is considering free translation, rotation and scaling during Polygon Bevel, using W/E/R. Pipe construction is a motivating example. Workshop only, pending a decision.

- [ ] Decide whether transforms act on the current cap, selected stage span or entire chain, and how subsequent stages inherit the transformed cap.
- [ ] Explore native Blender transform interaction within the live bevel, including axis constraints, pivots, snapping, numeric input, confirm and cancel. Preserve deterministic preview, repeat, resets and Undo.
- [ ] Resolve W/E/R bindings against the user's keymap and existing R Repeat before choosing controls.
- [ ] Consider profile easing for how translation, rotation, scale and bend build through the segment rings. Morris clarified that easing is the intended idea here. Explore linear, ease-in, ease-out and ease-in/out as workshop examples, with controls and defaults still open. Compare how these interact with the existing Profile Bias, Segment Spacing and Center Bias.

### Tentative workshop — progressive preference levels

Morris suggested three levels, provisionally Basic, Extended and Pro, to make the growing bevel controls approachable. Names and contents remain open.

- [ ] Group preferences by increasing depth of control so someone can start beveling without encountering every advanced setting at once.
- [ ] Decide whether these levels only reveal settings or also affect available interactions. Define how existing advanced values are shown when a simpler level is selected, so hidden settings remain understandable.
- [ ] Include future bend, free transforms and their profile easing controls when reviewing the organization.

### Future workshop — revisit an individual stage

Implemented December 8, 2026. Plain Up/Down walks a single active stage. Shift-arrows extend or shrink a contiguous selection. Yellow outlines identify the active stage, cyan rings identify the selected range, and later stages follow edits to earlier stages.

### Whole-wall profile and twist workshop

The first beta uses the existing Segments count for the full height. Profile Amount is a signed distance with zero displacement at the base and cap and maximum displacement halfway up. Total Twist is the final angle for each connected cap, distributed from base to cap. More segments sample the same shape more finely. One band supports twist; a curved profile needs at least one intermediate ring.

Future lip variant: preserve a straight portion, choose where the lip begins, and allocate a chosen number of bands to the lip. Keep lip height and lip resolution independent. Evaluate the whole-wall version by blind use before choosing more controls.

Fresh-stage behavior agreed after testing: Shift-click resets Profile Amount and Total Twist to zero alongside Inset, Shift, and Segments (one). Repeat copies the current shape. Undo back into the previous stage restores its profile and twist.

| Modo control | Meaning and next check |
|---|---|
| Shift / Inset ± | Independent random ranges. Check whether Modo samples per face or per group and whether repeat reuses the variation. |
| Edges Inner / Outer | Outer can preserve the cap outline while building outside it. Test Blender Outset on attached and isolated faces separately. Signed negative inset already expands the cap. |
| Square Corner / Thicken Polygon | Square Corner adds corner quads. Thicken adds flipped source faces. Compare topology and normals on an open sheet before choosing a Blender operation. |
| Max Smoothing Angle / Use Vertex Normal Map | These steer grouped Shift. Reuse the folded-face fixture; also test a mesh with explicit normals. |
| Auto Weld / Weld Range | Modo handles planar inset collisions. On the U-shaped fixture a fully collapsed cap disappeared with Auto Weld enabled. Compare first-contact topology and remaining selection. A mesh-wide weld would affect unrelated vertices. |
| Falloff Weight / Falloff Shift / Falloff Inset | The installed Modo tool help confirms that Shift and Inset may be weighted separately. Measure Averaged on unequal weights before mapping it to Blender. |
| Reverse Direction / Reverse Inset / Keep Aspect | Profile controls. Revisit with profile support; Keep Aspect derives inset from the profile proportions. Modo also supports adaptive segments at zero with a 1D profile. |

Descriptions in this last table follow [Foundry's tool reference](https://learn.foundry.com/modo/content/help/pages/modeling/vert_edge_poly_comp_tools/polygon_bevel.html) and the installed Modo 17.1 tool help. The comparison tasks are open.

## Modifier preview compatibility — 2026-12-09

- [x] Consistent base-mesh fallback for unsupported Edit Mode modifier stacks,
  with contextual notice and restoration at Apply/Cancel, UI and save boundaries.
- [x] Native Mirror preview: modifier order, axes, merge/bisect, UVs, vertex groups,
  separate mirror-object transforms, role propagation, density guard and
  preview/apply agreement. Source modifiers stay untouched for supported stacks.
- [ ] Workshop Mirror Clipping as an explicit constraint on bevel shaping.
  Native Mirror evaluation does not supply Edit Mode transform constraints to
  our inset/extrude/twist/bend calculations. Generated faces remain previews of
  the editable source, not a second selection domain.

## Modifier preview expansion — 2026-12-09

- [x] Combined Mirror/Subdivision/Smooth by Angle: all six orders, reordering,
  visibility toggles and native Apply parity (geometry, normals, UVs and weights).
- [x] Native Solidify: Simple/Complex, open boundaries/rims, thickness groups,
  material offsets, supported mixed stacks and Apply parity.
- [x] Fixed-count native Array: relative/constant/object offsets, merge flags,
  reference transforms, mixed stacks and density budget. Fit Length, Fit Curve
  and cap objects keep the fallback.
- [x] Array Fit Length, Poly/Bezier Fit Curve and evaluated cap meshes: current
  input geometry budget checks, transform/data snapshots, cap UVs/materials/groups,
  dependency replacement, source/self guards and cleanup. Native fitting is kept.
- [ ] Extend curve fitting beyond unmodified Poly/Bezier paths (NURBS, modified or
  animated curve data), and investigate cap node/simulation/cyclic dependencies.
- [x] Weighted Normal / Normal Edit: native custom-normal parity, vertex groups,
  face influence/sharp edges, radial/directional/parallel modes, transform-only
  target proxies and UI/save cleanup. Tested standalone and in mixed stacks.
- [x] Simple Deform: native twist/bend/taper/stretch preview with axes, limits,
  locks, weighted/inverted groups and transformed origin proxies. Preview/Apply
  parity and Undo checked; gizmos/outlines continue to edit the source cage.
- [x] Lattice preview: interpolation, mesh/cage groups, strength/inversion,
  affine cage transforms, animated shape-key snapshots, target replacement,
  Undo/Cancel/Apply and owned-data cleanup. Modified cages keep the fallback.
- [x] Armature preview: frozen evaluated poses, animated/constrained/IK bones,
  native weights/envelopes, Preserve Volume, multiple Armature blending, target
  replacement and cleanup. Segmented Bendy Bones retain the fallback.
- [ ] Investigate segmented Bendy Bone snapshots and richer rig dependencies.
- [x] Shrinkwrap preview: all four native wrap methods, snap modes, weights,
  offsets, projection/culling/auxiliary target, evaluated target meshes and
  target replacement. Own target/projection budget and source-dependency guards;
  Undo/Cancel/Apply, save/UI cleanup and native parity checked.
  Evaluated-surface placement of gizmos remains a separate workshop.
- [ ] Boolean/general Geometry Nodes: evaluate generated topology and reliable
  stage identification before enabling native preview. Keep the clean fallback.

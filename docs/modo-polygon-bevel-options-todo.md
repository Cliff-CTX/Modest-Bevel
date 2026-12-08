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

### Future workshop — bend along the bevel

- [ ] Explore bending the extrusion path through its existing segment rings, with the cap following the curved path. Reference supplied by Morris on 2026-11-15, [Twist Bevel Polygon Tool GIF](../../../TwistBevelPolygonTool.gif). The reference UI exposes Bend and Bend Direction alongside rotation, profile and segments. Exact deformation behavior needs investigation before implementation.
- [ ] Workshop separate bend angle and bend direction controls, interaction with twist and profile, and how subsequent stages follow the bent cap. Consider the ordinary stage, selected span and All Stages workflows.
- [ ] Compare suitable native Blender deformation operations with positioning the existing rings. Check neutral bend, negative angles, low segment counts, grouped and individual faces, UVs, repeat, resets and Undo. Choose shortcuts during the workshop.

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

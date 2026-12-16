# Blender line drawing research

Research date: 2026-12-09. Blender implementation references below are pinned to **v5.2.3**. Manual/API links describe the public interface; their `latest`/`current` content can change. Research only: no runtime source or installation changes.

## Findings

The existing `POLYLINE_UNIFORM_COLOR` shader already implements analytic antialiasing. A missing explicit `lineSmooth` assignment does **not** establish that smoothing is disabled: Blender initializes that built-in's cached shader with `lineSmooth = 1` on first use. Native Edit Mode edges use a different shader with analytic coverage, view-dependent depth offset, and optional sampled occlusion. Reusing the public polyline shader is appropriate; matching native depth treatment deserves investigation before replacing it.

## Manual and public API

The manual separates **Viewport Anti-Aliasing** from **Smooth Wires → Overlay** and **Smooth Wires → Edit Mode**. The latter two settings explicitly control smooth wire display. Increasing the general viewport setting is therefore not equivalent to controlling an add-on shader's smoothing. [Official viewport preferences manual](https://docs.blender.org/manual/en/latest/editors/preferences/viewport.html)

The public shader API lists `POLYLINE_UNIFORM_COLOR` with `viewportSize`, `lineWidth`, and `color`, and directs callers to `gpu.matrix` for its model-view-projection matrix. It also explicitly requires initializing shader uniforms to avoid values retained from previous executions. Its short built-in uniform list does not list `lineSmooth`; implementation verification below establishes that uniform's existence in this version. [Official GPU shader API](https://docs.blender.org/api/current/gpu.shader.html)

## Built-in polyline: verified implementation

- The shader create-info declares `lineSmooth` as a **bool push constant**, alongside `viewportSize` and `lineWidth`; `SMOOTH_WIDTH` is defined as `1.0f`. `DO_STATIC_COMPILATION()` marks compilation, and `DEFINE("UNIFORM")` chooses the uniform-color variant. Neither makes `lineSmooth` a fixed compile-time boolean. [Create-info, lines 31–58](https://github.com/blender/blender/blob/v5.2.3/source/blender/gpu/shaders/infos/gpu_shader_3D_polyline_infos.hh#L31-L58)
- Built-ins are cached. The first-access initialization branch binds each polyline variant and sets `lineSmooth` to `1`; its comment says the caller should ideally set it. The assignment occurs once, not on every draw. Explicitly assigning `True` on every tool draw therefore establishes the desired state even if another user of the cached shader changes it. This is a robustness improvement, not evidence that the present drawing lacks AA. [Built-in initialization, lines 219–236](https://github.com/blender/blender/blob/v5.2.3/source/blender/gpu/intern/gpu_shader_builtin.cc#L219-L236)
- The vertex shader transforms positions by `ModelViewProjectionMatrix`, clips endpoints against the near plane, and expands the line in screen space into two triangles. With smoothing on, the expanded width includes the additional one-pixel support. A non-perspective interpolated `smoothline` coordinate measures the cross-line position. [Polyline vertex shader](https://github.com/blender/blender/blob/v5.2.3/source/blender/gpu/shaders/gpu_shader_3D_polyline_vert.glsl), [interpolation declaration](https://github.com/blender/blender/blob/v5.2.3/source/blender/gpu/shaders/infos/gpu_shader_3D_polyline_infos.hh#L26-L30)
- Fragment alpha is multiplied by `clamp((lineWidth + 1) * 0.5 - abs(smoothline), 0, 1)` when `lineSmooth` is true. This is analytic fractional coverage and needs alpha blending to blend those edge pixels. It does not depend on MSAA or temporal convergence. [Polyline fragment shader, lines 19–23](https://github.com/blender/blender/blob/v5.2.3/source/blender/gpu/shaders/gpu_shader_3D_polyline_frag.glsl#L19-L23)
- There is **no fixed pull toward the camera** in this built-in: after projection and near-plane clipping, its line expansion modifies XY, not Z. It has no depth-bias uniform. Surface coincidence is still subject to the supplied transform and depth-test state. [Complete polyline vertex shader](https://github.com/blender/blender/blob/v5.2.3/source/blender/gpu/shaders/gpu_shader_3D_polyline_vert.glsl)

## Native Edit Mode edges: verified implementation

Native edit edges use `overlay_edit_mesh_edge`, not the public polyline shader. Its input includes position, normal, and edit flags; its resources include internal draw matrices, theme data, a depth sampler, and per-view/per-pass offsets. [Native create-info, lines 49–73 and 131–166](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/shaders/infos/overlay_edit_mode_infos.hh#L49-L166)

Native edge expansion selects a horizontal/vertical screen-space axis, adds half a pixel of support when smoothing is enabled, and interpolates `edge_coord`. The fragment shader applies `smoothstep(LINE_SMOOTH_START, LINE_SMOOTH_END, dist)` to coverage, including outer feature markings. Its `do_smooth_wire` comes from the **Edit Mode** preference. This kernel and expansion differ from the built-in polyline's perpendicular expansion and linear alpha ramp. [Edge expansion](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/shaders/overlay_edit_mesh_edge_vert.glsl#L129-L166), [native fragment shader](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/shaders/overlay_edit_mesh_frag.glsl#L14-L38), [preference and binding](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/overlay_mesh.hh#L126-L138), [binding continued](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/overlay_mesh.hh#L241-L251)

Depth handling is a separate advantage:

- The edge pass uses `LESS_EQUAL` depth testing and alpha blending, without enabling depth writes. Its common bindings pass `ndc_offset = 1.0` and a per-view `ndc_offset_factor`. [Native pass](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/overlay_mesh.hh#L226-L251), [offset constants](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/overlay_mesh.hh#L82-L88)
- The vertex path subtracts `ndc_offset_factor * ndc_offset` from clip Z. The factor derives from `GPU_polygon_offset_calc` using the view/projection, with special treatment for orthographic camera views. Feature-marked edges with nonzero outer alpha receive an additional `5e-7 * abs(w)` subtraction. Retopology has its own view-space offset conversion. These are distinct mechanisms; the small fixed subtraction is not the universal native edge bias. [Native vertex library, lines 57–60, 94–96, 142](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/shaders/overlay_edit_mesh_lib.glsl#L57-L142), [factor calculation](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/intern/draw_view.hh#L211-L222), [factor assignment](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/overlay_instance.cc#L750)
- The fragment shader compares its depth against a sampled depth texture and multiplies alpha for occluded pixels. X-ray selects the real depth texture and backwire opacity `0.5`; otherwise this binding uses a dummy depth texture. This is not simply two complementary hardware depth passes. [Occlusion and alpha](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/shaders/overlay_edit_mesh_frag.glsl#L9-L38), [texture and alpha selection](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/overlay_mesh.hh#L131-L138)

## Overlay resolve and callback participation

Blender's general overlay AA uses a **single sample per pixel**, not MSAA/TAA: wire rendering can pack direction and distance into an extra line attachment; a screen-space pass gathers neighboring line samples, evaluates coverage, and composites them according to depth. The implementation documents limitations at intersections and with initial partial visibility. [Design and pass setup](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/overlay_antialiasing.hh), [packing function](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/shaders/overlay_common_lib.glsl#L31-L48), [resolve implementation](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/shaders/overlay_antialiasing.bsl.hh)

**Native edit-mesh edges perform their own analytic AA:** their fragment shader writes zero to `line_output`, so they do not supply packed line data for that neighboring-line reconstruction. The engine still composites the overlay through its output pass. [Zero line output](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/shaders/overlay_edit_mesh_frag.glsl#L37-L38), [engine output ordering](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/overlay_instance.cc#L970-L997)

`POST_VIEW` is invoked **after** `engines_draw_scene()`. Its callback framebuffer is the viewport overlay framebuffer; the native overlay engine's AA output pass has already run. Consequently a normal Python `POST_VIEW` polyline does not enter that packed-line resolve, nor an engine's earlier temporal accumulation. Raising viewport samples does not insert the callback into those earlier passes. [Draw ordering, lines 1571–1573](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/intern/draw_context.cc#L1571-L1573), [callback framebuffer and invocation](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/intern/draw_context.cc#L1331-L1351)

## Observed tool state and proposed next steps

Read-only observation supplied by the caller on 2026-12-09: Blender PID 4068 has `viewport_aa = '8'`, `use_overlay_smooth_wire = True`, `use_edit_mode_smooth_wire = True`, and `ui_line_width = 1.0`. Repository caller inspection reports `POLYLINE_UNIFORM_COLOR`, current viewport size and line width/color assignment, `ALPHA` blending, `LESS_EQUAL` visible lines, `GREATER` hidden lines, and depth writes disabled; no explicit `lineSmooth` assignment. These observations are local evidence, separate from upstream guarantees.

Proposed changes, **not implemented or visually validated**:

1. Keep the public built-in and explicitly set `lineSmooth = True` before each draw. First compare the same geometry and width without the tool's extra cap width. This is the smallest state fix and a clearer AA comparison.
2. Investigate near-coplanar depth classification independently of edge coverage. A smoothed expanded strip can still fail a depth test along its width; AA cannot restore rejected fragments. Compare a carefully bounded view/projection depth offset with native behavior before selecting a value. Avoid describing an arbitrary large bias as a native match.
3. If the remaining issue is specifically the coverage profile or controllable bias, use a small custom shader via the public shader creation interface. Public Python can reuse the built-in shader and set uniforms/matrices; it does not expose a documented hook to submit arbitrary batches into the internal `overlay_edit_mesh_edge` pass or its resource bindings. Reproducing that internal pipeline is substantially more work than sharing its shader name. [Public creation/built-in interface](https://docs.blender.org/api/current/gpu.shader.html), [native required resources](https://github.com/blender/blender/blob/v5.2.3/source/blender/draw/engines/overlay/shaders/infos/overlay_edit_mode_infos.hh#L49-L166)

## Implemented and checked — 2026-12-09

`bevel_lines.py` retains `POLYLINE_UNIFORM_COLOR`, explicitly initializes
`lineSmooth` from Blender's Edit Mode Smooth Wires preference, and applies the
unit edit-edge projection offset through the public `gpu.matrix` stack. The
projection is restored on normal return and exceptions. Both visible and hidden
passes use the same adjusted projection; depth writes stay off. Surface shading,
geometry, colors, opacity, widths and stage styling are unchanged.

The offset follows [GPU_polygon_offset_calc](https://github.com/blender/blender/blob/v5.2.3/source/blender/gpu/intern/gpu_matrix.cc)
and the orthographic-camera exception in `draw_view.hh`, rather than the separate
fixed NDC offset used only for native outer feature markings.

`tests/check_preview_lines.py` measures the real GPU shader: the tilted-surface
fixture retained 84.4% of reference line coverage before the offset, and 100%
after it. Distant, orthographic and orthographic-camera variants also retained
100%; an unrelated front face still occluded the line. Fractional AA coverage,
hard-wire preference, color/opacity/width styling, faint hidden lines, unchanged
depth and projection restoration are checked. The stage-selection GUI regression
also passes. A disposable replay of Morris's three-stage example confirmed the
formerly faint front join remains visible. This does not claim exact parity with
all native edge markings or every grazing-angle/near-coincident occlusion case.

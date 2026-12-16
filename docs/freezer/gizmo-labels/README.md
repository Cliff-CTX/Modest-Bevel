# Shaping gizmo labels — frozen

Frozen on 2026-12-16 at Morris's request. Extra text bubbles around shaping
gizmos added clutter; the value readout already identifies the adjustment.

`bevel_gizmo_groups_with_labels.py` is a reference snapshot from immediately
before removing the per-control text labels. It contains the former `LABELS`
mapping, `_label` renderer and draw call. It is excluded from runtime packages.
The redundant group title had already been removed before this snapshot.

The shaping gizmos, their picking/dragging, active-control highlights, numeric
cursor readout and separate optional Feedback Panel remain active features.
Control label coordinates remain in the layout metadata for a future redesign.
Revisit label behavior through workshop before restoring it. Do not copy this
whole snapshot over newer runtime code.

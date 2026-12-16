# Modest Bevel

Interactive polygon, edge and vertex beveling with shared modeling gestures.

## Language

**Shaping adjustment**
A temporary change to Profile, Twist, Bend Angle, Bend Direction, Profile Bias, Segment Spacing or Center Bias. It can act on the current bevel stage, a selected span or all stages.

**Adjustment gesture**
The tap-or-hold interaction that starts, changes, confirms or resets a **shaping adjustment**. Confirming an adjustment keeps the bevel tool active.

**Active stage**
The bevel stage at the current selection cursor. A plain arrow moves the cursor and selects only that stage.

**Selection anchor**
The fixed end of a contiguous stage selection. Shift-arrow movement extends or shrinks the selection between this anchor and the **active stage**.

**Bevel session**
The live interaction from starting a bevel until applying or cancelling it. A polygon session can contain several stages.

**Numeric edit target**
The last adjusted control together with the scope it edits. Changing that scope makes the remembered target stale until a control is adjusted again.

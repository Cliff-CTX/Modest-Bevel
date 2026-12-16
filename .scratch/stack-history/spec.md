# Polygon Stack History

Status: implemented

Six saved unique recipes plus separate Current. Exact-modifier Shift + wheel
browses down toward oldest and up toward Current, without wrapping. Live
preview only, no mesh edits or Undo checkpoints while browsing. Configurable
modifier and global feature checkbox, idle viewport only.

Protect full Current while browsing. Esc restores it. Editing or applying a
historical preview saves displaced nonempty Current and adopts the recipe.
Undo edit then adoption; Undo/Redo while browsing restores Current and acts in
the same press. Geometry Undo never removes shelf entries. Session-only Python
storage, independent of files and source meshes. Duplicate recipes move to
newest and adding entry seven evicts oldest. Cancel creates no recipe.

Recall effective geometry options and exact scene-scaled distances, not global
preferences or feature switches. Historical latest stage is active; returning
Current restores its stage selection. Existing wall materials map by name,
otherwise inherit with a subtle notification; never create material slots.

Source-selection replacement and persistent favourites remain future work.

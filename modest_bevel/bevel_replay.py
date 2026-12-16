# SPDX-License-Identifier: GPL-3.0-or-later
"""One reusable snapshot before the first stage being edited."""


class ReplayPrefix:
    def __init__(self):
        self.mesh = None
        self.key = None

    def clear(self):
        if self.mesh is not None:
            self.mesh.free()
        self.mesh = self.key = None

    def copy(self, original, stages, selected, bevel):
        key = tuple(stages)
        if self.mesh is None or self.key != key:
            self.clear()
            mesh = original.copy()
            try:
                caps = selected(mesh)
                walls = set()
                for inset, shift, segments, individual, options, _ in stages:
                    walls.update(bevel(mesh, caps, inset, shift, individual, segments, options))
                mesh.faces.index_update()
                self.caps = tuple(face.index for face in caps)
                self.walls = tuple(face.index for face in walls if face.is_valid)
            except Exception:
                mesh.free()
                raise
            self.mesh, self.key = mesh, key
        mesh = self.mesh.copy()
        mesh.faces.ensure_lookup_table()
        return mesh, [mesh.faces[i] for i in self.caps], {mesh.faces[i] for i in self.walls}

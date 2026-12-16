# SPDX-License-Identifier: GPL-3.0-or-later
"""Route unrelated UI input without allowing snapshot restoration to erase edits."""
from hashlib import blake2b
from contextlib import nullcontext

import bmesh

from . import bevel_status


def gesture_key(tool):
    """The active adjustment's canonical key, excluding tap-latched controls."""
    chain = getattr(tool,'chain_gesture',None)
    if chain:
        key,adjustment = chain['key'],tool.chain_adjustment
    elif getattr(tool,'held_adjustment',None):
        key,adjustment = tool.held_adjustment[0],tool.adjustment
    elif getattr(tool,'segment_drag',None) is not None:
        return 'RIGHTMOUSE'
    elif getattr(tool,'drag',None):
        drag = tool.drag
        key = drag['key'] if isinstance(drag,dict) else 'LEFTMOUSE'
        adjustment = tool.adjustment
    else:
        return None
    return None if adjustment.key==key and adjustment.latched else key


def update_capture(tool, event, result):
    """Capture a gesture only after its initiating press was handled in the view."""
    previous = getattr(tool,'interface_drag_key',None)
    key = gesture_key(tool)
    if result & {'FINISHED','CANCELLED'} or key is None:
        tool.interface_drag_key = None
    elif event.type==previous and event.value=='RELEASE':
        tool.interface_drag_key = None
    elif event.type==key and event.value in {'PRESS','DOUBLE_CLICK'}:
        tool.interface_drag_key = key
    elif previous!=key:
        tool.interface_drag_key = None


def gesture_context(tool, context):
    # A captured drag belongs to its original view even over a different editor.
    if getattr(tool,'interface_drag_key',None):
        return context.temp_override(window=tool.window,area=tool.area,region=tool.region)
    return nullcontext()


def outside_viewport(tool, context, event):
    if context.window != tool.window:
        return True
    region = tool.region
    return not (region.x <= event.mouse_x < region.x + region.width and
                region.y <= event.mouse_y < region.y + region.height)


def mesh_signature(mesh):
    """Check editable geometry and BMesh data only at a UI boundary, never per drag."""
    if not mesh.is_editmode:
        return None
    bm = bmesh.from_edit_mesh(mesh)
    digest = blake2b(digest_size=16)

    def add(value):
        digest.update(repr(value).encode('utf8'))
        digest.update(b'\0')

    def layer_value(value):
        if hasattr(value, 'uv'):
            return (tuple(value.uv), *(getattr(value, name, False)
                                      for name in ('select', 'select_edge', 'pin_uv')))
        if hasattr(value, 'items'):
            return tuple(sorted(value.items()))
        if hasattr(value, 'radius'):
            return (tuple(value.radius), getattr(value, 'use_root', False),
                    getattr(value, 'use_loose', False))
        if isinstance(value, (bytes, int, float, str)):
            return value
        return tuple(value)

    def custom_data(collection):
        layers = []
        for kind in dir(collection.layers):
            if kind.startswith('_'):
                continue
            access = getattr(collection.layers, kind)
            if hasattr(access, 'keys'):
                layers.extend((kind, name, access[name]) for name in sorted(access.keys()))
        add([(kind, name) for kind, name, _ in layers])
        return [layer for _, _, layer in layers]

    vertices = {v: i for i, v in enumerate(bm.verts)}
    edges = {e: i for i, e in enumerate(bm.edges)}
    faces = {f: i for i, f in enumerate(bm.faces)}
    add((len(vertices), len(edges), len(faces)))
    for kind, collection in (('VERT', bm.verts), ('EDGE', bm.edges), ('FACE', bm.faces)):
        layers = custom_data(collection)
        for elem in collection:
            add((elem.select, elem.hide))
            if kind == 'VERT':
                add(tuple(elem.co))
            elif kind == 'EDGE':
                add((tuple(vertices[v] for v in elem.verts), elem.seam, elem.smooth))
            else:
                add((tuple(vertices[v] for v in elem.verts), elem.material_index, elem.smooth))
            for layer in layers:
                add(layer_value(elem[layer]))
    layers = custom_data(bm.loops)
    for face in bm.faces:
        for loop in face.loops:
            for layer in layers:
                add(layer_value(loop[layer]))
    add(tuple(('V', vertices[e]) if isinstance(e, bmesh.types.BMVert) else
              ('E', edges[e]) if isinstance(e, bmesh.types.BMEdge) else ('F', faces[e])
              for e in bm.select_history))
    add(faces.get(bm.faces.active))
    add(tuple(sorted(bm.select_mode)))
    return digest.digest()


def source_signature(tool):
    try:
        return tuple((mesh.as_pointer(), mesh_signature(mesh)) for mesh in tool.owned_meshes())
    except (ReferenceError, RuntimeError):
        return None


def route_interface(tool, context, event):
    # Timers belong to the tool, even while the cursor is over another editor.
    # Its own popup already has a higher-priority Blender UI handler.
    if tool.popup_open:
        bevel_status.clear(tool)
        return None
    if event.type.startswith('TIMER'):
        return None
    # Keep an actual held gesture alive across neighboring editors. Consume its
    # release as well; only subsequent idle input belongs to the other editor.
    # Never retain capture after focus moves to another window/application.
    captured = getattr(tool,'interface_drag_key',None)
    if (captured and gesture_key(tool)==captured and context.window==tool.window
            and event.type!='WINDOW_DEACTIVATE'):
        return None
    outside = event.type == 'WINDOW_DEACTIVATE' or outside_viewport(tool, context, event)
    if not outside:
        if getattr(tool, 'interface_paused', False):
            current = source_signature(tool)
            if current is None or current != tool.interface_guard:
                return tool.finish_external_edit()
            if hasattr(tool,'resume_preview'):
                with context.temp_override(window=tool.window,area=tool.area,region=tool.region):
                    tool.resume_preview(context)
        tool.interface_paused = False
        return None
    bevel_status.clear(tool)
    if not getattr(tool, 'interface_paused', False):
        # End the gesture at its current value before allowing another editor
        # to receive releases, keys or text input. Keep the bevel itself live.
        with context.temp_override(window=tool.window, area=tool.area, region=tool.region):
            tool.pause_interaction(context)
        tool.interface_guard = source_signature(tool)
        tool.interface_paused = True
        tool.interface_drag_key = None
    bevel_status.clear(tool)
    return {'PASS_THROUGH'}

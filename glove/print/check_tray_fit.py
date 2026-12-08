#!/usr/bin/env python3
"""Check both PCB orientations and JST/USB insertion paths against the printable lower tray.

    uv run --no-project --with trimesh --with scipy --with rtree --with python-fcl \
        python glove/print/check_tray_fit.py

This checks CAD fit, not printer tolerances or an arbitrary aftermarket plug.
"""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import trimesh

from make_plates import DEFAULT_URDF, URDF
from sync_print_assets import GLOVE, TAG, Y_UP, decode


@lru_cache
def load_mesh(path):
    return trimesh.load_mesh(path)


def plug_corridor(port):
    # Swept bounding box of the guide's JST plug (including its latch) along
    # the final 18 mm approach. Axis 1 of the port frame points into the socket.
    travel = 0.018
    box = trimesh.creation.box(extents=[0.00405, 0.0034 + travel, 0.002])
    pose = np.eye(4)
    pose[:3, :3] = port["frame"]
    pose[:3, 3] = np.array(port["center"]) + np.array(port["out"]) * travel / 2
    return box.apply_transform(pose)


def main():
    model = URDF(DEFAULT_URDF)
    poses = model.fk({})

    def posed(link, visual):
        mesh = load_mesh(visual.mesh).copy()
        return mesh.apply_transform(Y_UP @ poses[link] @ visual.T_local @ np.diag([*visual.scale, 1]))

    tray = posed("bottom_base", model.visuals["bottom_base"][0])
    if not tray.is_volume or len(tray.split(only_watertight=False)) != 1:
        raise ValueError("The tray is not one closed, outward-oriented solid")
    collision = trimesh.collision.CollisionManager()
    collision.add_object("tray", tray)

    board_id = "desk_display_pcb__1_"
    board_visual, = model.visuals[board_id]
    normal = (Y_UP @ poses[board_id] @ board_visual.T_local)[:3, 2]
    depth = posed(board_id, board_visual).vertices @ normal
    # Cancel the common X mirror of the right-hand tray and PCB. Only the
    # reflection through the substrate midplane remains in this reference frame.
    flip = np.eye(4)
    flip[:3, :3] -= 2 * np.outer(normal, normal)
    flip[:3, 3] = normal * (depth.min() + depth.max())
    assets = (GLOVE / "assembly.html").read_text().split(TAG, 1)[1].split("</script>", 1)[0]
    ports = json.loads(decode(json.loads(assets)["files"]["wiring.json"]))["ports"]
    population = [(Path(v.mesh).name, posed(model.root, v)) for v in model.visuals[model.root]]
    solids = population + [(p["id"], plug_corridor(p)) for p in ports]
    # The USB shell opens on local +Z; unlike its full bounding box, the
    # front lip excludes solder tails. Keep that opening clear out of the bay.
    usb, = [v for v in model.visuals[model.root] if Path(v.mesh).name == "USB_Connector_Type_C_female_16.stl"]
    vertices = load_mesh(usb.mesh).vertices
    lip = vertices[vertices[:, 2] > vertices[:, 2].max() - 0.00005]
    lo, hi = lip.min(axis=0), lip.max(axis=0)
    lo[2] = hi[2]
    hi[2] += 0.018
    approach = trimesh.creation.box(extents=hi - lo)
    approach.apply_translation((lo + hi) / 2)
    solids.append(("USB-C entry", approach.apply_transform(Y_UP @ poses[model.root] @ usb.T_local)))

    failed = False
    for hand, transform in [("left", np.eye(4)), ("right", flip)]:
        clashes = set()
        probes, names = [], []
        gap = float("inf")
        for name, solid in solids:
            mesh = solid.copy().apply_transform(transform)
            if collision.in_collision_single(mesh):
                clashes.add(name)
            gap = min(gap, collision.min_distance_single(mesh))
            # A socket can be entirely inside the tray without its surfaces
            # crossing. Test one vertex of every connected shell as well.
            for shell in mesh.split(only_watertight=False):
                names.append(name)
                probes.append(shell.vertices[0])
        clashes.update(np.array(names)[tray.contains(np.array(probes))])
        if clashes:
            print(f"{hand} tray interference: {', '.join(sorted(clashes))}")
            failed = True
        else:
            print(f"{hand}: {len(population)} component meshes, USB-C entry and {len(ports)} JST insertion paths "
                  f"clear the tray (minimum gap {gap * 1000:.2f} mm).")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

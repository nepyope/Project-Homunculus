#!/usr/bin/env python3
"""Check PCB fit and the guide's JST insertion paths against the tray and installed hardware.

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


def plug_body(port):
    # Bounding box of the guide's JST plug including the latch ears.
    box = trimesh.creation.box(extents=[0.00405, 0.0034, 0.002])
    pose = np.eye(4)
    pose[:3, :3] = port["frame"]
    pose[:3, 3] = port["center"]
    return box.apply_transform(pose)


def sweep(mesh, start, end):
    return trimesh.convex.convex_hull(np.vstack([mesh.vertices + start, mesh.vertices + end]))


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
    files = json.loads(assets)["files"]
    wiring = json.loads(decode(files["wiring.json"]))
    steps = json.loads(decode(files["steps.json"]))["steps"]
    ports = {p["id"]: p for p in wiring["ports"]}
    station_ports = {s["plug"]: s["port"] for s in wiring["stations"] if s["id"] != "bench"}
    operations = [s for s in steps if s.get("mode") in ("preconnect", "cable-connect")]
    if sorted(station_ports[s["motions"][0]["id"]] for s in operations) != sorted(ports):
        raise ValueError("There must be exactly one insertion per socket")
    hardware = {link: trimesh.util.concatenate([posed(link, v) for v in visuals])
                for link, visuals in model.visuals.items()
                if visuals and link not in ("bottom_base", model.root, board_id)}
    complete = trimesh.collision.CollisionManager()
    for link, mesh in hardware.items():
        complete.add_object(link, mesh)
    population = [(Path(v.mesh).name, posed(model.root, v)) for v in model.visuals[model.root]]
    solids = population.copy()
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
        tests = [(name, solid.copy().apply_transform(transform)) for name, solid in solids]
        pcb = trimesh.collision.CollisionManager()
        pcb.add_object(board_id, posed(board_id, board_visual).apply_transform(transform))
        for j, (_, mesh) in enumerate(population):
            pcb.add_object(f"component {j}", mesh.copy().apply_transform(transform))
        for step in operations:
            motion, = step["motions"]
            port = ports[station_ports[motion["id"]]]
            plug = plug_body(port).apply_transform(transform)
            # Use the guide's actual staging offsets. Flipping the board moves
            # the socket, not gravity or the world-fixed start below the rail.
            rot = transform[:3, :3]
            start = np.array(motion["from"])
            via = motion.get("via")
            points = [rot @ start]
            if via is not None:
                via = np.array(via)
                shift = plug.centroid - np.array(port["center"])
                points = [rot @ via + start - via if step["mode"] == "preconnect" else start - shift, rot @ via]
            points.append(rot @ motion["to"])
            installed = trimesh.collision.CollisionManager()
            for link, offset in step["before"].items():
                if link in hardware:
                    placement = np.eye(4)
                    placement[:3, 3] = offset
                    installed.add_object(link, hardware[link], placement)
            for i, (start, end) in enumerate(zip(points, points[1:])):
                corridor = sweep(plug, start, end)
                tests.append((f"{port['id']} leg {i + 1}", corridor))
                if i == 0 and step["mode"] == "preconnect" and pcb.in_collision_single(corridor):
                    clashes.add(f"{port['id']} drop vs populated PCB")
                hit, blockers = installed.in_collision_single(corridor, return_names=True)
                if hit:
                    clashes.update(f"{port['id']} path vs {name}" for name in blockers)
            hit, blockers = complete.in_collision_single(plug, return_names=True)
            if hit:
                clashes.update(f"{port['id']} seated vs {name}" for name in blockers)
        for name, mesh in tests:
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
            print(f"{hand} assembly interference: {', '.join(sorted(clashes))}")
            failed = True
        else:
            print(f"{hand}: {len(population)} PCB component meshes, USB-C entry and {len(ports)} JST paths "
                  f"clear the tray (minimum {gap * 1000:.2f} mm). Plug motions clear installed hardware.")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

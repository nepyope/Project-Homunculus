#!/usr/bin/env python3
"""Rebuild the print plates, replacement trays and the guide's printed parts from the glove URDF.

Run with --check to detect stale artifacts without writing anything. Like
make_plates.py, this needs only numpy and scipy. All paths are relative to the
repository, not to the current working directory.
"""
import argparse
import base64
import gzip
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from make_plates import DEFAULT_URDF, URDF, load_stl

HERE = Path(__file__).resolve().parent
GLOVE = HERE.parent
TAG = '<script id="embedded-assets" type="application/json">'
# URDF Z-up -> tutorial Y-up. Insertion paths, cable routing and magnets are
# authored in this fixed frame, so do not silently re-pose a changed joint.
Y_UP = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1]])


def decode(payload):
    return gzip.decompress(base64.b64decode(payload))


def put(files, key, content):
    if key not in files or decode(files[key]) != content:
        files[key] = base64.b64encode(gzip.compress(content, mtime=0)).decode("ascii")


def tutorial(source):
    before, assets = source.split(TAG)
    packed, after = assets.split("</script>", 1)
    bundle = json.loads(packed)
    files = bundle["files"]
    model = json.loads(decode(files["model.json"]))
    urdf = URDF(DEFAULT_URDF)
    if urdf.missing:
        raise ValueError(f"Missing URDF assets: {urdf.missing}")
    poses = urdf.fk({})
    actors = {a["id"]: a for a in model["actors"]}
    if actors.keys() != {link for link, visuals in urdf.visuals.items() if visuals}:
        raise ValueError("CAD links have changed; reconcile the tutorial steps with the URDF.")
    for link, actor in actors.items():
        bounds = []
        for geom, visual in zip(actor["geoms"], urdf.visuals[link], strict=True):
            path = Path(visual.mesh)
            pose = Y_UP @ poses[link] @ visual.T_local @ np.diag([*visual.scale, 1])
            if not np.allclose(pose, np.reshape(geom["matrix"], (4, 4), order="F"), rtol=0, atol=1e-7):
                raise ValueError(f"{link}: URDF pose changed; check the tutorial assembly paths.")
            if actor["kind"] != "printed":
                # The guide deduplicates identical electronic/hardware meshes;
                # their asset keys need not match the URDF filenames.
                if path.read_bytes() != decode(files[geom["mesh"]]):
                    raise ValueError(f"{link}: non-printed geometry changed; update the tutorial model.")
                continue
            key = "source/combined/" + path.relative_to(GLOVE).as_posix()
            geom["mesh"] = key
            put(files, key, path.read_bytes())
            vertices = load_stl(path).reshape(-1, 3) @ pose[:3, :3].T + pose[:3, 3]
            bounds.append([vertices.min(axis=0), vertices.max(axis=0)])
        if bounds:
            box = np.array([np.min(np.array(bounds)[:, 0], axis=0), np.max(np.array(bounds)[:, 1], axis=0)])
            actor["bounds"] = box.round(10).tolist()
            actor["center"] = box.mean(axis=0).round(10).tolist()
    model["source_sha256"] = hashlib.sha256(Path(DEFAULT_URDF).read_bytes()).hexdigest()
    put(files, "model.json", json.dumps(model, separators=(",", ":")).encode())
    return before + TAG + json.dumps(bundle, separators=(",", ":")) + "</script>" + after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report stale files without replacing them")
    args = parser.parse_args()
    guide = GLOVE / "assembly.html"
    with tempfile.TemporaryDirectory() as tmp:
        outputs = {guide: tutorial(guide.read_text(encoding="utf-8")).encode()}
        subprocess.run([sys.executable, HERE / "make_plates.py", "--out", tmp], check=True)
        for name in ("left_hand.stl", "right_hand.stl", "left_lower_tray.stl", "right_lower_tray.stl"):
            outputs[HERE / name] = (Path(tmp) / name).read_bytes()
        stale = [p for p, content in outputs.items() if not p.exists() or p.read_bytes() != content]
        for path in stale:
            print(("Stale: " if args.check else "Updating: ") + str(path.relative_to(GLOVE)))
            if not args.check:
                # Stage on the same filesystem so interruption cannot truncate a plate or guide.
                with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                    f.write(outputs[path])
                staged = Path(f.name)
                staged.chmod(0o644)
                staged.replace(path)
        if not stale:
            print("Both plates, both replacement trays and the tutorial's printed parts match the URDF.")
        return int(args.check and bool(stale))


if __name__ == "__main__":
    raise SystemExit(main())

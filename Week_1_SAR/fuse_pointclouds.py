#!/usr/bin/env python3
"""
Merge lidar and sonar point clouds into a single LAS file with a 'sensor' label
(0 = lidar, 1 = sonar) for combined AI / anomaly-detection training.

Usage:
  python fuse_pointclouds.py [scene_id ...]   # fuse given scene(s)
  python fuse_pointclouds.py --all            # fuse all scene_*_sonar.las in output/

Output: scene_<id>_combined.las in output/ (same dir as inputs).
"""

import argparse
import numpy as np
import re
import sys
from pathlib import Path

try:
    import laspy
except ImportError:
    print("fuse_pointclouds.py requires laspy. Install with: pip install laspy")
    sys.exit(1)

DIR = Path(__file__).resolve().parent
OUTPUT_DIR = DIR / "output"
SENSOR_LIDAR = 0
SENSOR_SONAR = 1


def _resolve_scan_file(scene_id: str, sensor_name: str):
    """Resolve canonical or frame-suffixed LAS filename for a sensor."""
    exact = OUTPUT_DIR / ("scene_%s_%s.las" % (scene_id, sensor_name))
    if exact.exists():
        return exact
    pattern = "scene_%s_%s*.las" % (scene_id, sensor_name)
    candidates = [p for p in OUTPUT_DIR.glob(pattern) if "_noise" not in p.name and "_parts" not in p.name and "_combined" not in p.name]
    if not candidates:
        return None
    candidates = sorted(candidates, key=lambda p: (len(p.name), p.name))
    return candidates[0]


def _discover_scene_ids():
    scene_ids = set()
    pattern = re.compile(r"^scene_(.+)_sonar.*\.las$")
    for p in OUTPUT_DIR.glob("scene_*_sonar*.las"):
        if "_noise" in p.name or "_parts" in p.name or "_combined" in p.name:
            continue
        match = pattern.match(p.name)
        if match:
            scene_ids.add(match.group(1))
    return sorted(scene_ids, key=lambda x: int(x) if x.isdigit() else x)


def fuse_one(scene_id: str) -> bool:
    lidar_path = _resolve_scan_file(scene_id, "lidar")
    sonar_path = _resolve_scan_file(scene_id, "sonar")
    out_path = OUTPUT_DIR / ("scene_%s_combined.las" % scene_id)

    if lidar_path is None:
        print("Missing lidar file matching: scene_%s_lidar*.las" % scene_id)
        return False
    if sonar_path is None:
        print("Missing sonar file matching: scene_%s_sonar*.las" % scene_id)
        return False

    lidar = laspy.read(lidar_path)
    sonar = laspy.read(sonar_path)

    n_l = len(lidar.x)
    n_s = len(sonar.x)

    # New file with same point format as lidar, plus extra dimension "sensor"
    out = laspy.LasData(lidar.header)
    out.add_extra_dim(laspy.ExtraBytesParams(name="sensor", type=np.uint8, description="0=lidar 1=sonar"))

    out.x = np.concatenate([lidar.x, sonar.x])
    out.y = np.concatenate([lidar.y, sonar.y])
    out.z = np.concatenate([lidar.z, sonar.z])
    out.intensity = np.concatenate([lidar.intensity, sonar.intensity])
    out.pt_src_id = np.concatenate([lidar.pt_src_id, sonar.pt_src_id])
    out.red = np.concatenate([lidar.red, sonar.red])
    out.green = np.concatenate([lidar.green, sonar.green])
    out.blue = np.concatenate([lidar.blue, sonar.blue])
    out.sensor = np.concatenate([
        np.full(n_l, SENSOR_LIDAR, dtype=np.uint8),
        np.full(n_s, SENSOR_SONAR, dtype=np.uint8),
    ])

    out.write(out_path)
    print("Wrote %s (%d lidar + %d sonar points)" % (out_path, n_l, n_s))
    return True


def main():
    global OUTPUT_DIR
    ap = argparse.ArgumentParser(description="Merge lidar and sonar LAS into combined point cloud with sensor label.")
    ap.add_argument("scene_ids", nargs="*", help="Scene ID(s) to fuse (e.g. 0 1 2)")
    ap.add_argument("--all", action="store_true", help="Fuse all scenes that have both _lidar.las and _sonar.las in output/")
    ap.add_argument("--output-dir", type=Path, default=OUTPUT_DIR, help="Directory containing *_sonar.las and *_lidar.las")
    args = ap.parse_args()

    OUTPUT_DIR = Path(args.output_dir)

    if args.all:
        scene_ids = _discover_scene_ids()
    else:
        scene_ids = args.scene_ids

    if not scene_ids:
        print("No scenes to fuse. Pass scene IDs (e.g. 0 1) or --all.")
        sys.exit(1)

    ok = 0
    for sid in scene_ids:
        if fuse_one(sid):
            ok += 1
    print("Fused %d / %d scenes." % (ok, len(scene_ids)))
    sys.exit(0 if ok == len(scene_ids) else 1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Batch runner for search-and-rescue training data generation.

Launches Blender in the background multiple times. Each run generates one
scene (water + half-submerged person), runs both sonar and lidar scanners,
exports scene_<id>_sonar.* and scene_<id>_lidar.*, then fuses them into
scene_<id>_combined.las (with sensor label 0=lidar, 1=sonar) for AI training.

Usage:
  python generate_search_rescue.py [--count N] [--blender PATH] [--no-fuse]

Requires:
  - Blender on PATH (or pass --blender)
  - range_scanner add-on installed and enabled in that Blender
  - laspy (for fusion): pip install laspy
"""

import subprocess
import os
import sys
import argparse
import json
import shutil
import random
from datetime import datetime
from pathlib import Path
from os.path import dirname, abspath, join

DIR = dirname(abspath(__file__))
DEFAULT_BLUEPRINT = join(DIR, "blueprint.blend")
SCRIPT = join(DIR, "search_rescue_scene.py")
FUSE_SCRIPT = join(DIR, "fuse_pointclouds.py")


def run_blender_scene(scene_id, session_id, anomaly_label, anomaly_probability, lidar_only, blender_cmd="blender", blueprint_path=None):
    env = os.environ.copy()
    env["SCENE_ID"] = str(scene_id)
    env["SCENE_GEN_DIR"] = DIR
    env["SAR_SESSION_ID"] = session_id
    env["ANOMALY_LABEL"] = str(int(anomaly_label))
    env["ANOMALY_PROBABILITY"] = str(float(anomaly_probability))
    env["LIDAR_ONLY"] = "1" if lidar_only else "0"
    if blueprint_path and Path(blueprint_path).exists():
        cmd = [blender_cmd, blueprint_path, "--background", "--python", SCRIPT]
    else:
        cmd = [blender_cmd, "--background", "--python", SCRIPT]
    try:
        out = subprocess.run(
            cmd,
            cwd=DIR,
            env=env,
            capture_output=False,
            text=True,
        )
        return out.returncode == 0
    except FileNotFoundError:
        print("Blender not found. Use --blender /path/to/blender or add it to PATH.")
        return False


def _pick_main_scan_file(scene_id, sensor_name, ext, output_dir):
    """Pick best matching scan file, ignoring noise/parts variants."""
    output_dir = Path(output_dir)
    pattern = "scene_%s_%s*.%s" % (scene_id, sensor_name, ext)
    candidates = [p for p in output_dir.glob(pattern) if "_noise" not in p.name and "_parts" not in p.name and "_combined" not in p.name]
    if not candidates:
        return None
    preferred = output_dir / ("scene_%s_%s.%s" % (scene_id, sensor_name, ext))
    if preferred.exists():
        return preferred
    # Prefer deterministic shortest name (e.g. frame_1 over long suffixes)
    candidates = sorted(candidates, key=lambda p: (len(p.name), p.name))
    return candidates[0]


def normalize_output_filenames(scene_id, output_dir):
    """Create canonical filenames scene_<id>_{lidar|sonar}.{las|ply} for downstream tooling."""
    output_dir = Path(output_dir)
    normalized = []
    for sensor_name in ("lidar", "sonar"):
        for ext in ("las", "ply"):
            src = _pick_main_scan_file(scene_id, sensor_name, ext, output_dir)
            if src is None:
                continue
            dst = output_dir / ("scene_%s_%s.%s" % (scene_id, sensor_name, ext))
            if src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
            normalized.append(str(dst))
    return normalized


def run_fuse(scene_id, output_dir):
    """Run fuse_pointclouds.py for one scene. Returns True on success."""
    if not Path(FUSE_SCRIPT).exists():
        return False
    try:
        r = subprocess.run(
            [sys.executable, FUSE_SCRIPT, str(scene_id), "--output-dir", str(output_dir)],
            cwd=DIR,
            capture_output=True,
            text=True,
        )
        if r.returncode != 0 and r.stderr:
            print("Fusion warning: %s" % r.stderr.strip())
        return r.returncode == 0
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser(description="Generate search-rescue training scenes and point clouds.")
    ap.add_argument("--count", "-n", type=int, default=5, help="Number of scenes to generate (default: 5)")
    ap.add_argument("--blender", "-b", type=str, default="blender", help="Blender executable path (default: blender)")
    ap.add_argument("--blueprint", "-p", type=str, default=None, help="Path to .blend file to open (default: blueprint.blend in this dir)")
    ap.add_argument("--no-fuse", action="store_true", help="Skip fusing lidar+sonar into combined LAS after each scene")
    ap.add_argument("--anomaly-probability", type=float, default=0.5, help="Target anomaly probability in [0,1].")
    ap.add_argument("--exact-balance", action="store_true", help="Use exact class count based on anomaly probability.")
    ap.add_argument("--lidar-only", action="store_true", help="Run lidar scan only (skip sonar).")
    args = ap.parse_args()

    if not Path(SCRIPT).exists():
        print("Script not found: %s" % SCRIPT)
        sys.exit(1)

    blueprint = args.blueprint or DEFAULT_BLUEPRINT
    if not Path(blueprint).exists():
        print("Blueprint not found: %s (will run Blender with default scene)" % blueprint)

    session_id = os.environ.get("SAR_SESSION_ID", datetime.now().strftime("session_%Y%m%d_%H%M%S"))
    session_root = Path(DIR) / "runs" / session_id
    output_dir = session_root / "output"
    generated_dir = session_root / "generated"
    output_dir.mkdir(parents=True, exist_ok=True)
    generated_dir.mkdir(parents=True, exist_ok=True)
    anomaly_probability = max(0.0, min(1.0, args.anomaly_probability))
    if args.exact_balance:
        num_anomaly = int(round(args.count * anomaly_probability))
        labels = [1] * num_anomaly + [0] * (args.count - num_anomaly)
        random.Random(42).shuffle(labels)
    else:
        rng = random.Random(42)
        labels = [1 if rng.random() < anomaly_probability else 0 for _ in range(args.count)]

    with open(session_root / "session_info.json", "w") as f:
        json.dump({
            "session_id": session_id,
            "created_at": datetime.now().isoformat(),
            "count": args.count,
            "anomaly_probability": anomaly_probability,
            "exact_balance": args.exact_balance,
            "planned_anomaly_count": int(sum(labels)),
            "planned_normal_count": int(len(labels) - sum(labels)),
            "lidar_only": args.lidar_only,
            "blender": args.blender,
            "blueprint": blueprint if Path(blueprint).exists() else None,
        }, f, indent=2)

    mode_text = "lidar-only" if args.lidar_only else "lidar + sonar"
    print("Generating %d search-rescue scene(s) (%s) with point clouds..." % (args.count, mode_text))
    print("Session: %s" % session_id)
    print("Output: %s" % output_dir)
    print("Generated scenes: %s" % generated_dir)
    print("Blender: %s" % args.blender)
    print("Planned class mix: %d anomalous / %d normal" % (sum(labels), len(labels) - sum(labels)))
    if Path(blueprint).exists():
        print("Blueprint: %s" % blueprint)

    ok_count = 0
    for i in range(args.count):
        anomaly_label = labels[i]
        print("\n--- Scene %d / %d (label_anomaly=%d) ---" % (i + 1, args.count, anomaly_label))
        if run_blender_scene(
            i,
            session_id,
            anomaly_label=anomaly_label,
            anomaly_probability=anomaly_probability,
            lidar_only=args.lidar_only,
            blender_cmd=args.blender,
            blueprint_path=blueprint,
        ):
            ok_count += 1
            normalized = normalize_output_filenames(i, output_dir)
            if normalized:
                print("Normalized files: %s" % ", ".join(normalized))
            if not args.no_fuse and not args.lidar_only and run_fuse(i, output_dir):
                print("Fused scene_%s -> scene_%s_combined.las" % (i, i))
            elif not args.no_fuse and not args.lidar_only:
                print("Fusion skipped or failed for scene %d (run fuse_pointclouds.py %d manually if needed)" % (i, i))
        else:
            print("Scene %d failed." % i)

    print("\nDone: %d / %d scenes succeeded." % (ok_count, args.count))
    sys.exit(0 if ok_count == args.count else 1)


if __name__ == "__main__":
    main()

# Week 1: Search-and-Rescue (SAR) training data

This folder implements a **lidar + sonar combined workflow**: synthetic search-and-rescue scenes (water body + half-submerged person) are scanned with **both** a sonar (below water) and a lidar (above water). The two point clouds are merged into a single **combined** point cloud with a `sensor` label (0 = lidar, 1 = sonar) for AI anomaly-detection training. Everything runs from the command line; no manual work in Blender is required.

## Contents

- **`search_rescue_scene.py`** — Blender script: builds **descriptive, randomized** scenes (water, person, debris, optional shore), two sensors (sonar below water, lidar above), runs both scanners, and exports point clouds plus **metadata** (`scene_<id>_meta.json`, `scene_<id>_description.txt`) per scene.
- **`generate_search_rescue.py`** — Runner: launches Blender in the background for each scene, then runs **`fuse_pointclouds.py`** to produce `scene_<id>_combined.las`.
- **`fuse_pointclouds.py`** — Merges `scene_<id>_lidar.las` and `scene_<id>_sonar.las` into one LAS file with an extra dimension **`sensor`** (0 = lidar, 1 = sonar). Use this for combined lidar+sonar training.

## Requirements

- **Blender** (on PATH or via `--blender`)
- **range_scanner** add-on installed and enabled in that Blender instance (see the main repo README).
- **laspy** (for fusion): `pip install laspy`

## Usage

From this folder (`Week_1_SAR`):

```bash
python generate_search_rescue.py --count 10
```

Each run generates one scene, runs sonar + lidar, exports separate clouds, then fuses them into `scene_<id>_combined.las`.  
Runs are isolated in a timestamped session folder under `runs/` so you can clearly see what was produced in this session vs earlier runs.

To skip fusion (e.g. if you only want separate lidar/sonar files):

```bash
python generate_search_rescue.py --count 10 --no-fuse
```

For a balanced lidar-only dataset (example: 50 samples, exactly 25 anomalous / 25 normal):

```bash
python generate_search_rescue.py --count 50 --lidar-only --anomaly-probability 0.5 --exact-balance --no-fuse --blender "/Applications/Blender.app/Contents/MacOS/Blender"
```

To fuse existing lidar/sonar files without re-running Blender:

```bash
python fuse_pointclouds.py 0 1 2 --output-dir runs/<session_id>/output
python fuse_pointclouds.py --all --output-dir runs/<session_id>/output
```

- **`--count N`** — Number of scenes to generate (default: 5).
- **`--blender PATH`** — Path to Blender executable if not on PATH.
- **`--blueprint PATH`** — Optional `.blend` file to open; if omitted or missing, Blender runs with the default scene.
- **`--anomaly-probability P`** — Target anomaly probability in `[0,1]` (default: `0.5`).
- **`--exact-balance`** — Enforce exact class counts based on `--count * --anomaly-probability`.
- **`--lidar-only`** — Skip sonar generation (useful when building PointNet lidar training sets).

## Output

- **`runs/<session_id>/output/`**
  - `scene_<id>_sonar.las`, `scene_<id>_sonar.ply` — Canonical sonar point cloud names (normalized by the runner).
  - `scene_<id>_lidar.las`, `scene_<id>_lidar.ply` — Canonical lidar point cloud names (normalized by the runner).
  - **`scene_<id>_combined.las`** — Merged point cloud with **`sensor`** dimension (0 = lidar, 1 = sonar). Use this for AI training (anomaly detection on combined modality).
  - **`scene_<id>_meta.json`** — Per-scene parameters (water_size, person_submersion_above, num_debris, has_shore, camera distances, etc.).
  - **`scene_<id>_description.txt`** — One-line human-readable description of the environment.
- **`runs/<session_id>/generated/`** — Blender scenes: `scene_0.blend`, `scene_1.blend`, etc.
- **`runs/<session_id>/session_info.json`** — Session-level metadata (timestamp, count, blender path, blueprint used).

Note: the scanner add-on may also emit raw frame-suffixed files (for example `scene_0_lidar_frames_1_to_1.las`).  
The runner keeps those and additionally creates canonical names (`scene_<id>_lidar.*`, `scene_<id>_sonar.*`) to make fusion and downstream training consistent.

Points are labeled by category (`water`, `person`, `debris`, `terrain` for shore) in all exports; the combined file adds the sensor source so the model can use both modalities.

## Descriptive environments

Each scene is **randomized** (seeded by `SCENE_ID` or `RANDOM_SEED`) for variety:

- **Water** — Size and color vary within configurable bounds.
- **Person** — Position (XY), size, and **submersion** (fraction above water) vary; slight rotation.
- **Debris** — 0–4 small cubes/spheres (category `debris`) at random positions for context.
- **Shore** — Optional rock/cluster (category `terrain`) on one side.
- **Seabed** — Always adds underwater terrain so sonar has guaranteed geometry to hit.
- **Cameras** — Sonar depth and lidar height vary so viewing geometry changes across scenes.

The script is **robust**: safe handling of missing add-on or `scene.custom`, validation of camera objects before scanning, and metadata written even if one scan fails. The blend file is saved whenever at least one scan succeeds.

## Customization

Edit the config constants at the top of `search_rescue_scene.py`: `WATER_SIZE_MIN/MAX`, `PERSON_RADIUS_MIN/MAX`, `SUBMERSION_ABOVE_MIN/MAX`, `NUM_DEBRIS_MIN/MAX`, `SHORE_PROBABILITY`, camera bounds, etc. Set `RANDOM_SEED` in the environment for a fixed seed across runs.

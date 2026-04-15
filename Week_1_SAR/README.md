# LiDAR Dataset Generation (Quick Start)

Generate synthetic LiDAR point clouds for training from randomized search-and-rescue scenes.

## Requirements

- Blender installed
- `range_scanner` add-on installed/enabled in Blender
- Run commands from `Week_1_SAR`

## Generate 50 LiDAR samples (balanced anomaly/non-anomaly)

```bash
cd /Users/akhilbhale/Downloads/blainder-range-scanner-main/Week_1_SAR
python generate_search_rescue.py --count 50 --lidar-only --anomaly-probability 0.5 --exact-balance --no-fuse --blender "/Applications/Blender.app/Contents/MacOS/Blender"
```

This creates:
- 25 anomalous scenes (person present)
- 25 normal scenes (no person)

## Key options

- `--count N` number of samples
- `--lidar-only` skip sonar
- `--anomaly-probability P` target anomaly proportion (`0.0` to `1.0`)
- `--exact-balance` enforce exact class counts from `count * probability`
- `--blender PATH` Blender executable path

## Output locations

Each run is stored in a session folder:

- `runs/<session_id>/output/` → `.las`, `.ply`, metadata files
- `runs/<session_id>/generated/` → generated `.blend` scenes
- `runs/<session_id>/session_info.json` → run summary

Canonical LiDAR files are named:
- `scene_<id>_lidar.las`
- `scene_<id>_lidar.ply`

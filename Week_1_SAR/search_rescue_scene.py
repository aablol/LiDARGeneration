#!/usr/bin/env python3
"""
Search-and-rescue scene generator for blainder-range-scanner.
Builds descriptive, randomized environments (water, person, debris, optional shore),
runs sonar + lidar, exports point clouds and a short metadata description per scene.

Set SCENE_ID (and optionally RANDOM_SEED) in the environment for reproducibility.
"""

import bpy
import os
import sys
import random
import json
from pathlib import Path

# -----------------------------------------------------------------------------
# Config (overridable by env; defaults used for randomization bounds)
# -----------------------------------------------------------------------------
SCENE_ID = os.environ.get("SCENE_ID", "0")
RANDOM_SEED = os.environ.get("RANDOM_SEED", None)  # If set, use this; else derive from SCENE_ID
SESSION_ID = os.environ.get("SAR_SESSION_ID", "manual")
ANOMALY_PROBABILITY = float(os.environ.get("ANOMALY_PROBABILITY", "0.5"))
ANOMALY_LABEL = os.environ.get("ANOMALY_LABEL", None)  # Optional hard override: "0" or "1"
LIDAR_ONLY = os.environ.get("LIDAR_ONLY", "0") == "1"

# Bounds for randomized environment (descriptive variety)
WATER_SURFACE_Z = 0.0
WATER_SIZE_MIN = 35.0
WATER_SIZE_MAX = 65.0
PERSON_RADIUS_MIN = 0.3
PERSON_RADIUS_MAX = 0.55
PERSON_HEIGHT_SCALE_MIN = 0.5
PERSON_HEIGHT_SCALE_MAX = 0.75
PERSON_XY_RANGE = 8.0          # max XY offset from center
SUBMERSION_ABOVE_MIN = 0.25    # fraction of person above water (0.25 = 75% submerged)
SUBMERSION_ABOVE_MAX = 0.65    # 0.65 = 35% submerged
CAMERA_DISTANCE_MIN = 8.0
CAMERA_DISTANCE_MAX = 14.0
CAMERA_DEPTH_BELOW_MIN = 3.0
CAMERA_DEPTH_BELOW_MAX = 7.0
LIDAR_HEIGHT_ABOVE_MIN = 2.0
LIDAR_HEIGHT_ABOVE_MAX = 5.0
NUM_DEBRIS_MIN = 0
NUM_DEBRIS_MAX = 4
DEBRIS_SCALE_MIN = 0.15
DEBRIS_SCALE_MAX = 0.4
DEBRIS_XY_RANGE = 12.0
SHORE_PROBABILITY = 0.4        # chance to add a "shore" rock/cluster
SEABED_DEPTH_MIN = 12.0
SEABED_DEPTH_MAX = 20.0

# -----------------------------------------------------------------------------
# RNG and script paths (robust)
# -----------------------------------------------------------------------------
def get_seed():
    if RANDOM_SEED is not None:
        try:
            return int(RANDOM_SEED)
        except ValueError:
            pass
    try:
        return int(SCENE_ID)
    except ValueError:
        return hash(SCENE_ID) % (2 ** 32)


def choose_anomaly_label():
    """Return 1 for anomalous scene (person present), 0 for normal."""
    if ANOMALY_LABEL is not None:
        return 1 if str(ANOMALY_LABEL).strip() == "1" else 0
    return 1 if random.random() < ANOMALY_PROBABILITY else 0


def get_script_dir():
    # Prefer dir set by runner so output is always under Week_1_SAR (Blender may change cwd)
    base = os.environ.get("SCENE_GEN_DIR")
    if base:
        return base
    try:
        return os.path.dirname(os.path.abspath(sys.argv[0]))
    except Exception:
        return bpy.path.abspath("//")


def get_output_dir():
    return os.path.join(get_script_dir(), "runs", SESSION_ID, "output")


def get_generated_dir():
    return os.path.join(get_script_dir(), "runs", SESSION_ID, "generated")


# -----------------------------------------------------------------------------
# Scene state (filled during build for metadata)
# -----------------------------------------------------------------------------
_scene_params = {}


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------
def clear_scene():
    """Remove all mesh/curve/camera/light objects so we build from scratch."""
    for obj in list(bpy.data.objects):
        if obj.type in ("MESH", "CURVE", "CAMERA", "LIGHT"):
            bpy.data.objects.remove(obj, do_unlink=True)


def ensure_material(obj, name, rgba):
    """Assign or replace first material with given color (RGBA 0..1)."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*rgba[:3], 1.0)
        bsdf.inputs["Alpha"].default_value = rgba[3] if len(rgba) > 3 else 1.0
    if obj.data.materials:
        obj.data.materials[0] = mat
    else:
        obj.data.materials.append(mat)
    return mat


def set_category(obj, category_id, part_id=None):
    """Set custom properties for scanner labeling."""
    try:
        obj["categoryID"] = category_id
        if part_id is not None:
            obj["partID"] = part_id
    except Exception:
        pass


# -----------------------------------------------------------------------------
# Water
# -----------------------------------------------------------------------------
def add_water_plane():
    size = random.uniform(WATER_SIZE_MIN, WATER_SIZE_MAX)
    _scene_params["water_size"] = round(size, 2)
    bpy.ops.mesh.primitive_plane_add(size=2, location=(0, 0, WATER_SURFACE_Z))
    water = bpy.context.object
    water.name = "Water"
    water.scale[0] = size / 2
    water.scale[1] = size / 2
    water.scale[2] = 1
    bpy.ops.object.transform_apply(scale=True)
    # Slight color variation (deeper = darker)
    r, g, b = 0.08 + random.uniform(0, 0.06), 0.15 + random.uniform(0, 0.1), 0.4 + random.uniform(0, 0.15)
    ensure_material(water, "WaterMat", (r, g, b, 0.9))
    set_category(water, "water")
    return water


def add_seabed():
    """Add a guaranteed underwater target so sonar rays always hit geometry."""
    seabed_depth = random.uniform(SEABED_DEPTH_MIN, SEABED_DEPTH_MAX)
    _scene_params["seabed_depth_below_surface"] = round(seabed_depth, 2)
    seabed_size = _scene_params.get("water_size", WATER_SIZE_MAX) * 1.2
    bpy.ops.mesh.primitive_plane_add(size=2, location=(0, 0, WATER_SURFACE_Z - seabed_depth))
    seabed = bpy.context.object
    seabed.name = "Seabed"
    seabed.scale[0] = seabed_size / 2
    seabed.scale[1] = seabed_size / 2
    seabed.scale[2] = 1
    bpy.ops.object.transform_apply(scale=True)
    ensure_material(seabed, "SeabedMat", (0.28, 0.24, 0.18, 1.0))
    set_category(seabed, "terrain")
    return seabed


# -----------------------------------------------------------------------------
# Person (random position, scale, submersion)
# -----------------------------------------------------------------------------
def add_person():
    radius = random.uniform(PERSON_RADIUS_MIN, PERSON_RADIUS_MAX)
    height_scale = random.uniform(PERSON_HEIGHT_SCALE_MIN, PERSON_HEIGHT_SCALE_MAX)
    above = random.uniform(SUBMERSION_ABOVE_MIN, SUBMERSION_ABOVE_MAX)
    # Center of mass at water surface -> person center z = WATER_SURFACE_Z; half height above = above * full_height
    # full height (in local) ~ 2 * radius * height_scale (sphere radius 1 scaled by height_scale)
    half_h = radius * height_scale
    person_center_z = WATER_SURFACE_Z + (above * 2 * half_h - half_h)
    px = random.uniform(-PERSON_XY_RANGE, PERSON_XY_RANGE)
    py = random.uniform(-PERSON_XY_RANGE, PERSON_XY_RANGE)
    rot_z = random.uniform(0, 6.28)

    _scene_params["person_radius"] = round(radius, 3)
    _scene_params["person_height_scale"] = round(height_scale, 3)
    _scene_params["person_submersion_above"] = round(above, 2)
    _scene_params["person_xy"] = (round(px, 2), round(py, 2))

    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=(px, py, person_center_z))
    person = bpy.context.object
    person.name = "Person"
    person.scale[0] = radius
    person.scale[1] = radius
    person.scale[2] = radius * height_scale
    person.rotation_euler[2] = rot_z
    bpy.ops.object.transform_apply(scale=True)
    bpy.ops.object.transform_apply(rotation=True)
    # Slight clothing color variation
    r = 0.7 + random.uniform(0, 0.2)
    g = 0.2 + random.uniform(0, 0.15)
    b = 0.15 + random.uniform(0, 0.2)
    ensure_material(person, "PersonMat", (r, g, b, 1.0))
    set_category(person, "person")
    return person


# -----------------------------------------------------------------------------
# Debris (small obstacles for context)
# -----------------------------------------------------------------------------
def add_debris():
    n = random.randint(NUM_DEBRIS_MIN, NUM_DEBRIS_MAX)
    _scene_params["num_debris"] = n
    added = []
    for i in range(n):
        use_cube = random.random() > 0.5
        if use_cube:
            bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, WATER_SURFACE_Z))
        else:
            bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, location=(0, 0, WATER_SURFACE_Z))
        obj = bpy.context.object
        obj.name = "Debris_%d" % i
        sx = random.uniform(DEBRIS_SCALE_MIN, DEBRIS_SCALE_MAX)
        obj.scale = (sx, sx * random.uniform(0.8, 1.2), sx * random.uniform(0.5, 1.2))
        obj.location.x = random.uniform(-DEBRIS_XY_RANGE, DEBRIS_XY_RANGE)
        obj.location.y = random.uniform(-DEBRIS_XY_RANGE, DEBRIS_XY_RANGE)
        obj.location.z = WATER_SURFACE_Z + random.uniform(-0.2, 0.3) * sx
        obj.rotation_euler[0] = random.uniform(0, 0.3)
        obj.rotation_euler[1] = random.uniform(0, 0.3)
        obj.rotation_euler[2] = random.uniform(0, 6.28)
        bpy.ops.object.transform_apply(scale=True)
        ensure_material(obj, "DebrisMat_%d" % i, (0.25 + random.uniform(0, 0.2), 0.2, 0.15, 1.0))
        set_category(obj, "debris")
        added.append(obj)
    return added


# -----------------------------------------------------------------------------
# Shore (one rock/cluster for context)
# -----------------------------------------------------------------------------
def add_shore_if_wanted():
    if random.random() > SHORE_PROBABILITY:
        _scene_params["has_shore"] = False
        return None
    _scene_params["has_shore"] = True
    side = random.choice([-1, 1])
    # Place near edge of water (use _scene_params if water already added)
    water_sz = _scene_params.get("water_size", 50.0)
    margin = water_sz * 0.35
    sx = side * random.uniform(margin * 0.7, margin)
    sy = random.uniform(-margin * 0.5, margin * 0.5)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1, location=(sx, sy, WATER_SURFACE_Z + 0.2))
    shore = bpy.context.object
    shore.name = "Shore"
    scale = random.uniform(1.5, 3.5)
    shore.scale = (scale, scale * random.uniform(0.9, 1.1), scale * 0.4)
    bpy.ops.object.transform_apply(scale=True)
    ensure_material(shore, "ShoreMat", (0.35, 0.3, 0.25, 1.0))
    set_category(shore, "terrain")
    return shore


# -----------------------------------------------------------------------------
# Cameras (point toward scene center; randomized distance/height)
# -----------------------------------------------------------------------------
def add_camera_sonar():
    dist = random.uniform(CAMERA_DISTANCE_MIN, CAMERA_DISTANCE_MAX)
    depth = random.uniform(CAMERA_DEPTH_BELOW_MIN, CAMERA_DEPTH_BELOW_MAX)
    _scene_params["camera_sonar_distance"] = round(dist, 2)
    _scene_params["camera_sonar_depth_below"] = round(depth, 2)
    bpy.ops.object.camera_add(location=(0, 0, 0))
    cam = bpy.context.object
    cam.name = "CameraSonar"
    cam.location.x = dist
    cam.location.y = 0
    cam.location.z = WATER_SURFACE_Z - depth
    cam.rotation_euler[0] = 1.5708
    cam.rotation_euler[1] = 0
    cam.rotation_euler[2] = 1.5708
    return cam


def add_camera_lidar():
    dist = random.uniform(CAMERA_DISTANCE_MIN, CAMERA_DISTANCE_MAX)
    height = random.uniform(LIDAR_HEIGHT_ABOVE_MIN, LIDAR_HEIGHT_ABOVE_MAX)
    _scene_params["camera_lidar_distance"] = round(dist, 2)
    _scene_params["camera_lidar_height_above"] = round(height, 2)
    bpy.ops.object.camera_add(location=(0, 0, 0))
    cam = bpy.context.object
    cam.name = "CameraLidar"
    cam.location.x = dist
    cam.location.y = 0
    cam.location.z = WATER_SURFACE_Z + height
    cam.rotation_euler[0] = 1.5708
    cam.rotation_euler[1] = 0
    cam.rotation_euler[2] = 1.5708
    return cam


def add_light():
    bpy.ops.object.light_add(type="SUN", location=(5, 5, 10))
    light = bpy.context.object
    light.name = "Light"
    return light


# -----------------------------------------------------------------------------
# Water profile (sonar; robust if scene.custom missing)
# -----------------------------------------------------------------------------
def setup_water_profile():
    scene = bpy.context.scene
    if not hasattr(scene, "custom"):
        return
    try:
        scene.custom.clear()
        item = scene.custom.add()
        item.depth = 0.0
        item.speed = 1.333
        item.density = 1.0
    except Exception:
        pass
    if hasattr(scene, "scannerProperties"):
        try:
            scene.scannerProperties.surfaceHeight = WATER_SURFACE_Z
            scene.scannerProperties.simulateWaterProfile = True
        except Exception:
            pass


# -----------------------------------------------------------------------------
# Scans (robust: try/except, validate camera)
# -----------------------------------------------------------------------------
def _import_scanner():
    try:
        import range_scanner
        return range_scanner
    except ImportError:
        print("ERROR: range_scanner add-on not found. Install and enable it in Blender.")
        return None


def run_sonar_scan(camera_object):
    if camera_object is None or camera_object.name not in bpy.data.objects:
        print("ERROR: Sonar camera object missing.")
        return False
    # Add-on requires sensor strictly below water surface
    if camera_object.location.z >= WATER_SURFACE_Z:
        camera_object.location.z = WATER_SURFACE_Z - 5.0
        print("Sonar camera was at/above water; moved to z=%.1f" % camera_object.location.z)
    if hasattr(bpy.context.scene, "scannerProperties"):
        bpy.context.scene.scannerProperties.surfaceHeight = WATER_SURFACE_Z
        bpy.context.scene.scannerProperties.simulateWaterProfile = True
    rs = _import_scanner()
    if rs is None:
        return False
    # Use Blender-relative path so add-on's bpy.path.abspath resolves correctly (requires blend saved first)
    export_dir = "//../output"
    Path(get_output_dir()).mkdir(parents=True, exist_ok=True)
    data_file_name = "scene_%s_sonar" % SCENE_ID
    try:
        rs.ui.user_interface.scan_sonar(
            bpy.context,
            scannerObject=camera_object,
            maxDistance=60.0,
            fovSonar=135.0,
            sonarStepDegree=0.5,
            sonarMode3D=True,
            sonarKeepRotation=False,
            sourceLevel=220.0,
            noiseLevel=63.0,
            directivityIndex=20.0,
            processingGain=10.0,
            receptionThreshold=10.0,
            simulateWaterProfile=True,
            depthList=[],
            enableAnimation=False,
            frameStart=1,
            frameEnd=1,
            frameStep=1,
            addNoise=True,
            noiseType="gaussian",
            mu=0.0,
            sigma=0.01,
            noiseAbsoluteOffset=0.0,
            noiseRelativeOffset=0.0,
            simulateRain=False,
            rainfallRate=0.0,
            addMesh=False,
            exportLAS=True,
            exportHDF=False,
            exportCSV=False,
            exportPLY=True,
            exportSingleFrames=False,
            dataFilePath=export_dir,
            dataFileName=data_file_name,
            debugLines=False,
            debugOutput=False,
            outputProgress=True,
            measureTime=False,
            singleRay=False,
            destinationObject=None,
            targetObject=None,
        )
        return True
    except Exception as e:
        print("Sonar scan failed: %s" % e)
        return False


def run_lidar_scan(camera_object):
    if camera_object is None or camera_object.name not in bpy.data.objects:
        print("ERROR: Lidar camera object missing.")
        return False
    rs = _import_scanner()
    if rs is None:
        return False
    export_dir = "//../output"
    Path(get_output_dir()).mkdir(parents=True, exist_ok=True)
    data_file_name = "scene_%s_lidar" % SCENE_ID
    try:
        rs.ui.user_interface.scan_rotating(
            bpy.context,
            scannerObject=camera_object,
            xStepDegree=0.2,
            fovX=30.0,
            yStepDegree=0.33,
            fovY=40.0,
            rotationsPerSecond=20,
            reflectivityLower=0.0,
            distanceLower=0.0,
            reflectivityUpper=0.0,
            distanceUpper=99999.9,
            maxReflectionDepth=10,
            enableAnimation=False,
            frameStart=1,
            frameEnd=1,
            frameStep=1,
            frameRate=1,
            addNoise=True,
            noiseType="gaussian",
            mu=0.0,
            sigma=0.01,
            noiseAbsoluteOffset=0.0,
            noiseRelativeOffset=0.0,
            simulateRain=False,
            rainfallRate=0.0,
            addMesh=False,
            exportLAS=True,
            exportHDF=False,
            exportCSV=False,
            exportPLY=True,
            exportSingleFrames=False,
            dataFilePath=export_dir,
            dataFileName=data_file_name,
            debugLines=False,
            debugOutput=False,
            outputProgress=True,
            measureTime=False,
            singleRay=False,
            destinationObject=None,
            targetObject=None,
        )
        return True
    except Exception as e:
        print("Lidar scan failed: %s" % e)
        return False


def save_blend():
    out_dir = get_generated_dir()
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    path = os.path.join(out_dir, "scene_%s.blend" % SCENE_ID)
    try:
        bpy.ops.wm.save_as_mainfile(filepath=path)
        print("Saved scene: %s" % path)
    except Exception as e:
        print("Could not save blend: %s" % e)


# -----------------------------------------------------------------------------
# Metadata / description
# -----------------------------------------------------------------------------
def _description_line():
    parts = []
    parts.append("label_anomaly=%d" % _scene_params.get("label_anomaly", 0))
    parts.append("water_size=%.0f" % _scene_params.get("water_size", 50))
    if "person_submersion_above" in _scene_params:
        parts.append("person_submersion_above=%.2f" % _scene_params.get("person_submersion_above", 0.5))
    else:
        parts.append("person_submersion_above=none")
    parts.append("debris=%d" % _scene_params.get("num_debris", 0))
    parts.append("shore=%s" % ("yes" if _scene_params.get("has_shore") else "no"))
    return ", ".join(parts)


def write_metadata():
    out_dir = get_output_dir()
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    base = os.path.join(out_dir, "scene_%s" % SCENE_ID)
    meta = {"scene_id": SCENE_ID, "params": _scene_params, "description": _description_line()}
    try:
        with open(base + "_meta.json", "w") as f:
            json.dump(meta, f, indent=2)
    except Exception as e:
        print("Could not write metadata JSON: %s" % e)
    try:
        with open(base + "_description.txt", "w") as f:
            f.write(_description_line() + "\n")
    except Exception as e:
        print("Could not write description txt: %s" % e)


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
def main():
    random.seed(get_seed())
    print("Search-rescue scene generator, SCENE_ID=%s (seed=%s)" % (SCENE_ID, get_seed()))

    clear_scene()

    label_anomaly = choose_anomaly_label()
    _scene_params["label_anomaly"] = label_anomaly
    _scene_params["person_present"] = bool(label_anomaly)
    _scene_params["lidar_only"] = LIDAR_ONLY

    add_water_plane()
    add_seabed()
    if label_anomaly == 1:
        add_person()
    add_debris()
    add_shore_if_wanted()
    cam_sonar = add_camera_sonar()
    cam_lidar = add_camera_lidar()
    add_light()

    setup_water_profile()

    # Save blend first so add-on's bpy.path.abspath("//../output") resolves to Week_1_SAR/output
    save_blend()

    ok_sonar = True
    if not LIDAR_ONLY:
        ok_sonar = run_sonar_scan(cam_sonar)
    ok_lidar = run_lidar_scan(cam_lidar)

    write_metadata()

    if ok_sonar and ok_lidar:
        print("Done: scene_%s_sonar.*, scene_%s_lidar.*, scene_%s_meta.json, scene_%s_description.txt" % (SCENE_ID, SCENE_ID, SCENE_ID, SCENE_ID))
    else:
        print("Scan incomplete (sonar=%s, lidar=%s). Scene and metadata still saved." % (ok_sonar, ok_lidar))
        sys.exit(1)


if __name__ == "__main__":
    main()

# Add parent dirs to sys path
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

"""Camera shakes: a shake Blueprint (BP_CameraShake_*) as plain data, for the movement simulator.

A shake is a tree of patterns: a CompositeCameraShakePattern plays its children together, and a
WaveOscillator or PerlinNoise pattern moves the camera's location (cm), rotation (degrees) and field of
view (degrees) for its duration. Only what the Blueprint sets is stored, under the game's names: what is
absent is UE's class default (WaveOscillatorCameraShakePattern.h and PerlinNoiseCameraShakePattern.h).
"""

from loguru import logger
from utils import asset_to_data, asset_to_asset_path, path_to_file_name, process_key_to_parser_function

PATTERN_KINDS = {"WaveOscillatorCameraShakePattern": "wave", "PerlinNoiseCameraShakePattern": "perlin"}
PATTERN_KEYS = ["LocationAmplitudeMultiplier", "LocationFrequencyMultiplier", "X", "Y", "Z",
                "RotationAmplitudeMultiplier", "RotationFrequencyMultiplier", "Pitch", "Yaw", "Roll",
                "FOV", "Duration", "BlendInTime", "BlendOutTime"]


def p_speed_camera_shakes(data: dict):
    """SImpactCameraShakeSettings: a shake from MinSpeedToStartShake up, a light one from
    MinSpeedToStartLightShake (cm/s). The third-person shakes only."""
    key_to_parser_function = {
        "MinSpeedToStartShake": ("value", "min_speed"),
        "MinSpeedToStartLightShake": ("value", "min_speed_light"),
        "CameraShake": (_p_third_person, "shake"),
        "CameraLightShake": (_p_third_person, "light_shake"),
    }
    return process_key_to_parser_function(key_to_parser_function, data, log_descriptor="ImpactCameraShakeSettings", set_attrs=False)


def _p_third_person(data: dict):
    key_to_parser_function = {
        "CameraShake1P": None, #first-person camera, the simulator has none
        "CameraShake3P": (p_camera_shake, "shake"),
    }
    return process_key_to_parser_function(key_to_parser_function, data, log_descriptor="CameraShakeInfo", set_attrs=False).get("shake")


def p_camera_shake(shake_class: dict):
    """A shake Blueprint class: its priority curve (over the time since it started; the lower value wins)
    and its leaf patterns, in the order they are applied."""
    defaults = asset_to_data(asset_to_data(shake_class)["ClassDefaultObject"])
    props = defaults["Properties"]
    return {
        "id": path_to_file_name(asset_to_asset_path(shake_class)),
        "single_instance": bool(props.get("bSingleInstance", False)),
        "priority_over_time": props.get("PriorityChangeOverTime"),
        "patterns": _p_patterns(props["RootShakePattern"]),
    }


def _p_patterns(pattern_ref: dict) -> list:
    pattern = asset_to_data(pattern_ref)
    props = pattern.get("Properties", {})
    if pattern["Type"] == "CompositeCameraShakePattern":
        return [leaf for child in props.get("ChildPatterns", []) for leaf in _p_patterns(child)]
    kind = PATTERN_KINDS.get(pattern["Type"])
    if kind is None:
        logger.warning(f"Camera shake pattern of unknown type {pattern['Type']} skipped: {asset_to_asset_path(pattern_ref)}")
        return []
    key_to_parser_function = {key: ("value", key) for key in PATTERN_KEYS}
    return [{"kind": kind, **process_key_to_parser_function(key_to_parser_function, props, log_descriptor=pattern["Type"], set_attrs=False)}]

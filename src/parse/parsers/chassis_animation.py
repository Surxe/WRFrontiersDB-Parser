# Add parent dirs to sys path
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

"""What the movement simulator needs from a chassis's animation Blueprint (ABP_<Robot>_Chassis).

The class is the AnimClass of the chassis module's RootComponent (its pelvis mesh). Its class
default object stores only what it changes; its Template chain (ABP_Master_Chassis for the
two-legged chassis) holds the rest. Only the jump reactions are read so far: the dip of the
visible robot when the Jump Jet (GroundJumpSettings) or a mid-air multi-jump (InAirJumpSettings)
starts. The other properties (pelvis springs, step lengths, foot and impact settings) are left
for a later parse and are not warned about here.
"""

from loguru import logger
from utils import asset_to_data, asset_to_asset_path, merge_dicts, parse_curve_asset, path_to_file_name, process_key_to_parser_function

JUMP_SETTINGS = {"GroundJumpSettings": "ground", "InAirJumpSettings": "in_air"}


def p_jump_reaction(root_component: dict | None):
    """A chassis module's jump reactions, {"anim_class": ..., "ground": {...}, "in_air": {...}}; None when its
    animation class sets none (the wheeled and spider chassis) or there is no animation class."""
    if not root_component:
        return None
    anim_class = asset_to_data(root_component).get("Properties", {}).get("AnimClass")
    if not anim_class:
        return None
    try:
        defaults = asset_to_data(asset_to_data(anim_class)["ClassDefaultObject"])
    except FileNotFoundError:
        logger.error(f"Animation Blueprint {asset_to_asset_path(anim_class)} is not in the export (an Exporter that "
                     "skips ABP_ assets?): no jump_reaction")
        return None
    settings = _merged_jump_settings(defaults)
    if not settings:
        return None
    return {"anim_class": path_to_file_name(asset_to_asset_path(anim_class)), **settings}


def _merged_jump_settings(defaults: dict) -> dict:
    """The jump settings of a class default object merged over its archetype chain."""
    base = _merged_jump_settings(asset_to_data(defaults["Template"])) if "Template" in defaults else {}
    props = defaults.get("Properties", {})
    own = {name: _p_jump_settings(props[key]) for key, name in JUMP_SETTINGS.items() if key in props}
    return merge_dicts(base, own) if base else own


def _p_jump_settings(data: dict):
    key_to_parser_function = {
        "JumpDuration": ("value", "duration"), #s
        "PelvisJumpAddition": ("value", "pelvis_addition"), #cm, scales both trajectories
        "JumpingZPelvisTrajectory": (_p_optional_curve, "z_trajectory"), #over 0 to 1 of the duration
        "JumpingXPelvisTrajectory": (_p_optional_curve, "x_trajectory"), #same, along the velocity
        "JumpFootsLiftOffRatio": ("value", "feet_lift_off_ratio"),
        "JumpEngineFXTimeRatio": None, #vfx
        "JetpackFXTurnOffTime": None, #vfx
        "JetpackEngineForcesPower": None, #vfx
    }
    parsed = process_key_to_parser_function(key_to_parser_function, data, log_descriptor="JumpSettings", set_attrs=False)
    return {key: value for key, value in parsed.items() if value is not None}


def _p_optional_curve(data: dict):
    """An FRuntimeFloatCurve, inlined; None when it has no keys (the game then reads 0)."""
    if data.get("ExternalCurve"):
        return parse_curve_asset(data["ExternalCurve"])
    if data.get("EditorCurveData", {}).get("Keys"):
        return {"EditorCurveData": data["EditorCurveData"]}
    return None

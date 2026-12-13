# Add parent dirs to sys path
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

"""A legged chassis's animation Blueprint (ABP_<Robot>_Chassis), for the movement simulator.

The class is the AnimClass of the chassis module's RootComponent (its pelvis mesh). War Robots
walks its robots procedurally: there are no animation sequences, only native code
(USMasterChassisAnimInstance, USFourLeggedChassisAnimInstance) that steps the feet from these
settings and curves, and a Control Rig that poses the legs to them.

Its class default object stores only what it changes; the Template chain (ABP_Master_Chassis for
the two-legged chassis) holds the rest. A property missing from the whole chain has the native
class's constructor value, which is not in the export.
"""

import re

from loguru import logger
from parsers.object import ParseObject
from parsers.rig import p_rig
from utils import asset_to_data, asset_to_asset_path, asset_path_to_data, parse_curve_asset, path_to_id, process_key_to_parser_function

# The monowheel's class (Helios) has its own settings (wheels, wings, carving) and no legs: not parsed yet.
MONOWHEEL_CLASS = "SMonowheelChassisAnimInstance"
# What the animation Blueprint compiler adds to the class: graph nodes, not settings.
COMPILER_PROPERTY = re.compile(r"^(AnimGraphNode_|AnimBlueprintExtension_|__CustomProperty_|UberGraphFrame$)")
VECTOR_AXES = ("x", "y", "z")


def p_chassis_animation(root_component: dict | None):
    """A chassis module's RootComponent to its ChassisAnimation's ref; None without a legged animation class."""
    if not root_component:
        return None
    anim_class = asset_to_data(root_component).get("Properties", {}).get("AnimClass")
    if not anim_class:
        return None
    try:
        class_data = asset_to_data(anim_class)
    except FileNotFoundError:
        logger.error(f"Animation Blueprint {asset_to_asset_path(anim_class)} is not in the export (an Exporter that "
                     "skips ABP_ assets?): no chassis_animation_ref")
        return None
    if MONOWHEEL_CLASS in (class_data.get("SuperStruct") or {}).get("ObjectName", ""):
        return None
    return ChassisAnimation.create_from_asset(anim_class).to_ref()


class ChassisAnimation(ParseObject):
    objects = dict()

    def _parse(self):
        props = merged_class_defaults(asset_to_data(self.source_data["ClassDefaultObject"]))
        props = {key: value for key, value in props.items() if not COMPILER_PROPERTY.match(key)}
        self._process_key_to_parser_function({
            # The pelvis: how its mesh lags behind the movement and leans with it
            "MinMaxPelvisMovementCounterOffset": "value", #cm
            "WalkingPelvisMovementCounterOffsetSettings": (_p_pelvis_spring, "walking_pelvis_spring"),
            "FlyingPelvisMovementCounterOffsetSettings": (_p_pelvis_spring, "flying_pelvis_spring"),
            "FlyStateBlendTime": "value", #s
            "DragDownToFootsClamp": "value", #cm
            "PelvisRollPitchAngleDependingOnSurfaceAngleScaling": (p_vector_curve, "pelvis_surface_angle"), #x roll, y pitch, degrees
            "GroundJumpSettings": (_p_jump_settings, "ground_jump"), #the Jump Jet
            "InAirJumpSettings": (_p_jump_settings, "in_air_jump"), #a mid-air multi-jump
            # The pelvis: from the feet, and over a step
            "FromFootsPelvisTranslationScale": "value",
            "FromFootsPelvisRotationScale": "value",
            "FromFootsPelvisStiffnessDamping": "value",
            "PelvisAdditionalTrajectoryValue": "value", #cm, scales the pelvis trajectories
            "PelvisAdditionalRotationValue": "value", #degrees, scales the pelvis rotations
            "WalkingPelvisAdditionalTrajectory": (p_vector_curve, "walking_pelvis_trajectory"),
            "WalkingPelvisAdditionalRotation": (p_vector_curve, "walking_pelvis_rotation"),
            "RunningPelvisAdditionalTrajectory": (p_vector_curve, "running_pelvis_trajectory"),
            "RunningPelvisAdditionalRotation": (p_vector_curve, "running_pelvis_rotation"),
            "RunningPelvisPitch": "value", #degrees
            "ImpactStepEndData": (_p_impact, "step_end_impact"),
            "ImpactDuration": "value", #s
            # The steps
            "FootPairs": (_p_foot_pairs, "foot_pairs"),
            "WalkStepLengthMax": "value", #cm
            "IdleStepLenMultiplier": "value",
            "StepLendMultiplierDependingOnSurfaceAngleToForwradVector": (p_float_curve, "step_length_by_surface_angle"),
            "StepHeight": "value", #cm
            "DefaultStepWidthMultiplier": "value",
            "RunningStepWidthMultiplier": "value",
            "LegLenghtMultiplier": ("value", "leg_length_multiplier"),
            "MaxWalkingSpeed": "value", #cm/s, where walking turns to running
            "BigMovementSpeed": "value", #cm/s
            "bCanRun": ("value", "can_run"),
            "MaxFootSpeed": "value", #cm/s
            "MaxAllowedFootAcceleration": "value", #cm/s^2
            "WalkingDistanceInterpCurve": (p_float_curve, "walking_distance_curve"),
            "RunningDistanceInterpCurve": (p_float_curve, "running_distance_curve"),
            "RunningDistanceMultiplier": "value",
            "WalkingCurrentFootAdditionalTrajectory": (p_vector_curve, "walking_current_foot_trajectory"),
            "RunningCurrentFootAdditionalTrajectory": (p_vector_curve, "running_current_foot_trajectory"),
            "RunningOtherFootAdditionalTrajectory": (p_vector_curve, "running_other_foot_trajectory"),
            "RunningFootRotationMinMaxPatchAngles": ("value", "running_foot_pitch_range"), #degrees
            "DriftingData": (_p_drifting, "drifting"),
            # The feet on the floor and in the air
            "TraceCapsuleRadius": "value", #cm
            "DistanceToGroundTraceLen": ("value", "distance_to_ground_trace_length"), #cm
            "FlyingMaxSpeedToCalcFlyingSpeedRatio": ("value", "flying_max_speed"), #cm/s, where the flying speed ratio is 1
            "FlyingFootSimulationStiffness": "value",
            "FlyingFootSimulationCriticalDamping": "value",
            "FlyingFootTargetXYScale": ("value", "flying_foot_target_xy_scale"),
            "LandingVelocityMultiplier": "value",

            "ABP": (p_rig, "rig_id") if _is_two_legged(props) else None, #its Control Rig, written to Rigs/<rig_id>.json
            "SpreadValueOverStepPhase": (p_float_curve, "spread_over_step_phase"), #the rigs' WalkingSpread
            "StepEndCameraShake": None, #not simulated yet
            "ImpactDamageData": None, #reaction to damage taken
            "ImpactRecoilData": None, #reaction to firing
            "ImpactAbilityRecoilData": None, #reaction to firing an ability
            "JetpackEngineForcesBurstTime": ("value", "jetpack_engine_forces_burst_time"), #s, the jets shake the hanging feet
            "JetpackEngineForcesPower": "value",
            "bUseAnimBudget": None, #performance
            "NonRenderedUpdateRate": None, #performance
            "QualityLevelToNonRenderedTickDistanceTreshold": None, #performance
            "QualityLevelToSkipFrameToMeshOnScreenPartCurves": None, #performance
            "bDoNotEvenTickOnMaxLOD": None, #performance
            "bShouldTickOnDedicatedServer": None, #performance
        }, props, log_descriptor="ChassisAnimation")


def _is_two_legged(props: dict) -> bool:
    """The Site walks no others yet, so only these chassis' rigs are parsed."""
    return len(props.get("FootPairs", [])) == 1


def merged_class_defaults(defaults: dict) -> dict:
    """The raw properties of a class default object over its archetype chain, as the engine loads them.

    Not utils.merge_dicts: that drops empty values, and a chassis can empty a curve its master
    has keys for (Heike's RunningCurrentFootAdditionalTrajectory).
    """
    base = merged_class_defaults(asset_to_data(defaults["Template"])) if "Template" in defaults else {}
    return _overlay(base, defaults.get("Properties", {}))


def _overlay(base, own):
    if _is_map(base) and _is_map(own):
        entries = {entry["Key"]: entry["Value"] for entry in base}
        for entry in own:
            entries[entry["Key"]] = _overlay(entries.get(entry["Key"]), entry["Value"])
        return [{"Key": key, "Value": value} for key, value in entries.items()]
    if not isinstance(base, dict) or not isinstance(own, dict) or "ObjectPath" in own:
        return own  # an array or an object reference is replaced whole
    return {**base, **{key: _overlay(base.get(key), value) for key, value in own.items()}}


def _is_map(value) -> bool:
    """An exported TMap with entries: [{"Key": ..., "Value": ...}, ...]."""
    return isinstance(value, list) and bool(value) and all(isinstance(e, dict) and e.keys() == {"Key", "Value"} for e in value)


def p_float_curve(data: dict):
    """An FRuntimeFloatCurve, inlined; None when it has no keys (the game then reads 0)."""
    if data.get("ExternalCurve"):
        return parse_curve_asset(data["ExternalCurve"])
    return _p_keys(data.get("EditorCurveData"))


def p_vector_curve(data: dict):
    """An FRuntimeVectorCurve as {"x": curve, "y": curve, "z": curve}; an axis without keys (the game reads 0) is left
    out. An external CurveVector replaces the inline curves, as in the game, and is named in "curve_ref"."""
    parsed = {}
    prefix = "VectorCurves"
    if data.get("ExternalCurve"):
        path = data["ExternalCurve"]["ObjectPath"]
        data = asset_path_to_data(path).get("Properties", {})
        prefix = "FloatCurves"
        if not any(key.startswith(prefix) for key in data):
            raise ValueError(f"Curve asset {path} has no FloatCurves")
        parsed["curve_ref"] = path_to_id(path)
    for index, axis in enumerate(VECTOR_AXES):
        curve = _p_keys(data.get(prefix if index == 0 else f"{prefix}[{index}]"))
        if curve is not None:
            parsed[axis] = curve
    return parsed


def _p_keys(rich_curve: dict | None):
    return {"EditorCurveData": rich_curve} if rich_curve and rich_curve.get("Keys") else None


def _p_struct(key_to_parser_function: dict, data: dict, log_descriptor: str) -> dict:
    return process_key_to_parser_function(key_to_parser_function, data, log_descriptor=log_descriptor, set_attrs=False)


def _p_pelvis_spring(data: dict):
    return _p_struct({
        "PelvisSpringStiffness": ("value", "stiffness"),
        "PelvisSpringDamping": ("value", "damping"),
        "PelvisSpringMass": ("value", "mass"),
        "PelvisLeanAngleMultiplier": ("value", "lean_angle_multiplier"), #x scales roll, y pitch
    }, data, "PelvisSpringSettings")


def _p_jump_settings(data: dict):
    return _p_struct({
        "JumpDuration": ("value", "duration"), #s
        "PelvisJumpAddition": ("value", "pelvis_addition"), #cm, scales both trajectories
        "JumpingZPelvisTrajectory": (p_float_curve, "z_trajectory"), #over 0 to 1 of the duration
        "JumpingXPelvisTrajectory": (p_float_curve, "x_trajectory"), #same, along the velocity
        "JumpFootsLiftOffRatio": ("value", "feet_lift_off_ratio"),
        "JumpEngineFXTimeRatio": ("value", "jets_burst_ratio"), #of the duration: the jets' burst
        "JetpackFXTurnOffTime": ("value", "jets_turn_off_time"), #s: the jump's end for the legs
        "JetpackEngineForcesPower": None, #vfx
    }, data, "JumpSettings")


def _p_impact(data: dict):
    return _p_struct({
        "ImpactPowerCurve": (p_float_curve, "power_curve"),
        "ImpactMultiplierOnSpeedRatio": (p_float_curve, "multiplier_by_speed_ratio"),
        "ImpactScale": ("value", "scale"),
        "ImpactSpreadScale": ("value", "spread_scale"), #the rigs' Spread
    }, data, "ImpactData")


def _p_foot_pairs(data: list):
    def p_foot(foot: dict):
        return _p_struct({
            "FootSocketName": ("value", "foot_bone"),
            "KneePitchRefBone": "value",
            "KneeRollRefBone": "value",
        }, foot, "Foot")
    return [_p_struct({"Left": p_foot, "Right": p_foot}, pair, "FootPair") for pair in data]


def _p_drifting(data: dict):
    return _p_struct({
        "DriftingRatioTheshold": ("value", "ratio_threshold"),
        "DriftingBlendExponent": ("value", "blend_exponent"),
        "PelvisDriftingDownOffset": ("value", "pelvis_down_offset"),
        "DefaultDriftingMultipliers": (_p_drifting_multipliers, "default_multipliers"),
        "SurfaceDriftingMultipliers": (_p_surface_drifting_multipliers, "surface_multipliers"),
    }, data, "DriftingData")


def _p_drifting_multipliers(data: dict):
    return _p_struct({
        "CurrentFootDriftingMultiplier": ("value", "current_foot"),
        "OtherFootDriftingMultiplier": ("value", "other_foot"),
    }, data, "DriftingMultipliers")


def _p_surface_drifting_multipliers(data: list):
    """By physical material: "PhysicalMaterial'/Game/.../PM_Grass.PM_Grass'" -> PM_Grass."""
    return {entry["Key"].rstrip("'").rsplit(".", 1)[-1]: _p_drifting_multipliers(entry["Value"]) for entry in data}

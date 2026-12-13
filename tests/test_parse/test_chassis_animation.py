import os
import sys
import types
import unittest
from unittest import mock

os.environ['SHOULD_PARSE'] = 'false'
os.environ.setdefault('EXPORT_DIR', '/tmp/test_export')
os.environ.setdefault('OUTPUT_DIR', '/tmp/test_output')

src_path = os.path.join(os.path.dirname(__file__), '..', '..', 'src')
parse_path = os.path.join(src_path, 'parse')
# As in test_ability_dash_actions: 'parse' must be the src/parse package.
if not hasattr(sys.modules.get('parse'), '__path__'):
    parse_pkg = types.ModuleType('parse')
    parse_pkg.__path__ = [parse_path]
    sys.modules['parse'] = parse_pkg
sys.path.insert(0, src_path)
sys.path.insert(0, parse_path)

import utils  # noqa: E402
from parsers import chassis_animation  # noqa: E402


def ref(path):
    return {"ObjectName": path, "ObjectPath": path}


def key(time, value):
    return {"InterpMode": "RCIM_Cubic", "Time": time, "Value": value}


def curve(*values):
    return {"EditorCurveData": {"Keys": [key(i, v) for i, v in enumerate(values)]}}


def keys(*values):
    return curve(*values)["EditorCurveData"]


JUMP_CURVE = "/Game/TechAnim/Curve_Jump_Animation_Float.0"
FOOT_CURVE = "/Game/Curves/Curve_Foot_Vector.0"
JUMP = {"JumpDuration": 1.2, "PelvisJumpAddition": 350.0, "JetpackFXTurnOffTime": 1.75, "JumpEngineFXTimeRatio": 0.65,
        "JumpingZPelvisTrajectory": {"ExternalCurve": ref(JUMP_CURVE)}}


def drift(x):
    return {"CurrentFootDriftingMultiplier": {"X": x, "Y": x}}


# Shaped like the 2026-11-05 export: BP_Module_Siren_Chassis's Pelvis component, its animation class and the
# master class it derives from (every two-legged chassis).
MASTER = {
    "GroundJumpSettings": JUMP, "InAirJumpSettings": JUMP, "MaxFootSpeed": 5000.0,
    "JetpackEngineForcesBurstTime": 0.75, "JetpackEngineForcesPower": 550.0,
    "SpreadValueOverStepPhase": {"EditorCurveData": keys(0, 0.05)},
    "ImpactStepEndData": {"ImpactScale": 1.5, "ImpactSpreadScale": 0.25},
    "AnimGraphNode_Root": {}, "AnimBlueprintExtension_Base": {}, "UberGraphFrame": {}, "__CustomProperty_AnimProperties_83": {},
    "WalkingPelvisMovementCounterOffsetSettings": {"PelvisSpringStiffness": {"X": 6.0, "Y": 6.0, "Z": 2.0}, "PelvisSpringMass": {"X": 1.0, "Y": 1.0, "Z": 1.0}},
    "WalkingCurrentFootAdditionalTrajectory": {"VectorCurves": keys(1, 2), "VectorCurves[1]": keys(3), "VectorCurves[2]": keys(4)},
    "RunningCurrentFootAdditionalTrajectory": {"VectorCurves": keys(5), "VectorCurves[2]": keys(6)},
    "FootPairs": [{"Left": {"FootSocketName": "FootY_L", "KneePitchRefBone": "ThigY_L", "KneeRollRefBone": "ThigX_L"},
                   "Right": {"FootSocketName": "FootY_R", "KneePitchRefBone": "ThigY_R", "KneeRollRefBone": "ThigX_R"}}],
    "DriftingData": {"DriftingRatioTheshold": 0.55, "SurfaceDriftingMultipliers": [
        {"Key": "PhysicalMaterial'/Engine/PhysMat_Ice.PhysMat_Ice'", "Value": drift(0.5)},
        {"Key": "PhysicalMaterial'/Game/PM_Snow.PM_Snow'", "Value": drift(0.5)}]},
}
SIREN = {
    "InAirJumpSettings": {"PelvisJumpAddition": 400.0},
    "WalkingPelvisMovementCounterOffsetSettings": {"PelvisSpringStiffness": {"X": 5.0, "Y": 5.0, "Z": 5.0}},
    "WalkingCurrentFootAdditionalTrajectory": {"VectorCurves[2]": keys(7, 8)},
    "RunningCurrentFootAdditionalTrajectory": {"VectorCurves[2]": {"Keys": []}},
    "RunningOtherFootAdditionalTrajectory": {"VectorCurves": keys(9), "ExternalCurve": ref(FOOT_CURVE)},
    "DriftingData": {"DriftingRatioTheshold": 0.25, "SurfaceDriftingMultipliers": [
        {"Key": "PhysicalMaterial'/Game/PM_Snow.PM_Snow'", "Value": drift(0.75)}]},
}
ASSETS = {
    "/Game/M/BP_Module_Siren_Chassis.5": {"Properties": {"AnimClass": ref("/Game/R/ABP_Siren_Chassis.1")}},
    "/Game/M/BP_Module_Helios_Chassis.5": {"Properties": {"AnimClass": ref("/Game/R/ABP_Helios_Chassis.1")}},
    "/Game/M/NoAnim.5": {"Properties": {}},
    "/Game/M/NotExported.5": {"Properties": {"AnimClass": ref("/Game/R/ABP_Missing.1")}},
    "/Game/R/ABP_Siren_Chassis.1": {"ClassDefaultObject": ref("/Game/R/ABP_Siren_Chassis.0")},
    "/Game/R/ABP_Siren_Chassis.0": {"Template": ref("/Game/R/ABP_Master_Chassis.0"), "Properties": SIREN},
    "/Game/R/ABP_Master_Chassis.0": {"Properties": MASTER},
    "/Game/R/ABP_Helios_Chassis.1": {"SuperStruct": {"ObjectName": "Class'SMonowheelChassisAnimInstance'"},
                                     "ClassDefaultObject": ref("/Game/R/ABP_Helios_Chassis.0")},
    JUMP_CURVE: {"Type": "CurveFloat", "Properties": {"FloatCurve": keys(0, -0.45)}},
    FOOT_CURVE: {"Type": "CurveVector", "Properties": {"FloatCurves[1]": keys(10)}},
}


def load(path):
    if path not in ASSETS:
        raise FileNotFoundError(path)
    return ASSETS[path]


class TestChassisAnimation(unittest.TestCase):
    def setUp(self):
        for module in (utils, chassis_animation):
            patch = mock.patch.object(module, "asset_path_to_data", side_effect=load)
            patch.start()
            self.addCleanup(patch.stop)
        chassis_animation.ChassisAnimation.objects.clear()

    def siren(self):
        data = {"ClassDefaultObject": ref("/Game/R/ABP_Siren_Chassis.0")}
        with mock.patch.object(utils.logger, "log") as log:
            parsed = chassis_animation.ChassisAnimation("ABP_Siren_Chassis.1", data).to_dict()
        log.assert_not_called()  # no unknown property; the compiler's own are not settings
        return parsed

    def test_own_values_over_the_master(self):
        parsed = self.siren()
        self.assertEqual(parsed["max_foot_speed"], 5000.0)
        self.assertEqual(parsed["walking_pelvis_spring"], {"stiffness": {"X": 5.0, "Y": 5.0, "Z": 5.0}, "mass": {"X": 1.0, "Y": 1.0, "Z": 1.0}})
        self.assertFalse([name for name in parsed if "node" in name or "custom" in name or "uber" in name])

    def test_jump_settings(self):
        parsed = self.siren()
        self.assertEqual(parsed["ground_jump"], {"duration": 1.2, "pelvis_addition": 350.0, "jets_turn_off_time": 1.75,
                                                 "jets_burst_ratio": 0.65, "z_trajectory": {
            "curve_ref": "Curve_Jump_Animation_Float.0", "EditorCurveData": keys(0, -0.45)}})
        self.assertEqual(parsed["in_air_jump"], {**parsed["ground_jump"], "pelvis_addition": 400.0})

    def test_leg_stepping_settings(self):
        parsed = self.siren()
        self.assertEqual(parsed["jetpack_engine_forces_burst_time"], 0.75)
        self.assertEqual(parsed["jetpack_engine_forces_power"], 550.0)
        self.assertEqual(parsed["spread_over_step_phase"], curve(0, 0.05))
        self.assertEqual(parsed["step_end_impact"], {"scale": 1.5, "spread_scale": 0.25})

    def test_vector_curves_merge_per_axis(self):
        self.assertEqual(self.siren()["walking_current_foot_trajectory"], {"x": curve(1, 2), "y": curve(3), "z": curve(7, 8)})

    def test_a_curve_the_chassis_empties_does_not_keep_the_masters_keys(self):
        self.assertEqual(self.siren()["running_current_foot_trajectory"], {"x": curve(5)})

    def test_external_vector_curve_replaces_the_inline_one(self):
        self.assertEqual(self.siren()["running_other_foot_trajectory"], {"curve_ref": "Curve_Foot_Vector.0", "y": curve(10)})

    def test_foot_pairs(self):
        self.assertEqual(self.siren()["foot_pairs"][0]["left"],
                         {"foot_bone": "FootY_L", "knee_pitch_ref_bone": "ThigY_L", "knee_roll_ref_bone": "ThigX_L"})

    def test_rig_of_a_two_legged_chassis_only(self):
        abp = {"ABP": ref("/Game/R/ABP_Siren.1")}
        with mock.patch.dict(SIREN, abp), mock.patch.object(chassis_animation, "p_rig", return_value="CR_Siren_Chassis"):
            self.assertEqual(self.siren()["rig_id"], "CR_Siren_Chassis")
            with mock.patch.dict(SIREN, {"FootPairs": MASTER["FootPairs"] * 2}):
                self.assertNotIn("rig_id", self.siren())

    def test_map_entries_merge_by_key(self):
        half, most = {"current_foot": {"X": 0.5, "Y": 0.5}}, {"current_foot": {"X": 0.75, "Y": 0.75}}
        self.assertEqual(self.siren()["drifting"], {"ratio_threshold": 0.25, "surface_multipliers": {"PhysMat_Ice": half, "PM_Snow": most}})

    def test_unknown_property_is_logged(self):
        with mock.patch.dict(SIREN, {"NewSetting": 1.0}), mock.patch.object(utils.logger, "log") as log:
            chassis_animation.ChassisAnimation("ABP_Siren_Chassis.1", {"ClassDefaultObject": ref("/Game/R/ABP_Siren_Chassis.0")})
        self.assertIn("NewSetting", log.call_args.args[1])


class TestModuleReference(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(utils, "asset_path_to_data", side_effect=load)
        patch.start()
        self.addCleanup(patch.stop)

    def parse(self, name):
        return chassis_animation.p_chassis_animation(ref(f"/Game/M/{name}.5"))

    def test_legged_chassis(self):
        with mock.patch.object(chassis_animation.ChassisAnimation, "create_from_asset") as create:
            self.assertIs(self.parse("BP_Module_Siren_Chassis"), create.return_value.to_ref.return_value)
        self.assertEqual(create.call_args.args[0]["ObjectPath"], "/Game/R/ABP_Siren_Chassis.1")

    def test_none_for_the_monowheel_or_without_an_animation_class(self):
        self.assertIsNone(self.parse("BP_Module_Helios_Chassis"))
        self.assertIsNone(self.parse("NoAnim"))
        self.assertIsNone(chassis_animation.p_chassis_animation(None))

    def test_animation_blueprint_missing_from_the_export_is_an_error(self):
        with mock.patch.object(chassis_animation.logger, "error") as error:
            self.assertIsNone(self.parse("NotExported"))
        error.assert_called_once()


if __name__ == "__main__":
    unittest.main()

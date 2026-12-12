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
from parsers import camera_shake, chassis_animation  # noqa: E402


def ref(path):
    return {"ObjectName": path, "ObjectPath": path}


CURVE = "/Game/TechAnim/Curve_Jump_Animation_Float.0"
KEYS = {"Keys": [{"Time": 0.0, "Value": 0.0}, {"Time": 1.0, "Value": -0.45}]}
JUMP = {"JumpDuration": 1.2, "PelvisJumpAddition": 350.0, "JetpackFXTurnOffTime": 1.75,
        "JumpingZPelvisTrajectory": {"ExternalCurve": ref(CURVE)}}

# Shaped like the 2026-11-05 export: BP_Module_Siren_Chassis's Pelvis component, its animation class and the
# master class it derives from (every two-legged chassis), and BP_CameraShake_LandingLight.
ASSETS = {
    "/Game/M/BP_Module_Siren_Chassis.5": {"Properties": {"AnimClass": ref("/Game/R/ABP_Siren_Chassis.1")}},
    "/Game/M/BP_Module_Wheels_Chassis.5": {"Properties": {"AnimClass": ref("/Game/R/ABP_Wheels_Chassis.1")}},
    "/Game/M/NoAnim.5": {"Properties": {}},
    "/Game/M/NotExported.5": {"Properties": {"AnimClass": ref("/Game/R/ABP_Missing.1")}},
    "/Game/R/ABP_Siren_Chassis.1": {"ClassDefaultObject": ref("/Game/R/ABP_Siren_Chassis.0")},
    "/Game/R/ABP_Siren_Chassis.0": {"Template": ref("/Game/R/ABP_Master_Chassis.0"), "Properties": {"InAirJumpSettings": {"PelvisJumpAddition": 400.0}}},
    "/Game/R/ABP_Master_Chassis.0": {"Properties": {"GroundJumpSettings": JUMP, "InAirJumpSettings": JUMP, "MaxFootSpeed": 5000.0}},
    "/Game/R/ABP_Wheels_Chassis.1": {"ClassDefaultObject": ref("/Game/R/ABP_Wheels_Chassis.0")},
    "/Game/R/ABP_Wheels_Chassis.0": {"Properties": {"MaxFootSpeed": 1.0}},
    CURVE: {"Type": "CurveFloat", "Properties": {"FloatCurve": KEYS}},
    "/Game/S/BP_CameraShake_LandingLight.0": {"ClassDefaultObject": ref("/Game/S/BP_CameraShake_LandingLight.1")},
    "/Game/S/BP_CameraShake_LandingLight.1": {"Properties": {"bSingleInstance": True, "PriorityChangeOverTime": {"EditorCurveData": KEYS},
                                                           "RootShakePattern": ref("/Game/S/BP_CameraShake_LandingLight.2")}},
    "/Game/S/BP_CameraShake_LandingLight.2": {"Type": "CompositeCameraShakePattern", "Properties": {"ChildPatterns": [
        ref("/Game/S/BP_CameraShake_LandingLight.3"), ref("/Game/S/BP_CameraShake_LandingLight.4"), ref("/Game/S/BP_CameraShake_LandingLight.5")]}},
    "/Game/S/BP_CameraShake_LandingLight.3": {"Type": "WaveOscillatorCameraShakePattern", "Properties": {"Pitch": {"Amplitude": -0.8, "Frequency": 1.6}, "Duration": 0.4}},
    "/Game/S/BP_CameraShake_LandingLight.4": {"Type": "PerlinNoiseCameraShakePattern", "Properties": {"Roll": {"Amplitude": 5.0}}},
    "/Game/S/BP_CameraShake_LandingLight.5": {"Type": "SequenceCameraShakePattern", "Properties": {}},
}


def load(path):
    if path == "/Game/R/ABP_Missing.1":
        raise FileNotFoundError(path)
    return ASSETS[path]


class WithAssets(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(utils, "asset_path_to_data", side_effect=load)
        patch.start()
        self.addCleanup(patch.stop)


class TestJumpReaction(WithAssets):
    def parse(self, name):
        return chassis_animation.p_jump_reaction(ref(f"/Game/M/{name}.5"))

    def test_master_values_through_the_template_chain(self):
        parsed = self.parse("BP_Module_Siren_Chassis")
        self.assertEqual(parsed["anim_class"], "ABP_Siren_Chassis")
        self.assertEqual(parsed["ground"]["duration"], 1.2)
        self.assertEqual(parsed["ground"]["pelvis_addition"], 350.0)
        self.assertEqual(parsed["ground"]["z_trajectory"], {"curve_ref": "Curve_Jump_Animation_Float.0", "EditorCurveData": KEYS})
        self.assertNotIn("x_trajectory", parsed["ground"])

    def test_own_value_over_the_master(self):
        in_air = self.parse("BP_Module_Siren_Chassis")["in_air"]
        self.assertEqual((in_air["pelvis_addition"], in_air["duration"]), (400.0, 1.2))

    def test_none_without_jump_settings_or_animation_class(self):
        self.assertIsNone(self.parse("BP_Module_Wheels_Chassis"))
        self.assertIsNone(self.parse("NoAnim"))
        self.assertIsNone(chassis_animation.p_jump_reaction(None))

    def test_animation_blueprint_missing_from_the_export_is_an_error(self):
        with mock.patch.object(chassis_animation.logger, "error") as error:
            self.assertIsNone(self.parse("NotExported"))
        error.assert_called_once()


class TestCameraShake(WithAssets):
    LIGHT = {"CameraShake1P": ref("/Game/S/Unread.0"), "CameraShake3P": ref("/Game/S/BP_CameraShake_LandingLight.0")}

    def test_speeds_and_third_person_shakes(self):
        parsed = camera_shake.p_speed_camera_shakes({"MinSpeedToStartShake": 2400.0, "MinSpeedToStartLightShake": 600.0,
                                                      "CameraShake": self.LIGHT, "CameraLightShake": self.LIGHT})
        self.assertEqual((parsed["min_speed"], parsed["min_speed_light"]), (2400.0, 600.0))
        self.assertEqual(parsed["shake"], parsed["light_shake"])

    def test_composite_is_flattened_in_order_and_unknown_patterns_warn(self):
        with mock.patch.object(camera_shake.logger, "warning") as warning:
            shake = camera_shake.p_camera_shake(self.LIGHT["CameraShake3P"])
        warning.assert_called_once()
        self.assertEqual(shake["id"], "BP_CameraShake_LandingLight")
        self.assertTrue(shake["single_instance"])
        self.assertEqual([p["kind"] for p in shake["patterns"]], ["wave", "perlin"])
        self.assertEqual(shake["patterns"][0]["Pitch"], {"Amplitude": -0.8, "Frequency": 1.6})


if __name__ == "__main__":
    unittest.main()

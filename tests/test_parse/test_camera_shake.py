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
from parsers import camera_shake  # noqa: E402


def ref(path):
    return {"ObjectName": path, "ObjectPath": path}


KEYS = {"Keys": [{"Time": 0.0, "Value": 0.0}, {"Time": 1.0, "Value": -0.45}]}
# Shaped like the 2026-11-05 export: BP_CameraShake_LandingLight.
ASSETS = {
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
    return ASSETS[path]


class WithAssets(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(utils, "asset_path_to_data", side_effect=load)
        patch.start()
        self.addCleanup(patch.stop)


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

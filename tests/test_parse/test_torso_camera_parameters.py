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
from parsers import character_module  # noqa: E402

CURVES = "/Game/Sparrow/Mechanics/SpringArmCurves"


def external(name):
    return {"ExternalCurve": {"ObjectName": f"CurveFloat'{name}'", "ObjectPath": f"{CURVES}/{name}.0"}}


def key(time, value, tangent=0.0):
    return {"InterpMode": "RCIM_Cubic", "TangentMode": "RCTM_User", "TangentWeightMode": "RCTWM_WeightedNone",
            "Time": time, "Value": value, "ArriveTangent": tangent, "ArriveTangentWeight": 0.0,
            "LeaveTangent": tangent, "LeaveTangentWeight": 0.0}


# Shaped like the 2026-11-05 export: BP_Module_Kernel_Torso's (Decker) CameraParameters and
# two of the shared SpringArmCurves assets (keys shortened).
ARM = "Curve_CameraArm3P_ArmLengthPitchModifier_Float"
SOCKET_Z = "Curve_CameraArm3P_ArmSocketOffsetZPitchModifier_Float"
CURVE_ASSETS = {
    f"{CURVES}/{ARM}.0": {"Type": "CurveFloat", "Properties": {"FloatCurve": {"Keys": [key(-75.0, -1600.0), key(0.0, 0.0, 18.995806)]}}},
    f"{CURVES}/{SOCKET_Z}.0": {"Type": "CurveFloat", "Properties": {"FloatCurve": {"Keys": [key(-85.0, 450.0), key(0.0, 0.0, 9.5299)]}}},
}
KERNEL = {
    "Camera3PSide": {
        "bOverrideSocketOffset": True,
        "Camera3PSocketOffset": {"X": 0.0, "Y": 880.0, "Z": -150.0},
        "bOverrideTargetOffset": True,
        "Camera3PTargetOffset": {"X": 0.0, "Y": 0.0, "Z": -160.0},
        "Camera3PArmLengthPitchModifier": external(ARM),
        "Camera3PArmSocketOffsetZPitchModifier": external(SOCKET_Z),
        "Camera3PTargetArmLength": 2000.0,
    },
    "Camera1PLocationOffset": {"X": 0.0, "Y": 0.0, "Z": 50.0},
}


class TestTorsoCameraParameters(unittest.TestCase):
    def parse(self, data):
        with mock.patch.object(utils, "asset_path_to_data", side_effect=lambda path: CURVE_ASSETS[path]):
            return character_module.p_camera_parameters(data)

    def test_side_rig_offsets_and_arm(self):
        side = self.parse(KERNEL)["side"]
        self.assertEqual(side["socket_offset"], {"X": 0.0, "Y": 880.0, "Z": -150.0})
        self.assertEqual(side["target_offset"], {"X": 0.0, "Y": 0.0, "Z": -160.0})
        self.assertEqual(side["target_arm_length"], 2000.0)
        self.assertTrue(side["override_socket_offset"])
        self.assertTrue(side["override_target_offset"])

    def test_external_curves_are_inlined_as_editor_curve_data(self):
        side = self.parse(KERNEL)["side"]
        arm = side["arm_length_pitch_modifier"]
        self.assertEqual(arm["curve_ref"], f"{ARM}.0")
        self.assertEqual([k["Value"] for k in arm["EditorCurveData"]["Keys"]], [-1600.0, 0.0])
        socket_z = side["arm_socket_offset_z_pitch_modifier"]
        self.assertEqual(socket_z["EditorCurveData"]["Keys"][0]["Time"], -85.0)

    def test_first_person_offset(self):
        self.assertEqual(self.parse(KERNEL)["first_person_location_offset"], {"X": 0.0, "Y": 0.0, "Z": 50.0})

    def test_inline_curve_kept(self):
        inline = {"EditorCurveData": {"Keys": [key(0.0, 1.0)]}}
        parsed = self.parse({"Camera3PCentral": {"Camera3PArmLengthPitchModifier": inline}})
        self.assertEqual(parsed["central"]["arm_length_pitch_modifier"], inline)

    def test_curve_without_data_raises(self):
        with self.assertRaises(ValueError):
            self.parse({"Camera3PSide": {"Camera3PArmLengthPitchModifier": {}}})


if __name__ == "__main__":
    unittest.main()

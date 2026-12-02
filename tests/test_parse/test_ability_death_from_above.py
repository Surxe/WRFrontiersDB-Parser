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
# See test_ability_weapon_hoist.py: 'parse' must be the src/parse package
if not hasattr(sys.modules.get('parse'), '__path__'):
    parse_pkg = types.ModuleType('parse')
    parse_pkg.__path__ = [parse_path]
    sys.modules['parse'] = parse_pkg
sys.path.insert(0, src_path)
sys.path.insert(0, parse_path)

from parsers import ability as ability_parser  # noqa: E402

DASH_PATH = "/Game/Abilities/BP_Ability_Dash.BP_Ability_Dash_C"
CAMERA_PATH = "/Game/Abilities/BP_CameraShake.0"

EXPORT = {
    DASH_PATH: {"ClassDefaultObject": {"ObjectPath": "/Game/Abilities/BP_Ability_Dash.1"}},
    "/Game/Abilities/BP_Ability_Dash.1": {"Properties": {"Name": "name data"}},
    CAMERA_PATH: {"ClassDefaultObject": {"ObjectPath": "/Game/Abilities/BP_CameraShake.1"}},
    "/Game/Abilities/BP_CameraShake.1": {"Properties": {
        "bSingleInstance": True,
        "RootShakePattern": {"ObjectPath": "/Game/Abilities/BP_CameraShake.2"},
    }},
    "/Game/Abilities/BP_CameraShake.2": {"Properties": {
        "ChildPatterns": [{"ObjectPath": "/Game/Abilities/BP_CameraShake.3"}],
    }},
    "/Game/Abilities/BP_CameraShake.3": {"Properties": {
        "Pitch": {"Amplitude": -0.5, "InitialOffsetType": "EInitialWaveOscillatorOffsetType::Zero"},
        "Duration": 0.5,
    }},
}


def fake_asset_to_data(asset):
    return EXPORT[asset.get("ObjectPath") or asset["AssetPathName"]]


class TestAbilityDeathFromAbove(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(ability_parser, "asset_to_data", fake_asset_to_data)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_blocked_abilities_create_no_ability(self):
        ability = ability_parser.Ability.__new__(ability_parser.Ability)
        with mock.patch.object(ability_parser, "parse_localization", lambda name: f"parsed {name}"), \
                mock.patch.object(ability_parser.Ability, "create_from_asset_path") as create:
            blocked = ability._p_blocked_abilities([{"AssetPathName": DASH_PATH}])
        self.assertEqual(blocked, [{"class_id": "BP_Ability_Dash", "name": "parsed name data"}])
        create.assert_not_called()

    def test_camera_shake_follows_patterns(self):
        self.assertEqual(ability_parser.p_camera_shake({"ObjectPath": CAMERA_PATH}), {
            "bSingleInstance": True,
            "RootShakePattern": {"ChildPatterns": [
                {"Pitch": {"Amplitude": -0.5, "InitialOffsetType": "Zero"}, "Duration": 0.5},
            ]},
        })


if __name__ == "__main__":
    unittest.main()

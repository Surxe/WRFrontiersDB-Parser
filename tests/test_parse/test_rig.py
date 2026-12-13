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

from parsers import rig  # noqa: E402


def transform(x=0.0):
    return {"Rotation": {"X": 0.0, "Y": 0.0, "Z": 0.0, "W": 1.0, "IsNormalized": True, "Size": 1.0, "SizeSquared": 1.0},
            "Translation": {"X": x, "Y": 0.0, "Z": 0.0}, "Scale3D": {"X": 1.0, "Y": 1.0, "Z": 1.0}}


def pose(x=0.0):
    both = {"Local": {"Transform": transform(x), "bDirty": False}, "Global": {"Transform": transform(x), "bDirty": False}}
    return {"Initial": both, "Current": both}


def struct(name):
    return {"ObjectName": f"Class'{name}'", "ObjectPath": "/Script/X"}


def description(name, value_type, value_struct=None, arrays=0):
    return {"Name": name, "ValueType": f"EPropertyBagPropertyType::{value_type}",
            "ValueTypeObject": struct(value_struct) if value_struct else None,
            "ContainerTypes": {"Types": ["EPropertyBagContainerType::Array"] * arrays}}


WEIGHT = {"Location": 1.0, "Rotation": 1.0, "Scale": 1.0}
NO_LIMIT = {"bMinimum": False, "bMaximum": False}


def exports():
    """A rig of one bone and one float control; its program copies a variable's field and runs one function."""
    main = {"Type": 1, "Name": "FootY_L"}
    control = {"Parents": [{"Key": main, "InitialWeight": WEIGHT, "Weight": WEIGHT}], "Offset": pose(3.0),
               "Settings": {"ControlType": 1, "bUsePreferredRotationOrder": False, "LimitEnabled": [{"bMinimum": True, "bMaximum": True}],
                            "MinimumValue": {"Float00": 0.0}, "MaximumValue": {"Float00": 100.0}}}
    return [
        {"Type": "RigVMBlueprintGeneratedClass", "Name": "CR_T_Chassis_C", "ChildProperties": [
            {"Type": "BoolProperty", "Name": "InAir"},
            {"Type": "StructProperty", "Name": "AnimPropertis", "Struct": struct("SChassisAnimProperties")},
            {"Type": "ArrayProperty", "Name": "Knees", "Inner": {"Type": "StructProperty", "Struct": struct("RigElementKey")}}]},
        {"Type": "CR_T_Chassis_C", "Name": "Default__CR_T_Chassis_C", "Properties": {"InAir": True}},
        {"Type": "RigHierarchy", "Name": "DynamicHierarchy", "Nulls": {}, "Controls": {"Spread": control}, "Elements": [
            {"LoadedKey": {"Type": 4, "Name": "Spread"}, "PoseStorage": pose()},
            {"LoadedKey": main, "ParentKey": {"Type": 0, "Name": "None"}, "PoseStorage": pose(5.0)}]},
        {"Type": "RigVM", "Name": "ControlRig_VM",
         "ExternalPropertyPathDescriptions": [{"SegmentPath": "Foot_L"}],
         "FunctionNamesStorage": ["FRigUnit_GetTransform::Execute"],
         "LiteralMemoryStorage": {"PropertyPathDescriptions": [{"SegmentPath": "Name"}], "PropertyDescs": [description("Key", "Struct", "RigElementKey"), description("Zero", "Double")]},
         "LiteralMemoryValues": {"Key": {"Type": "ERigElementType::First", "Name": "FootY_L"}, "Zero": 0.0},
         "DefaultWorkMemoryStorage": {"PropertyPathDescriptions": [{"SegmentPath": "Translation.Z"}], "PropertyDescs": [
             description("T", "Struct", "Transform"), description("F", "Float"), description("C", "Struct", "CachedRigElement", arrays=1),
             description("E", "Enum", "ERigVMTransformSpace")]},
         "DefaultWorkMemoryValues": {"T": transform(), "F": 0.0, "C": [{"Index": 65535}], "E": "ERigVMTransformSpace::GlobalSpace"},
         "ByteCodeStorage": {
             "Entries": ['(Name="Construction")', '(Name="Forwards Solve",InstructionIndex=1)'],
             "BranchInfos": [{"Index": 0, "Label": "True", "InstructionIndex": 2, "ArgumentIndex": 1, "FirstInstruction": 0, "LastInstruction": 0}],
             "Instructions": [
                 {"OpCode": 68, "Source": {"MemoryType": 2, "RegisterIndex": 1, "RegisterOffset": 0},
                  "Target": {"MemoryType": 0, "RegisterIndex": 0, "RegisterOffset": 65535}},
                 {"OpCode": 101, "FunctionIndex": 0, "PredicateCount": 0,
                  "Arguments": [{"MemoryType": 1, "RegisterIndex": 0, "RegisterOffset": 65535}]},
                 {"OpCode": 80}]}},
    ]


def program(data):
    return rig.rig_program("CR_T_Chassis", "/Game/CR_T_Chassis.0", data)


class TestRigProgram(unittest.TestCase):
    def test_hierarchy(self):
        control, bone = program(exports())["elements"]
        self.assertEqual(bone, {"type": "bone", "name": "FootY_L", "parent": -1, "pose": [5, 0, 0, 0, 0, 0, 1, 1, 1, 1]})
        self.assertEqual(control["parent"], 1)
        self.assertEqual(control["control"], {"type": "float", "offset": [3, 0, 0, 0, 0, 0, 1, 1, 1, 1], "min": 0.0, "max": 100.0})

    def test_memory_and_variables(self):
        parsed = program(exports())
        self.assertEqual(parsed["input"], "AnimPropertis")
        self.assertEqual(parsed["variables"], [{"name": "InAir", "type": "Bool", "value": True},
                                               {"name": "AnimPropertis", "type": "SChassisAnimProperties"},
                                               {"name": "Knees", "type": "RigElementKey[]"}])
        self.assertEqual(parsed["literals"], [{"type": "RigElementKey", "value": "bone:FootY_L"}, {"type": "Double", "value": 0.0}])
        self.assertEqual(parsed["work"], [{"type": "Transform", "value": [0, 0, 0, 0, 0, 0, 1, 1, 1, 1]}, {"type": "Float"},
                                          {"type": "CachedRigElement[]"}, {"type": "ERigVMTransformSpace", "value": "GlobalSpace"}])

    def test_program(self):
        parsed = program(exports())
        self.assertEqual(parsed["instructions"], [[68, [2, 1, 0], [0, 0]], [101, 0, [1, 0]], [80]])
        self.assertEqual(parsed["branches"], [["True", 2, 1, 0, 0]])
        self.assertEqual(parsed["entries"], {"Construction": 0, "Forwards Solve": 1})
        self.assertEqual((parsed["paths"], parsed["literal_paths"], parsed["variable_paths"]), (["Translation.Z"], ["Name"], ["Foot_L"]))

    def test_what_the_site_cannot_run_is_an_error(self):
        data = exports()
        data[3]["ByteCodeStorage"]["Instructions"][2]["OpCode"] = 69
        with self.assertRaisesRegex(rig.RigError, "opcode 69"):
            program(data)
        data = exports()
        data[2]["Controls"]["Spread"]["Parents"] *= 2
        with self.assertRaisesRegex(rig.RigError, "several or weighted parents"):
            program(data)

    def test_an_export_without_the_memory_values_is_an_error(self):
        data = exports()
        del data[3]["LiteralMemoryValues"]
        with self.assertRaisesRegex(rig.RigError, "no RigVM memory values"):
            program(data)


class TestParseRigs(unittest.TestCase):
    def run_parse(self, data):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as out, mock.patch.dict(rig.rig_paths, {"CR_T_Chassis": "/Game/CR_T_Chassis.0"}, clear=True), \
                mock.patch.object(rig, "OPTIONS", types.SimpleNamespace(output_dir=out)), \
                mock.patch.object(rig, "asset_path_to_file_path", return_value=""), \
                mock.patch.object(rig, "get_json_data", return_value=data), mock.patch.object(rig.logger, "error") as error:
            rig.parse_rigs()
            files = os.listdir(os.path.join(out, "Rigs"))
            if files:
                with open(os.path.join(out, "Rigs", files[0]), encoding="utf-8") as f:
                    self.assertEqual(json.load(f)["id"], "CR_T_Chassis")
            return files, [call.args[0] for call in error.call_args_list]

    def test_written(self):
        self.assertEqual(self.run_parse(exports()), (["CR_T_Chassis.json"], []))

    def test_an_unknown_function_is_logged_as_an_error(self):
        data = exports()
        data[3]["FunctionNamesStorage"] = ["FRigUnit_New::Execute"]
        files, errors = self.run_parse(data)
        self.assertEqual(files, ["CR_T_Chassis.json"])
        self.assertIn("FRigUnit_New", errors[0])

    def test_an_unreadable_rig_is_logged_as_an_error(self):
        data = exports()
        data[3]["ByteCodeStorage"]["Instructions"][0]["OpCode"] = 1
        files, errors = self.run_parse(data)
        self.assertEqual((files, len(errors)), ([], 1))


if __name__ == "__main__":
    unittest.main()

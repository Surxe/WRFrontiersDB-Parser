# Add parent dirs to sys path
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

"""A chassis's Control Rig (CR_<Robot>_Chassis) as one compact program file, for the movement simulator.

The game poses a chassis's legs with its Control Rig: a bytecode program (a RigVM) that runs each
frame over a hierarchy of bones and controls. The Site interprets it, so this file holds the program
as the game ships it, without interpreting it:

    <output_dir>/Rigs/<CR name>.json
    {
      "version", "id", "source",
      "input": "AnimProperties",        # the variable the animation Blueprint sets each frame
      "elements": [ {type: "bone"|"null"|"control", name, parent: index|-1, pose: transform,
                     control?: {type, offset: transform, min?, max?}} ],   # initial pose, local
      "variables": [ {name, type, value?} ],
      "literals":  [ {type, value} ],
      "work":      [ {type, value?} ],  # no value: zero, or empty
      "paths":          [ "Translation.Z", ... ],  # sub-field paths of work memory operands
      "literal_paths":  [ ... ],                   # of literal operands
      "variable_paths": [ "Foot_L", ... ],         # and of variable operands
      "functions": [ "FRigUnit_GetTransform", ... ],
      "instructions": [ [opcode, ...] ],  # see _instruction
      "branches":  [ [label, instruction, argument, first, last] ],
      "entries":   { "Construction": 0, "Forwards Solve": 29 }
    }

An operand is [memory, register] or [memory, register, path]; memory 0 is work, 1 literals, 2 variables.
A transform is [x, y, z, qx, qy, qz, qw, sx, sy, sz], a quaternion [x, y, z, w], a vector [x, y, z], a
rotator [pitch, yaw, roll], an element key "bone:FootY_L", an enum its value's name. Other structs keep their
fields. Coordinates are Unreal's (cm, component space).

The Site implements the opcodes and functions listed here. Any other one is an error in the log:
the patch that adds it needs a Site change before the legs of that chassis can be drawn.
"""

import json
import re

from loguru import logger
from utils import OPTIONS, asset_to_asset_path, asset_to_data, asset_path_to_file_path, get_json_data, path_to_file_name

RIG_FILE_VERSION = 1

EXECUTE, ZERO, COPY, JUMP_FORWARD, JUMP_BACKWARD = 101, 65, 68, 74, 75
EXIT, BEGIN_BLOCK, END_BLOCK, JUMP_TO_BRANCH, RUN_INSTRUCTIONS = 80, 81, 82, 100, 102

# What the Site's interpreter implements (src/scripts/movement/rules/mesh_pose/rig), without "::Execute".
KNOWN_FUNCTIONS = frozenset("""
DISPATCH_RigVMDispatch_ArrayAppend DISPATCH_RigVMDispatch_ArrayGetAtIndex DISPATCH_RigVMDispatch_ArrayGetNum
DISPATCH_RigVMDispatch_ArrayIterator DISPATCH_RigVMDispatch_BreakStruct DISPATCH_RigVMDispatch_Constant
DISPATCH_RigVMDispatch_CoreEquals DISPATCH_RigVMDispatch_If
FRigUnit_AimConstraintLocalSpaceOffset FRigUnit_AimItem FRigUnit_BeginExecution FRigUnit_CollectionNameSearchArray
FRigUnit_GetControlFloat FRigUnit_GetControlRotator FRigUnit_GetRelativeTransformForItem FRigUnit_GetTransform
FRigUnit_HierarchyGetParent FRigUnit_InverseExecution FRigUnit_OffsetTransformForItem FRigUnit_ParentConstraint
FRigUnit_PrepareForExecution FRigUnit_ProjectTransformToNewParent FRigUnit_SetControlFloat FRigUnit_SetControlRotator
FRigUnit_SetControlVector FRigUnit_SetRotation FRigUnit_SetScale FRigUnit_SetTransform FRigUnit_SetTransformItemArray
FRigUnit_SetTranslation FRigUnit_SpringInterpQuaternionV2 FRigUnit_SpringInterpV2 FRigUnit_SpringInterpVectorV2
FRigUnit_TwoBoneIKSimplePerItem
FRigVMFunction_AlphaInterp FRigVMFunction_AnimEasing FRigVMFunction_AnimEvalRichCurve FRigVMFunction_ControlFlowBranch
FRigVMFunction_DebugLineNoSpace FRigVMFunction_DebugTransformMutableNoSpace FRigVMFunction_MathBoolOr
FRigVMFunction_MathDoubleAbs FRigVMFunction_MathDoubleAdd FRigVMFunction_MathDoubleClamp FRigVMFunction_MathDoubleDiv
FRigVMFunction_MathDoubleIsNearlyZero FRigVMFunction_MathDoubleLess FRigVMFunction_MathDoubleMax
FRigVMFunction_MathDoubleMul FRigVMFunction_MathDoubleRemap FRigVMFunction_MathDoubleSqrt FRigVMFunction_MathDoubleSub
FRigVMFunction_MathFloatAdd FRigVMFunction_MathFloatClamp FRigVMFunction_MathFloatDiv FRigVMFunction_MathFloatGreater
FRigVMFunction_MathFloatLess FRigVMFunction_MathFloatMake FRigVMFunction_MathFloatMul FRigVMFunction_MathFloatRemap
FRigVMFunction_MathFloatSub FRigVMFunction_MathIntGreater FRigVMFunction_MathIntLess FRigVMFunction_MathQuaternionFromEuler
FRigVMFunction_MathQuaternionFromRotator FRigVMFunction_MathQuaternionFromRotatorV2
FRigVMFunction_MathQuaternionFromTwoVectors FRigVMFunction_MathQuaternionInverse FRigVMFunction_MathQuaternionMul
FRigVMFunction_MathQuaternionRotateVector FRigVMFunction_MathQuaternionToEuler FRigVMFunction_MathTransformMake
FRigVMFunction_MathTransformTransformVector FRigVMFunction_MathVectorAdd FRigVMFunction_MathVectorClampLength
FRigVMFunction_MathVectorDistance FRigVMFunction_MathVectorFloor FRigVMFunction_MathVectorLength
FRigVMFunction_MathVectorLengthSquared FRigVMFunction_MathVectorMake FRigVMFunction_MathVectorScale
FRigVMFunction_MathVectorSub FRigVMFunction_MathVectorUnit FRigVMFunction_Sequence FRigVMFunction_TimeOffsetFloat
""".split())

ELEMENT_TYPES = {1: "bone", 2: "null", 4: "control"}
CONTROL_TYPES = {1: "float", 4: "position", 6: "rotator", 7: "transform", 9: "euler_transform"}
# UE's ERigElementType names; First is an alias of Bone, and Null was called Space.
ELEMENT_TYPE_NAMES = {"None": "none", "First": "bone", "Bone": "bone", "Null": "null", "Space": "null", "Control": "control"}
# State the VM fills itself, so only its type matters.
STATE_STRUCTS = ("CachedRigElement", "RigVMInstructionSetExecuteState")
# The struct type of the variable the native animation instance fills.
INPUT_STRUCT = "SChassisAnimProperties"

rig_paths: dict[str, str] = {}  # rig id -> its object path; filled by p_rig, written by parse_rigs


class RigError(ValueError):
    """The rig does something this parser or the Site does not support."""


def p_rig(animation_blueprint: dict):
    """A chassis animation class's "ABP" (the linked animation graph) to its Control Rig's id, e.g. "CR_Loki_Chassis"."""
    defaults = asset_to_data(asset_to_data(animation_blueprint)["ClassDefaultObject"])
    rig_class = defaults["Properties"]["AnimGraphNode_ControlRig"]["ControlRigClass"]
    path = asset_to_asset_path(rig_class)
    rig_id = path_to_file_name(path)
    if not os.path.exists(asset_path_to_file_path(path)):
        logger.error(f"Control Rig {path} is not in the export (an Exporter that skips CR_ assets?): no rig_id")
        return None
    rig_paths[rig_id] = path
    return rig_id


def parse_rigs() -> int:
    """Write every rig the parsed chassis animations name. Returns the count."""
    out_dir = os.path.join(OPTIONS.output_dir, "Rigs")
    os.makedirs(out_dir, exist_ok=True)
    written = 0
    for rig_id, path in sorted(rig_paths.items()):
        try:
            program = rig_program(rig_id, path, get_json_data(asset_path_to_file_path(path)))
        except (RigError, KeyError) as e:
            logger.error(f"Control Rig {rig_id} could not be parsed, so its chassis has no leg animation: {type(e).__name__}: {e}")
            continue
        unknown = sorted(set(program["functions"]) - KNOWN_FUNCTIONS)
        if unknown:
            logger.error(f"Control Rig {rig_id} uses functions the Site does not implement: {', '.join(unknown)}")
        with open(os.path.join(out_dir, f"{rig_id}.json"), "w", encoding="utf-8") as f:
            json.dump(program, f, separators=(",", ":"))
        written += 1
    logger.info(f"Wrote {written} Control Rig programs to {out_dir}")
    return written


def rig_program(rig_id: str, path: str, exports: list) -> dict:
    vm = next(e for e in exports if e["Type"] == "RigVM")
    if "LiteralMemoryValues" not in vm:
        raise RigError("the export has no RigVM memory values (an Exporter older than WRFrontiersDB-CUE4Parse #12?)")
    rig_class = next(e for e in exports if e["Name"] == f"{rig_id}_C")
    defaults = next(e for e in exports if e["Name"] == f"Default__{rig_id}_C")
    hierarchy = next(e for e in exports if e["Type"] == "RigHierarchy")
    byte_code = vm["ByteCodeStorage"]
    variables = _variables(rig_class["ChildProperties"], defaults["Properties"])
    return {
        "version": RIG_FILE_VERSION,
        "id": rig_id,
        "source": path,
        "input": _input_variable(variables),
        "elements": _elements(hierarchy),
        "variables": variables,
        "literals": _memory(vm["LiteralMemoryStorage"], vm["LiteralMemoryValues"], keep_zero=True),
        "work": _memory(vm["DefaultWorkMemoryStorage"], vm["DefaultWorkMemoryValues"], keep_zero=False),
        "paths": [p["SegmentPath"] for p in vm["DefaultWorkMemoryStorage"]["PropertyPathDescriptions"]],
        "literal_paths": [p["SegmentPath"] for p in vm["LiteralMemoryStorage"]["PropertyPathDescriptions"]],
        "variable_paths": [p["SegmentPath"] for p in vm["ExternalPropertyPathDescriptions"]],
        "functions": [name.split("::")[0] for name in vm["FunctionNamesStorage"]],
        "instructions": [_instruction(i) for i in byte_code["Instructions"]],
        "branches": [[b["Label"], b["InstructionIndex"], b["ArgumentIndex"], b["FirstInstruction"], b["LastInstruction"]]
                     for b in byte_code["BranchInfos"]],
        "entries": dict(_entry(e) for e in byte_code["Entries"]),
    }


# ---------------- the hierarchy ----------------

def _elements(hierarchy: dict) -> list:
    """Every element with its initial pose. The stored current pose is checked to be the same: a run starts from it."""
    keys = [(e["LoadedKey"]["Type"], e["LoadedKey"]["Name"]) for e in hierarchy["Elements"]]
    index = {key: i for i, key in enumerate(keys)}
    elements = []
    for (element_type, name), element in zip(keys, hierarchy["Elements"]):
        if element_type not in ELEMENT_TYPES:
            raise RigError(f"element {name} has the unsupported type {element_type}")
        kind = ELEMENT_TYPES[element_type]
        initial, current = element["PoseStorage"]["Initial"]["Local"], element["PoseStorage"]["Current"]["Local"]
        if initial["bDirty"] or current["bDirty"]:
            raise RigError(f"{kind} {name} has no stored local pose")
        pose = _transform(initial["Transform"])
        if any(abs(a - b) > 1e-3 for a, b in zip(pose, _transform(current["Transform"]))):
            raise RigError(f"{kind} {name}: its current pose is not its initial pose")
        own = {} if kind == "bone" else hierarchy["Nulls" if kind == "null" else "Controls"][name]
        parent = element["ParentKey"] if kind == "bone" else _single_parent(name, own["Parents"])
        parent_key = (parent["Type"], parent["Name"]) if parent and parent["Type"] else None
        if parent_key and parent_key not in index:
            raise RigError(f"{kind} {name}: its parent {parent_key} is not in the rig")
        entry = {"type": kind, "name": name, "parent": index[parent_key] if parent_key else -1, "pose": pose}
        if kind == "control":
            entry["control"] = _control(name, own)
        elements.append(entry)
    return elements


def _single_parent(name: str, parents: list):
    if not parents:
        return None
    if len(parents) > 1 or any(w != 1 for key in ("InitialWeight", "Weight") for w in parents[0][key].values()):
        raise RigError(f"element {name} has several or weighted parents")
    return parents[0]["Key"]


def _control(name: str, control: dict) -> dict:
    settings = control["Settings"]
    kind = CONTROL_TYPES.get(settings["ControlType"])
    if kind is None:
        raise RigError(f"control {name} has the unsupported type {settings['ControlType']}")
    if settings["bUsePreferredRotationOrder"]:
        raise RigError(f"control {name} has a preferred rotation order")
    if control["Offset"]["Initial"]["Local"]["bDirty"]:
        raise RigError(f"control {name} has no stored local offset")
    parsed = {"type": kind, "offset": _transform(control["Offset"]["Initial"]["Local"]["Transform"])}
    limits = settings["LimitEnabled"]
    if any(limit["bMinimum"] or limit["bMaximum"] for limit in limits):
        if kind != "float":
            raise RigError(f"control {name} has limits on a {kind}")
        if limits[0]["bMinimum"]:
            parsed["min"] = settings["MinimumValue"]["Float00"]
        if limits[0]["bMaximum"]:
            parsed["max"] = settings["MaximumValue"]["Float00"]
    return parsed


# ---------------- the memory ----------------

def _variables(properties: list, defaults: dict) -> list:
    variables = []
    for prop in properties:
        variable = {"name": prop["Name"], "type": _property_type(prop)}
        if prop["Name"] in defaults:
            variable["value"] = _value(defaults[prop["Name"]])
        variables.append(variable)
    return variables


def _input_variable(variables: list) -> str:
    """The rigs spell it AnimProperties, Anim_Properties, AnimPropertis, ...; the type is always the same."""
    names = [v["name"] for v in variables if v["type"] == INPUT_STRUCT and "delta" not in v["name"]]
    if len(names) != 1:
        raise RigError(f"expected one {INPUT_STRUCT} variable, got {names}")
    return names[0]


def _property_type(prop: dict) -> str:
    if prop["Type"] == "ArrayProperty":
        return _property_type(prop["Inner"]) + "[]"
    if prop["Type"] == "StructProperty":
        return _object_name(prop["Struct"])
    return prop["Type"].removesuffix("Property")


def _memory(storage: dict, values: dict, keep_zero: bool) -> list:
    descriptions = storage["PropertyDescs"]
    if [d["Name"] for d in descriptions] != list(values):
        raise RigError("the memory's values do not match its property list")
    memory = []
    for description in descriptions:
        struct = _object_name(description["ValueTypeObject"]) if description["ValueTypeObject"] else None
        base = struct or description["ValueType"].split("::")[-1]
        entry = {"type": base + "[]" * len(description["ContainerTypes"]["Types"] or [])}
        if struct not in STATE_STRUCTS:
            value = _value(values[description["Name"]])
            if keep_zero or not _is_zero(value):
                entry["value"] = value
        memory.append(entry)
    return memory


def _object_name(ref: dict) -> str:
    """"Class'RigElementKey'" -> RigElementKey"""
    return ref["ObjectName"].split("'")[1]


def _value(value):
    """A value as the file stores it (see the module docstring)."""
    if isinstance(value, list):
        return [_value(v) for v in value]
    if isinstance(value, str):
        return value.split("::")[-1]
    if not isinstance(value, dict):
        return value
    keys = value.keys()
    if "Translation" in keys and "Scale3D" in keys:
        return _transform(value)
    if keys >= {"X", "Y", "Z", "W"}:
        return [value[k] for k in "XYZW"]
    if keys == {"X", "Y", "Z"}:
        return [value[k] for k in "XYZ"]
    if keys == {"Pitch", "Yaw", "Roll"}:
        return [value["Pitch"], value["Yaw"], value["Roll"]]
    if keys == {"Type", "Name"}:
        return f'{ELEMENT_TYPE_NAMES[value["Type"].split("::")[-1]]}:{value["Name"]}'
    return {key: _value(v) for key, v in value.items()}


def _is_zero(value) -> bool:
    if isinstance(value, list):
        return all(_is_zero(v) for v in value)
    return value in (0, "None", "none:None") or value is None


def _transform(t: dict) -> list:
    return [*(t["Translation"][k] for k in "XYZ"), *(t["Rotation"][k] for k in "XYZW"), *(t["Scale3D"][k] for k in "XYZ")]


# ---------------- the program ----------------

def _operand(operand: dict) -> list:
    memory, register, path = operand["MemoryType"], operand["RegisterIndex"], operand["RegisterOffset"]
    if memory not in (0, 1, 2):
        raise RigError(f"operand in the unsupported memory {memory}")
    return [memory, register] if path == 0xFFFF else [memory, register, path]


def _instruction(instruction: dict) -> list:
    """[opcode, ...]: EXECUTE function, operands...; ZERO operand; COPY source, target; JUMP_* distance;
    JUMP_TO_BRANCH operand, first branch; RUN_INSTRUCTIONS state operand, first, last; BEGIN_BLOCK count, index."""
    op = instruction["OpCode"]
    if op == EXECUTE:
        if instruction["PredicateCount"]:
            raise RigError("an instruction has predicates")
        return [op, instruction["FunctionIndex"], *map(_operand, instruction["Arguments"])]
    if op == COPY:
        return [op, _operand(instruction["Source"]), _operand(instruction["Target"])]
    if op == ZERO:
        return [op, _operand(instruction["Arg"])]
    if op in (JUMP_FORWARD, JUMP_BACKWARD):
        return [op, instruction["InstructionIndex"]]
    if op == JUMP_TO_BRANCH:
        return [op, _operand(instruction["Arg"]), instruction["FirstBranchInfoIndex"]]
    if op == RUN_INSTRUCTIONS:
        return [op, _operand(instruction["Arg"]), instruction["StartInstruction"], instruction["EndInstruction"]]
    if op == BEGIN_BLOCK:
        return [op, _operand(instruction["ArgA"]), _operand(instruction["ArgB"])]
    if op in (EXIT, END_BLOCK):
        return [op]
    raise RigError(f"unknown RigVM opcode {op}")


def _entry(text: str) -> tuple[str, int]:
    """'(Name="Forwards Solve",InstructionIndex=29)' -> ("Forwards Solve", 29); a missing index is 0."""
    match = re.fullmatch(r'\(Name="([^"]+)"(?:,InstructionIndex=(\d+))?\)', text)
    if not match:
        raise RigError(f"unreadable entry {text}")
    return match[1], int(match[2] or 0)

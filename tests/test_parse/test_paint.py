import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

os.environ['SHOULD_PARSE'] = 'false'
os.environ.setdefault('EXPORT_DIR', '/tmp/test_export')
os.environ.setdefault('OUTPUT_DIR', '/tmp/test_output')

src_path = os.path.join(os.path.dirname(__file__), '..', '..', 'src')
parse_path = os.path.join(src_path, 'parse')
if not hasattr(sys.modules.get('parse'), '__path__'):
    parse_pkg = types.ModuleType('parse')
    parse_pkg.__path__ = [parse_path]
    sys.modules['parse'] = parse_pkg
sys.path.insert(0, src_path)
sys.path.insert(0, parse_path)

from parsers import paint  # noqa: E402
from parsers.model_render import id_mask_indices  # noqa: E402


def _scalar(name, value):
    return {'ParameterInfo': {'Name': name}, 'ParameterValue': value}


def _vector(name, hex_value):
    return {'ParameterInfo': {'Name': name}, 'ParameterValue': {'R': 0, 'G': 0, 'B': 0, 'A': 1, 'Hex': hex_value}}


def _texture(name, path):
    return {'ParameterInfo': {'Name': name}, 'ParameterValue': {'ObjectPath': path}}


class TestIdMask(unittest.TestCase):
    def test_colors_map_to_sub_materials(self):
        colors = {
            (0, 0, 0): 0, (0, 255, 255): 1, (255, 0, 255): 2, (255, 0, 0): 3,
            (0, 255, 0): 4, (0, 0, 255): 5, (255, 255, 0): 6, (255, 255, 255): 7,
        }
        rgb = np.array([list(colors)], dtype=np.uint8)
        np.testing.assert_array_equal(id_mask_indices(rgb)[0], list(colors.values()))

    def test_compression_noise_rounds_to_the_nearest_color(self):
        rgb = np.array([[[250, 12, 3], [7, 140, 251]]], dtype=np.uint8)
        np.testing.assert_array_equal(id_mask_indices(rgb)[0], [3, 1])


class TestCustomizationSubMaterials(unittest.TestCase):
    def test_reads_params_in_order(self):
        entry = lambda color, metal: {'CustomizationParams': {
            'VectorParams': [{'Key': 'Color', 'Value': {'Hex': color}}],
            'ScalarParams': [{'Key': 'Metalness', 'Value': metal}, {'Key': 'Roughness', 'Value': 0.25},
                             {'Key': 'Emissive', 'Value': 0.0}]}}
        props = {'SubMaterialContainers': [{'SubMaterials': [entry('aabbcc', 0.0), entry('112233', 1.0)]}]}
        self.assertEqual(paint.customization_sub_materials(props), [
            {'color': 'AABBCC', 'metalness': 0.0, 'roughness': 0.25, 'emissive': 0.0},
            {'color': '112233', 'metalness': 1.0, 'roughness': 0.25, 'emissive': 0.0},
        ])

    def test_default_material_has_none(self):
        self.assertEqual(paint.customization_sub_materials({}), [])


class TestResolveMaterial(unittest.TestCase):
    """A part MI -> its parent MI -> M_Robot, as the export lays them out."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.files = {}

    def tearDown(self):
        self.temp_dir.cleanup()

    def _write(self, asset_path, obj):
        file_path = os.path.join(self.temp_dir.name, asset_path.split('.')[0].lstrip('/') + '.json')
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        with open(file_path, 'w') as f:
            json.dump([obj], f)
        self.files[asset_path.split('.')[0]] = file_path

    def _resolve(self, asset_path):
        to_file = lambda path: self.files.get(path.split('.')[0], '/nonexistent.json')
        with mock.patch.object(paint, 'asset_path_to_file_path', to_file), \
                mock.patch.object(paint, 'resolve_path_case_insensitive', lambda p: p):
            return paint.resolve_material(asset_path)

    def test_paint_merges_the_parent_chain(self):
        self._write('/Game/Sparrow/Art/Robots/X/MI_X.0', {'Type': 'MaterialInstanceConstant', 'Name': 'MI_X', 'Properties': {
            'Parent': {'ObjectPath': '/Game/Sparrow/Art/TechnicalMaterials/RobotDamagable/M_Robot.0'},
            'ScalarParameterValues': [_scalar('Mat1_Metalness', 1.0), _scalar('BaseColorAOStrength', 0.5)],
            'VectorParameterValues': [_vector('Mat1_Color', '969A99')],
            'TextureParameterValues': [_texture('Mask_ID_RGB', '/Game/Sparrow/Art/Robots/X/Masks/T_X_M_ID.0'),
                                       _texture('PartMaskUnique', '/Game/Sparrow/Art/Robots/X/Masks/T_X_M.0')]}})
        self._write('/Game/Sparrow/Art/Robots/X/MI_X_LOD.0', {'Type': 'MaterialInstanceConstant', 'Name': 'MI_X_LOD', 'Properties': {
            'Parent': {'ObjectPath': '/Game/Sparrow/Art/Robots/X/MI_X.0'},
            'VectorParameterValues': [_vector('Mat3_Color', '2D708F')]}})
        material = self._resolve('/Game/Sparrow/Art/Robots/X/MI_X_LOD.0')
        self.assertEqual(material['kind'], 'paint')
        self.assertEqual(material['id_mask'], 'Robots/X/Masks/T_X_M_ID')
        self.assertEqual(material['wear_mask'], 'Robots/X/Masks/T_X_M')
        self.assertEqual(material['sub_materials'][1]['color'], '969A99')
        self.assertEqual(material['sub_materials'][1]['metalness'], 1.0)
        self.assertEqual(material['sub_materials'][3]['color'], '2D708F')
        self.assertEqual(len(material['sub_materials']), 8)

    def test_decal_sheet_is_hidden(self):
        self.assertEqual(self._resolve('/Game/Sparrow/Art/TechnicalMaterials/RobotDecals/M_DecalsDetail_01.0'),
                         {'kind': 'hidden'})

    def test_lamp(self):
        self._write('/Game/S/MI_RS_Lamps_Emissive_02.0', {'Type': 'MaterialInstanceConstant', 'Name': 'L', 'Properties': {
            'VectorParameterValues': [_vector('Lamps_Color', 'EE9247')]}})
        self.assertEqual(self._resolve('/Game/S/MI_RS_Lamps_Emissive_02.0'), {'kind': 'lamp', 'color': 'EE9247'})

    def test_missing_is_unknown(self):
        self.assertEqual(self._resolve('/Game/S/MI_Missing.0'), {'kind': 'unknown'})


if __name__ == '__main__':
    unittest.main()

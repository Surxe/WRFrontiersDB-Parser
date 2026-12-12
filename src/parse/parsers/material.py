# Add parent dirs to sys path
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from parsers.object import ParseObject
from parsers.image import parse_image_asset_path
from parsers.localization_table import parse_localization
from parsers.customization_type import CustomizationType
from parsers.customization_rarity import CustomizationRarity
from parsers.paint import customization_sub_materials

class Material(ParseObject):
    objects = dict()  # Dictionary to hold all Material instances

    def _parse(self):
        props = self.source_data["Properties"]

        key_to_parser_function = {
            "MaterialName": (parse_localization, "name"),
            "MaterialDescription": (parse_localization, "description"),
            "MaterialIcon": (parse_image_asset_path, "icon_path"),
            "Type": (self._p_customization_type, "customization_type_ref"),
            # The 8 sub-materials that paint a part's ID mask regions (parsers/paint.py), for the
            # Site's painted models.
            "SubMaterialContainers": (self._p_sub_materials, "sub_materials"),
            "Rarity": (self._p_customization_rarity, "customization_rarity_ref"),
            "ID": None,
        }

        self._process_key_to_parser_function(key_to_parser_function, props)

    def _p_sub_materials(self, data):
        return customization_sub_materials({"SubMaterialContainers": data})

    def _p_customization_rarity(self, data):
        return CustomizationRarity.create_from_asset(data).to_ref()
    
    def _p_customization_type(self, data):
        return CustomizationType.create_from_asset(data).to_ref()
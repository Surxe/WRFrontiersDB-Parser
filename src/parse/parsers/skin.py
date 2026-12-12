# Add parent dirs to sys path
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from parsers.object import ParseObject
from utils import asset_to_data, process_key_to_parser_function
from parsers.image import parse_image_asset_path
from parsers.localization_table import parse_localization
from parsers.customization_rarity import CustomizationRarity
from parsers.material import Material

class Skin(ParseObject):
    objects = dict()  # Dictionary to hold all Skin instances

    def _parse(self):
        props = self.source_data["Properties"]

        key_to_parser_function = {
            "SkinName": (parse_localization, "name"),
            "SkinDescription": (parse_localization, "description"),
            "SkinIcon": (parse_image_asset_path, "icon_path"),
            "Skin": (self._p_skin, "module_skins"),
            "SkinCommonParams": None, #pilot skin shader params (camo offset), not drawn
            "Rarity": (self._p_customization_rarity, "customization_rarity_ref"),
            "ID": None,
        }

        self._process_key_to_parser_function(key_to_parser_function, props)

    def _p_skin(self, data):
        """The skin's material per module slot: [{slot_path, material_ref}].

        slot_path is the module locator's SlotPath without its leading "None" (the chassis):
        [] chassis, ["Root"] torso, ["Root", "Shoulder_L", "Shoulder_Weapon_0"] a weapon.
        """
        module_skins = []

        def module_skin(entry):
            parsed = process_key_to_parser_function({
                "ModuleLocator": (_slot_path, "slot_path"),
                "Material": (lambda material: Material.create_from_asset(material).to_ref(), "material_ref"),
                "Decals": None, #decal placement, not drawn
            }, entry, obj=self, log_descriptor="ModuleSkins", set_attrs=False)
            if parsed.get("slot_path") is not None and parsed.get("material_ref"):
                module_skins.append(parsed)

        process_key_to_parser_function({
            "GlobalDecal": None, #decal placement, not drawn
            "Weathering": None, #wear level, not drawn per skin
            "ModuleSkins": lambda entries: [module_skin(entry) for entry in entries],
            "SkinFX": None, #vfx
        }, data, obj=self, log_descriptor="Skin", set_attrs=False)
        return module_skins

    def _p_customization_rarity(self, data):
        if data is None:
            return
        return CustomizationRarity.create_from_asset(data).to_ref()


def _slot_path(locator):
    """A module locator (SModuleLocatorDataAsset) -> its SlotPath without the leading "None"."""
    path = (asset_to_data(locator).get("Properties") or {}).get("SlotPath") or []
    return path[1:] if path and path[0] == "None" else path


CUSTOMIZATION_DIR = "Sparrow/Mechanics/Meta/Entities/Customization"
CUSTOMIZATION_TYPES = {"SMetaMaterialDataAsset": Material, "SMetaCharacterSkinDataAsset": Skin}


def parse_customizations():
    """Create every customization Material and Skin under Mechanics/Meta/Entities/Customization,
    not only those the progression table hands out: the Site's painted models can show any of
    them (a player's log names the material on each part). Returns the counts by type."""
    import json
    from loguru import logger
    from utils import OPTIONS

    root = os.path.join(OPTIONS.export_dir, OPTIONS.game_name, "Content", *CUSTOMIZATION_DIR.split("/"))
    counts = {name: 0 for name in CUSTOMIZATION_TYPES}
    for directory, _, files in os.walk(root):
        for file_name in sorted(files):
            if not file_name.endswith(".json"):
                continue
            with open(os.path.join(directory, file_name), encoding="utf-8") as f:
                text = f.read()
            if not any(f'"{name}"' in text for name in CUSTOMIZATION_TYPES):
                continue
            for index, element in enumerate(json.loads(text)):
                cls = CUSTOMIZATION_TYPES.get(element.get("Type"))
                if cls is None:
                    continue
                relative = os.path.relpath(os.path.join(directory, file_name[:-len(".json")]),
                                           os.path.join(OPTIONS.export_dir, OPTIONS.game_name, "Content"))
                cls.create_from_asset_path(f"/Game/{relative.replace(os.sep, '/')}.{index}")
                counts[element["Type"]] += 1
    logger.info(f"Parsed customizations: {counts}")
    return counts

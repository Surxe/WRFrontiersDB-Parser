# Can be run directly for convenience, but only offers env vars, and not arguments. For running just parse with args, use run.py with --should-parse

import sys
import os

# Add parent dirs to sys path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Add current parse directory to path so parsers can be imported
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.append(current_dir)

from utils import clear_dir
from options import OPTIONS

from parsers.module import *
from parsers.model import parse_models
from parsers.model_render import parse_model_renders
from parsers.skin import parse_customizations
from parsers.localization import *
from parsers.pilot import *
from parsers.progression_table import *
from parsers.game_mode import *
from parsers.bot_ai_preset import *
from parsers.character_preset import *
from parsers.powerup import *
from analysis import *
from enrichment import enrich
from parsers.virtual_bot import VirtualBot
from parsers.module_group import ModuleGroup
from parsers.shop_card import ShopCard, parse_shop_cards
from parsers.rarity_upgrade_cost import RarityUpgradeCost
from parsers.stat import Stat
from parsers.armor_zone import ArmorZone, parse_armor_zones
from parsers.map import Map, parse_maps
def main():
    """Main parsing function - uses global OPTIONS singleton."""
    os.makedirs(OPTIONS.output_dir, exist_ok=True)
    clear_dir(OPTIONS.output_dir)

    parse_localizations()
    parse_modules() #module relies on english localization being added to each key just as a helpful Ctrl+F reference
    parse_armor_zones()  # roles for the zones module meshes link; after parse_modules() so unnamed zones are reported
    parse_pilots()  # Pilot parser relies on module data being parsed first
    parse_progression_table()
    parse_game_modes()
    parse_bot_ai_presets()
    parse_factory_presets()
    parse_powerups()
    parse_shop_cards()
    parse_customizations()  # every Material and Skin, for the painted models; after the progression table
    parse_models()  # hitbox + untextured models; relies on CharacterModules parsed by parse_modules()
    parse_model_renders()  # painted models (Models/Render, Models/Textures); relies on CharacterModules
    if OPTIONS.should_parse_maps:
        parse_maps()  # 3D maps; relies on localizations and game modes
    enrich()
    analyze()


    ProgressionTable.to_file()
    Currency.to_file()
    ContentUnlock.to_file()
    Decal.to_file()
    CustomizationType.to_file()
    CustomizationRarity.to_file()
    Rarity.to_file()
    GroupReward.to_file()
    Material.to_file()
    Weathering.to_file()
    Skin.to_file()

    Module.to_file()
    ModuleRarity.to_file()
    RarityUpgradeCost.to_file()
    CharacterModule.to_file()
    Ability.to_file()
    Faction.to_file()
    ModuleClass.to_file()
    CharacterClass.to_file()
    ModuleTag.to_file()
    ModuleType.to_file()
    ModuleGroup.to_file()
    ModuleCategory.to_file()
    ModuleSocketType.to_file()
    ModuleStat.to_file()
    Stat.to_file()
    ModuleStatsTable.to_file()
    UpgradeCost.to_file()
    ScrapReward.to_file()
    MovementType.to_file()
    ArmorZone.to_file()

    Pilot.to_file()
    PilotType.to_file()
    PilotClass.to_file()
    PilotPersonality.to_file()
    PilotTalentType.to_file()
    PilotTalent.to_file()

    GameMode.to_file()
    BotNames.to_file()
    HonorReward.to_file()

    BotAIPreset.to_file()
    DropTeam.to_file()
    CharacterPreset.to_file()
    League.to_file()

    CharacterPreset.to_file()

    VirtualBot.to_file()

    Powerup.to_file()
    ShopCard.to_file()
    if OPTIONS.should_parse_maps:
        Map.to_file()

    Localization.to_file()
    Image.to_file()
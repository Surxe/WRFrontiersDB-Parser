# Add parent dirs to sys path
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

"""How a robot part is painted: its material instance (MI_*) resolved to what the Site draws.

Every robot, weapon and module part is drawn with ``M_Robot``. Its instance names two masks
and the part's default paint:

- ``Mask_ID_RGB`` (``T_*_M_ID``): which of 8 sub-materials paints each texel. A texel is one
  of 8 flat colors, each a sub-material index (ID_COLOR_TO_SUB_MATERIAL).
- ``PartMaskUnique`` (``T_*_M``): R scratches, G ambient occlusion, B dirt.
- ``Mat0_*`` .. ``Mat7_*``: the 8 sub-materials (Color, Metalness, Roughness, Emissive, ...).

A customization material (``SMetaMaterialDataAsset``, a "Material" in game) replaces the 8
sub-materials, in order: its ``SubMaterialContainers[0].SubMaterials[i].CustomizationParams``
take the place of ``Mat<i>_*``. Its first entry is the same neutral grey on every material.

The color to sub-material mapping was read off the material preview sphere (SK_SphereMat with
T_SphereMat_M_ID), drawn with two materials and compared with their icons, and checked on
Siren's torso against its module icon. The cooked M_Robot has no node graph to read it from.
"""

from typing import Optional

from loguru import logger

from utils import asset_path_to_file_path, get_json_data, resolve_path_case_insensitive

SUB_MATERIAL_COUNT = 8

# ID mask texel color as (R, G, B) bits -> sub-material index (Mat0..Mat7).
ID_COLOR_TO_SUB_MATERIAL = {
    (0, 0, 0): 0,  # black
    (0, 1, 1): 1,  # cyan
    (1, 0, 1): 2,  # magenta
    (1, 0, 0): 3,  # red
    (0, 1, 0): 4,  # green
    (0, 0, 1): 5,  # blue
    (1, 1, 0): 6,  # yellow
    (1, 1, 1): 7,  # white
}

# Root materials, by name.
PAINT_MATERIAL = 'M_Robot'
DECAL_MATERIAL_PREFIX = 'M_Decals'

# Material kinds the Site draws (see resolve_material).
KIND_PAINT = 'paint'
KIND_LAMP = 'lamp'
KIND_FLAT = 'flat'
KIND_HIDDEN = 'hidden'
KIND_UNKNOWN = 'unknown'

# Guards against a parent cycle; real chains are 1-3 deep.
MAX_PARENT_DEPTH = 8


def _hex(value) -> Optional[str]:
    """A linear color's sRGB hex (as the export spells it), uppercase, or None."""
    if not isinstance(value, dict):
        return None
    hex_value = value.get('Hex')
    return hex_value.upper() if isinstance(hex_value, str) and len(hex_value) == 6 else None


def _round(value, digits=3):
    return round(float(value), digits)


def sub_material(color: Optional[str], scalars: dict) -> dict:
    """One sub-material as the Site draws it: sRGB hex color, metalness, roughness, emissive.

    Tiling patterns (Surface/Camo/Rough selectors and tiles) are not kept: they index texture
    atlases the export does not decode.
    """
    return {
        'color': color or '808080',
        'metalness': _round(scalars.get('Metalness', 0.0)),
        'roughness': _round(scalars.get('Roughness', 0.5)),
        'emissive': _round(scalars.get('Emissive', 0.0)),
    }


def customization_sub_materials(properties: dict) -> list:
    """A customization material's (SMetaMaterialDataAsset) sub-materials, in Mat0..Mat7 order.

    Empty for one without sub-materials (DA_ModuleSkin_Default: the part keeps its own paint).
    """
    containers = properties.get('SubMaterialContainers') or []
    if not containers:
        return []
    result = []
    for entry in containers[0].get('SubMaterials') or []:
        params = entry.get('CustomizationParams') or {}
        vectors = {p.get('Key'): p.get('Value') for p in params.get('VectorParams') or []}
        scalars = {p.get('Key'): p.get('Value') for p in params.get('ScalarParams') or []}
        result.append(sub_material(_hex(vectors.get('Color')), scalars))
    if len(containers) > 1:
        logger.warning(f"Customization material has {len(containers)} sub-material containers; only the first is used")
    return result


# ---------------- material instances ----------------

def _material_object(asset_path: str) -> Optional[dict]:
    """The Material / MaterialInstanceConstant export at ``asset_path``, or None when the export
    has no JSON for it (materials outside Art/Robots, Art/Weapons, Art/Modules and the robot
    sub-materials are not exported)."""
    file_path = resolve_path_case_insensitive(asset_path_to_file_path(asset_path))
    if not os.path.exists(file_path):
        return None
    data = get_json_data(file_path)
    if isinstance(data, list):
        return next((e for e in data if e.get('Type') in ('MaterialInstanceConstant', 'Material')), None)
    return data


def _param_name(entry: dict) -> Optional[str]:
    return (entry.get('ParameterInfo') or {}).get('Name')


def material_chain(asset_path: str) -> tuple:
    """Merge a material instance's parameters down its parent chain (the child's win).

    Returns (root material name, scalars, vectors (hex), textures (asset paths), found).
    ``found`` is False when the instance itself is not in the export.
    """
    scalars, vectors, textures = {}, {}, {}
    root = os.path.basename(asset_path).split('.')[0]
    found = False
    path = asset_path
    for _ in range(MAX_PARENT_DEPTH):
        obj = _material_object(path)
        if obj is None:
            break
        found = True
        root = obj.get('Name') or root
        props = obj.get('Properties') or {}
        for entry in props.get('ScalarParameterValues') or []:
            scalars.setdefault(_param_name(entry), entry.get('ParameterValue'))
        for entry in props.get('VectorParameterValues') or []:
            vectors.setdefault(_param_name(entry), _hex(entry.get('ParameterValue')))
        for entry in props.get('TextureParameterValues') or []:
            texture = (entry.get('ParameterValue') or {}).get('ObjectPath')
            textures.setdefault(_param_name(entry), texture)
        parent = (props.get('Parent') or {}).get('ObjectPath')
        if not parent:
            break
        root = os.path.basename(parent).split('.')[0]
        path = parent
    return root, scalars, vectors, textures, found


TEXTURE_ROOT = '/Game/Sparrow/Art/'


def texture_name(asset_path: Optional[str]) -> Optional[str]:
    """A mask's name for the Site: its asset path under Art/, without the object index
    (``Robots/Siren/Masks/T_SirenTorso_M_ID``). File names alone collide: the Relic robots
    ship masks named like their base robot's."""
    if not asset_path:
        return None
    path = asset_path.split('.')[0]
    return path[len(TEXTURE_ROOT):] if path.startswith(TEXTURE_ROOT) else path.lstrip('/')


def resolve_material(asset_path: str) -> dict:
    """A part's material as the Site draws it, by ``kind``:

    - ``paint``: M_Robot. ``id_mask`` / ``wear_mask`` texture names, the 8 default
      ``sub_materials``, and the wear settings (``ao_strength``, ``dirt``, ``scratch``).
    - ``lamp``: a robot lamp sub-material: an emissive ``color``.
    - ``flat``: any other material with a ``Color``: ``color`` plus metalness, roughness, emissive.
    - ``hidden``: decal sheets (M_Decals*), whose atlases the export does not decode.
    - ``unknown``: not in the export or nothing to draw it with; the Site draws it neutral.
    """
    root, scalars, vectors, textures, found = material_chain(asset_path)
    if root.startswith(DECAL_MATERIAL_PREFIX):
        return {'kind': KIND_HIDDEN}
    if not found:
        return {'kind': KIND_UNKNOWN}
    if root == PAINT_MATERIAL and textures.get('Mask_ID_RGB'):
        subs = []
        for i in range(SUB_MATERIAL_COUNT):
            prefix = f'Mat{i}_'
            subs.append(sub_material(vectors.get(prefix + 'Color'), {
                key[len(prefix):]: value for key, value in scalars.items() if key and key.startswith(prefix)}))
        return {
            'kind': KIND_PAINT,
            'id_mask': texture_name(textures.get('Mask_ID_RGB')),
            'wear_mask': texture_name(textures.get('PartMaskUnique')),
            'sub_materials': subs,
            'ao_strength': _round(scalars.get('BaseColorAOStrength', 0.5)),
            'dirt': {'color': vectors.get('Dirt_Color1') or vectors.get('Dirt_Color') or 'A9835E',
                     'amount': _round(scalars.get('Dirt_Mask_Mult', 0.0))},
            'scratch': {'color': vectors.get('Scratch_Color') or 'CFCFCF',
                        'amount': _round(scalars.get('Scratch_Mask_Mult', 0.0))},
        }
    if vectors.get('Lamps_Color'):
        return {'kind': KIND_LAMP, 'color': vectors['Lamps_Color']}
    if vectors.get('Color'):
        return {'kind': KIND_FLAT, **sub_material(vectors['Color'], scalars)}
    return {'kind': KIND_UNKNOWN}


def texture_paths(asset_path: str) -> dict:
    """The mask texture asset paths a paint material names: {texture name: asset path}."""
    _, _, _, textures, _ = material_chain(asset_path)
    result = {}
    for key in ('Mask_ID_RGB', 'PartMaskUnique'):
        if textures.get(key):
            result[texture_name(textures[key])] = textures[key]
    return result

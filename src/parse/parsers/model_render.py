# Add parent dirs to sys path
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

"""Write each module's rendered (painted) model: geometry with normals and UVs, its materials,
and the mask textures they read. The hitbox + untextured model (``parsers/model.py``,
``Models/<id>.json``) is left as it is; the Site's hitbox numbers come from it.

Output, under ``Models/`` in the parser's output:

| File | Content |
|------|---------|
| ``Render/<id>.glb`` | LOD0 of each mesh component, one node per component (named after its ``SK_*`` asset) and one primitive per material section; POSITION, NORMAL, TEXCOORD_0. Meshopt-compressed by gltfpack |
| ``Render/<id>.json`` | ``{version, id, glb, coordinate_system, meshes: [{asset, armor_zone?}], materials: {<glTF material name>: <paint.resolve_material>}}`` |
| ``Textures/<path under Art/>.webp`` | Each mask once (``Textures/Robots/Siren/Masks/T_SirenTorso_M.webp``), shared by every module that reads it. ID masks (``T_*_M_ID``): the sub-material index per texel, as gray ``index * 32 + 16``, lossless. Wear masks (``T_*_M``): R scratches, G ambient occlusion, B dirt, lossy |

Geometry is in the same space as ``Models/<id>.json``'s meshes: Unreal centimeters, module
space, X forward / Y right / Z up. It is NOT converted to glTF axes, so the Site places it
exactly where it places the untextured mesh. gltfpack quantizes positions into each node's
transform; a reader applies the node transforms.
"""

import json
import tempfile
from pathlib import Path

import numpy as np
from loguru import logger

from utils import OPTIONS, asset_path_to_file_path, resolve_path_case_insensitive
from maps.ueformat import read_uemodel
from maps.cook import _glb, _ARRAY_BUFFER, _ELEMENT_ARRAY_BUFFER, _FLOAT, _UNSIGNED_INT
from maps.gltfpack import ensure_gltfpack, run_gltfpack
from parsers.paint import (ID_COLOR_TO_SUB_MATERIAL, KIND_PAINT, resolve_material, texture_paths)

RENDER_FILE_VERSION = 1
RENDER_DIR = 'Render'
TEXTURE_DIR = 'Textures'
COORDINATE_SYSTEM = 'UE cm, module space (as Models/<id>.json meshes); X forward, Y right, Z up; not glTF axes'

# -cc: meshopt compression. -km / -kn: keep every material and named node, so each material
# section and mesh component stays addressable by name. -kv: keep the UVs and normals, which
# gltfpack drops when no material in the file samples a texture (the Site binds the masks
# itself). -vtf: UVs stay float; quantized, gltfpack would dequantize them through texture
# transforms these materials do not have.
PACK_OPTIONS = ['-cc', '-km', '-kn', '-kv', '-vtf']

# Mask sizes the Site draws with (pixels per side; larger masks are scaled down).
ID_MASK_SIZE = 1024
WEAR_MASK_SIZE = 1024
WEAR_MASK_QUALITY = 70


# ---------------- geometry ----------------

def _lod0(uemodel_path):
    model = read_uemodel(uemodel_path)
    if not model.lods:
        raise ValueError(f'{uemodel_path}: no LODs')
    lod = model.lods[0]
    if lod.normals is None or lod.uvs is None:
        raise ValueError(f'{uemodel_path}: LOD0 has no normals or UVs')
    return lod


def render_glb(components):
    """A .glb of the components: [(node name, Lod, [glTF material index per section])].

    Each component is one mesh with one primitive per section, sharing the component's
    vertex attributes.
    """
    blob = bytearray()
    buffer_views, accessors, meshes, nodes = [], [], [], []

    def add_view(data: bytes, target: int) -> int:
        blob.extend(b'\0' * (-len(blob) % 4))
        buffer_views.append({'buffer': 0, 'byteOffset': len(blob), 'byteLength': len(data), 'target': target})
        blob.extend(data)
        return len(buffer_views) - 1

    def add_accessor(array: np.ndarray, kind: str, target: int, component_type: int, bounds=False) -> int:
        accessor = {'bufferView': add_view(array.tobytes(), target), 'componentType': component_type,
                    'count': len(array) if kind != 'SCALAR' else array.size, 'type': kind}
        if bounds:
            accessor['min'] = array.min(axis=0).tolist()
            accessor['max'] = array.max(axis=0).tolist()
        accessors.append(accessor)
        return len(accessors) - 1

    for name, lod, section_materials in components:
        vertices = np.ascontiguousarray(lod.vertices, dtype=np.float32)
        normals = np.ascontiguousarray(lod.normals, dtype=np.float32)
        uvs = np.ascontiguousarray(lod.uvs, dtype=np.float32)
        attributes = {
            'POSITION': add_accessor(vertices, 'VEC3', _ARRAY_BUFFER, _FLOAT, bounds=True),
            'NORMAL': add_accessor(normals, 'VEC3', _ARRAY_BUFFER, _FLOAT),
            'TEXCOORD_0': add_accessor(uvs, 'VEC2', _ARRAY_BUFFER, _FLOAT),
        }
        faces = lod.indices.astype(np.uint32)
        primitives = []
        for section, material in zip(lod.sections, section_materials):
            start = section.first_index // 3
            section_faces = faces[start:start + section.num_faces]
            if not len(section_faces):
                continue
            primitives.append({'attributes': attributes, 'material': material,
                               'indices': add_accessor(np.ascontiguousarray(section_faces).reshape(-1), 'SCALAR',
                                                       _ELEMENT_ARRAY_BUFFER, _UNSIGNED_INT)})
        if not primitives:
            continue
        meshes.append({'name': name, 'primitives': primitives})
        nodes.append({'name': name, 'mesh': len(meshes) - 1})
    return nodes, meshes, accessors, buffer_views, bytes(blob)


def write_render_glb(components, material_names, glb_file: Path, gltfpack_cmd: Path, work_dir: Path):
    """Write the components to ``glb_file`` through gltfpack. False when there is nothing to draw."""
    nodes, meshes, accessors, buffer_views, blob = render_glb(components)
    if not nodes:
        return False
    document = {
        'asset': {'version': '2.0', 'generator': 'WRFrontiersDB-Parser model render'},
        'scene': 0,
        'scenes': [{'nodes': list(range(len(nodes)))}],
        'nodes': nodes,
        'meshes': meshes,
        'materials': [{'name': name, 'doubleSided': True} for name in material_names],
        'accessors': accessors,
        'bufferViews': buffer_views,
        'buffers': [{'byteLength': len(blob)}],
    }
    raw_file = work_dir / f'{glb_file.stem}.raw.glb'
    raw_file.write_bytes(_glb(document, blob))
    output = run_gltfpack(gltfpack_cmd, raw_file, glb_file, PACK_OPTIONS)
    raw_file.unlink()
    for line in output.splitlines():
        if 'warning' in line.lower():
            logger.warning(f'gltfpack {glb_file.name}: {line}')
    return True


# ---------------- textures ----------------

def id_mask_indices(rgb: np.ndarray) -> np.ndarray:
    """An ID mask's texels (H, W, 3 uint8) -> sub-material index per texel (H, W uint8)."""
    bits = (rgb[..., :3] > 127).astype(np.uint8)
    code = bits[..., 0] * 4 + bits[..., 1] * 2 + bits[..., 2]
    lookup = np.zeros(8, dtype=np.uint8)
    for (r, g, b), index in ID_COLOR_TO_SUB_MATERIAL.items():
        lookup[r * 4 + g * 2 + b] = index
    return lookup[code]


def write_mask(name: str, asset_path: str, out_dir: Path) -> bool:
    """Convert one exported mask PNG to the Site's WebP (see the module docstring). False when
    the export has no PNG for it."""
    from PIL import Image

    png = Path(resolve_path_case_insensitive(asset_path_to_file_path(asset_path)[:-len('.json')] + '.png'))
    if not png.exists():
        return False
    with Image.open(png) as source:
        image = source.convert('RGB')
    out_file = out_dir / f'{name}.webp'
    out_file.parent.mkdir(parents=True, exist_ok=True)
    if name.endswith('_ID'):
        indices = id_mask_indices(np.asarray(image))
        out = Image.fromarray((indices * 32 + 16).astype(np.uint8), 'L')
        if out.width > ID_MASK_SIZE:
            out = out.resize((ID_MASK_SIZE, ID_MASK_SIZE * out.height // out.width), Image.NEAREST)
        out.save(out_file, 'WEBP', lossless=True, method=6)
    else:
        if image.width > WEAR_MASK_SIZE:
            image = image.resize((WEAR_MASK_SIZE, WEAR_MASK_SIZE * image.height // image.width), Image.LANCZOS)
        image.save(out_file, 'WEBP', quality=WEAR_MASK_QUALITY, method=6)
    return True


# ---------------- per module ----------------

def extract_module_render(character_module, gltfpack_cmd: Path, render_dir: Path, work_dir: Path):
    """Write one module's GLB; returns (render document, {texture name: asset path}) or None."""
    from parsers.model import _mesh_json_files

    components, mesh_entries = [], []
    material_index, materials, textures = {}, {}, {}
    for ref in getattr(character_module, 'meshes', []) or []:
        mesh_asset_path = ref.get('mesh_path')
        if not mesh_asset_path:
            continue
        sk_json, uemodel, _, _ = _mesh_json_files(mesh_asset_path)
        uemodel_path = resolve_path_case_insensitive(uemodel)
        if not os.path.exists(uemodel_path):
            continue
        try:
            lod = _lod0(uemodel_path)
        except Exception as e:
            logger.warning(f'Model render {character_module.id}: {e}')
            continue
        asset = os.path.basename(sk_json)[:-len('.json')]
        section_materials = []
        for section in lod.sections:
            name = os.path.basename(section.material).split('.')[0] if section.material else section.slot
            if name not in material_index:
                material_index[name] = len(material_index)
                materials[name] = resolve_material(section.material) if section.material else {'kind': 'unknown'}
                if materials[name]['kind'] == KIND_PAINT:
                    textures.update(texture_paths(section.material))
            section_materials.append(material_index[name])
        components.append((asset, lod, section_materials))
        entry = {'asset': asset}
        if ref.get('armor_zone'):
            entry['armor_zone'] = ref['armor_zone']
        mesh_entries.append(entry)

    if not components:
        return None
    safe_id = character_module.id.replace('/', '_')
    glb_name = f'{safe_id}.glb'
    if not write_render_glb(components, list(material_index), render_dir / glb_name, gltfpack_cmd, work_dir):
        return None
    document = {
        'version': RENDER_FILE_VERSION,
        'id': character_module.id,
        'glb': glb_name,
        'coordinate_system': COORDINATE_SYSTEM,
        'meshes': mesh_entries,
        'materials': materials,
    }
    return document, textures


def parse_model_renders():
    """Write the rendered model of every parsed CharacterModule with meshes, and the masks
    they read. Returns the number of modules written."""
    from parsers.character_module import CharacterModule

    models_dir = Path(OPTIONS.output_dir) / 'Models'
    render_dir = models_dir / RENDER_DIR
    texture_dir = models_dir / TEXTURE_DIR
    render_dir.mkdir(parents=True, exist_ok=True)
    texture_dir.mkdir(parents=True, exist_ok=True)
    gltfpack_cmd = ensure_gltfpack()

    written = 0
    all_textures = {}
    with tempfile.TemporaryDirectory() as work:
        for cm_id, cm in CharacterModule.objects.items():
            try:
                result = extract_module_render(cm, gltfpack_cmd, render_dir, Path(work))
            except Exception as e:
                logger.warning(f'Model render failed for {cm_id}: {e}')
                continue
            if result is None:
                continue
            document, textures = result
            all_textures.update(textures)
            with open(render_dir / f"{cm_id.replace('/', '_')}.json", 'w', encoding='utf-8') as f:
                json.dump(document, f, separators=(',', ':'))
            written += 1

    missing = [name for name, path in sorted(all_textures.items()) if not write_mask(name, path, texture_dir)]
    if missing:
        logger.error(f'{len(missing)} masks have no PNG in the export (an export without robot masks?), '
                     f'their parts draw unpainted: {", ".join(missing[:10])}{" ..." if len(missing) > 10 else ""}')
    logger.info(f'Wrote {written} rendered models and {len(all_textures) - len(missing)} masks to {models_dir}')
    return written


if __name__ == '__main__':
    parse_model_renders()

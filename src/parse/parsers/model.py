# Add two levels of parent dirs to sys path
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

"""Extract per-module hitbox + untextured model data into the minimal storage structure.

For every parsed CharacterModule that carries a mesh, read the exported art assets
(SK_*.json mesh meta, SKEL_*.json skeleton + sockets, PHYS_*.json physics capsules,
SK_*.uemodel geometry + the mesh's own reference skeleton, which the bone poses
come from) and emit ONE compact JSON per module:

    <output_dir>/Models/<CharacterModuleId>.json

Schema (goal: minimal storage, fast to convert, universally applicable):
    {
      "id", "source",
      "coordinate_system": "UE cm; X forward, Y right, Z up",
      "bounds": {origin, extent, sphere_radius},
      "bones":    [ {name, parent, pos:[x,y,z], rot:[qx,qy,qz,qw], scale:[sx,sy,sz]} ],  # local, parent-relative
      "sockets":  [ {name, bone, loc:[x,y,z], rot:[pitch,yaw,roll]} ],                   # bone-relative
      "capsules": [ {bone, center:[x,y,z], rot:[pitch,yaw,roll], radius, length, armor_zone?} ],  # bone-relative
      "boxes":    [ {bone, center:[x,y,z], rot:[pitch,yaw,roll], extent:[x,y,z], armor_zone?} ],
      "spheres":  [ {bone, center:[x,y,z], radius, armor_zone?} ],
      # armor_zone: health pool id of the prim's component (e.g. "DA_ArmorZone_LeftLeg.0"), when linked
      "meshes":   [ {asset, verts:[x,y,z,...], indices:[a,b,c,...], num_tris, armor_zone?, skin?} ]  # module space, LOD0
      # skin (chassis with a rig only, see load_ueformat_skin): {"runs": [bone,count,...], "blends": [[vertex,bone,weight,...]]}
    }
"""

import json
import numpy as np
from loguru import logger

from utils import OPTIONS, asset_path_to_file_path, get_json_data, resolve_path_case_insensitive, asset_to_data
from maps.ueformat import read_uemodel

MODEL_FILE_VERSION = 1
# cm. The module's bones are rounded, so a chain of them drifts by a few hundredths.
MAX_BIND_DIFFERENCE = 0.2


# ---------------- .uemodel (UEFormat) geometry reading ----------------

def load_ueformat_mesh(uemodel_path):
    """Read LOD0 positions + triangle indices from a .uemodel file, flattened."""
    model = read_uemodel(uemodel_path)
    if not model.lods:
        raise ValueError(f"{uemodel_path}: no LODs")
    lod = model.lods[0]
    if lod.indices.size and int(lod.indices.max()) >= len(lod.vertices):
        raise ValueError(f"{uemodel_path}: index out of range")
    return lod.vertices.reshape(-1).tolist(), lod.indices.reshape(-1).tolist()

def load_ueformat_bones(uemodel_path):
    """Read the mesh's own reference skeleton from a .uemodel file.

    Returns local (parent-relative) bones in the model schema, or None when the
    file has no skeleton."""
    bones = read_uemodel(uemodel_path, lods=False).bones
    if bones is None:
        return None
    return [{
        'name': bone.name,
        'parent': bone.parent,
        'pos': [round(p, 3) for p in bone.position],
        'rot': [round(r, 6) for r in bone.rotation],
        'scale': [round(s, 4) for s in bone.scale],
    } for bone in bones]


def _component_matrices(bones):
    """Component-space 4x4 matrices (column vectors) of (parent, position, rotation, scale) bones, parents first."""
    matrices = []
    for parent, position, (x, y, z, w), scale in bones:
        local = np.eye(4)
        local[:3, :3] = np.array([
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]) * np.asarray(scale if scale is not None else (1, 1, 1))
        local[:3, 3] = position
        matrices.append(matrices[parent] @ local if parent >= 0 else local)
    return matrices

def load_ueformat_skin(uemodel_path, module_bones):
    """The bones that move each LOD0 vertex, as indices into the module's bones.

    "runs" names every vertex's heaviest bone, run-length encoded in vertex order: [bone, count, bone, count, ...].
    Nearly all vertices follow that bone alone; the others are listed in "blends" with all their bones:
    [vertex, bone, weight, bone, weight, ...]. Raises when a vertex has no bone, or when the module lacks a
    bone or has it in another pose than the mesh is bound to (the skin would then need its own bind pose).
    """
    name2i = {bone['name']: i for i, bone in enumerate(module_bones)}
    model = read_uemodel(uemodel_path)
    lod = model.lods[0]
    if lod.weights is None or not model.bones:
        raise ValueError(f"{uemodel_path}: no skin weights")
    count = len(lod.vertices)
    influences = np.bincount(lod.weights["vertex"], minlength=count)
    if len(influences) != count or (influences == 0).any():
        raise ValueError(f"{uemodel_path}: vertices without a bone")
    missing = {model.bones[i].name for i in np.unique(lod.weights["bone"])} - name2i.keys()
    if missing:
        raise ValueError(f"{uemodel_path}: the module's skeleton has no {sorted(missing)}")
    mesh_bind = _component_matrices([(b.parent, b.position, b.rotation, b.scale) for b in model.bones])
    module_bind = _component_matrices([(b['parent'], b['pos'], b['rot'], b['scale']) for b in module_bones])
    for i in np.unique(lod.weights["bone"]).tolist():
        name = model.bones[i].name
        if np.abs(mesh_bind[i] - module_bind[name2i[name]]).max() > MAX_BIND_DIFFERENCE:
            raise ValueError(f"{uemodel_path}: bound to another pose of {name} than the module's")
    to_module = np.array([name2i.get(bone.name, -1) for bone in model.bones])

    # By vertex, the heaviest bone first.
    weights = lod.weights[np.lexsort((-lod.weights["weight"], lod.weights["vertex"]))]
    bones = to_module[weights["bone"]]
    first = np.concatenate(([0], np.cumsum(influences)[:-1]))
    heaviest = bones[first]
    starts = np.concatenate(([0], np.flatnonzero(np.diff(heaviest)) + 1))
    lengths = np.diff(np.concatenate((starts, [count])))
    runs = np.column_stack((heaviest[starts], lengths)).reshape(-1).tolist()

    blends = []
    for vertex in np.flatnonzero(influences > 1).tolist():
        blend = [vertex]
        for i in range(first[vertex], first[vertex] + influences[vertex]):
            blend += [int(bones[i]), round(float(weights["weight"][i]), 4)]
        blends.append(blend)
    return {'runs': runs, 'blends': blends}


# ---------------- asset resolution ----------------

def _mesh_json_files(mesh_asset_path):
    """asset path (/Game/.../SK_X.1) -> (SK json path, uemodel path, SKEL json path, PHYS json path)."""
    sk_json = asset_path_to_file_path(mesh_asset_path)  # <export>/.../SK_X.json
    uemodel = sk_json[:-len('.json')] + '.uemodel'
    skel_json = None
    phys_json = None
    try:
        data = get_json_data(sk_json)
        sk_mesh = next((e for e in data if e.get('Type') == 'SkeletalMesh'), None)
    except Exception:
        sk_mesh = None
    if sk_mesh is not None:
        props = sk_mesh.get('Properties', {})
        skel_ref = props.get('Skeleton') or {}
        phys_ref = props.get('PhysicsAsset') or {}
        for ref, attr in ((skel_ref, 'skel'), (phys_ref, 'phys')):
            obj_path = ref.get('ObjectPath')
            if not obj_path:
                continue
            base = asset_path_to_file_path(obj_path)[:-len('.json')]
            if attr == 'skel':
                skel_json = base + '.json'
            else:
                phys_json = base + '.json'
    return sk_json, uemodel, skel_json, phys_json


# ---------------- per-asset extraction ----------------

def _extract_skeleton(skel_json):
    """Reference skeleton: local (parent-relative) bones + bone-relative sockets."""
    data = get_json_data(skel_json)
    skel = next((e for e in data if e.get('Type') == 'Skeleton'), None)
    bones = []
    sockets = []
    if skel is None:
        return bones, sockets
    rs = skel.get('ReferenceSkeleton', {})
    info = rs.get('FinalRefBoneInfo') or []
    pose = rs.get('FinalRefBonePose') or []
    name2i = {}
    for i, (bi, bp) in enumerate(zip(info, pose)):
        name2i[bi['Name']] = i
        rot = bp.get('Rotation') or {}
        tr = bp.get('Translation') or {}
        sc = bp.get('Scale3D') or {}
        bones.append({
            'name': bi['Name'],
            'parent': bi['ParentIndex'],
            'pos': [round(tr.get('X', 0), 3), round(tr.get('Y', 0), 3), round(tr.get('Z', 0), 3)],
            'rot': [round(rot.get('X', 0), 6), round(rot.get('Y', 0), 6),
                    round(rot.get('Z', 0), 6), round(rot.get('W', 1), 6)],
            'scale': [round(sc.get('X', 1), 4), round(sc.get('Y', 1), 4), round(sc.get('Z', 1), 4)],
        })
    # sockets exported as SkeletalMeshSocket elements of the skeleton package
    for e in data:
        if e.get('Type') != 'SkeletalMeshSocket':
            continue
        pr = e.get('Properties', {})
        loc = pr.get('RelativeLocation') or {}
        rot = pr.get('RelativeRotation') or {}
        bone_name = pr.get('BoneName', '')
        sockets.append({
            'name': pr.get('SocketName', ''),
            'bone': name2i.get(bone_name, -1),
            'loc': [round(loc.get('X', 0), 3), round(loc.get('Y', 0), 3), round(loc.get('Z', 0), 3)],
            'rot': [round(rot.get('Pitch', 0), 4), round(rot.get('Yaw', 0), 4), round(rot.get('Roll', 0), 4)],
        })
    return bones, sockets

def _merge_mesh_bones(mesh_bones, skel_bones, sockets):
    """Module bones = the mesh's own reference skeleton, then any SKEL-only bones.

    The shared USkeleton's ref pose is not the pose the mesh is bound to: it
    drifts with whichever mesh was merged into it last, and re-exports have
    shifted whole bone sets by 100x. The mesh's own skeleton matches its
    vertices, so its bones win. SKEL bones the mesh lacks (sockets or physics
    can still name them) are appended in SKEL order with their SKEL poses, which
    keeps parents before children. Socket bone indices are remapped in place.
    """
    bones = []
    for b in mesh_bones:
        b = dict(b)
        if b['scale'] is None:
            # Pre-v10 .uemodel has no bone scale; take the skeleton's.
            skel = next((s for s in skel_bones if s['name'] == b['name']), None)
            b['scale'] = skel['scale'] if skel else [1.0, 1.0, 1.0]
        bones.append(b)
    name2i = {b['name']: i for i, b in enumerate(bones)}
    for b in skel_bones:
        if b['name'] in name2i:
            continue
        parent = skel_bones[b['parent']]['name'] if b['parent'] >= 0 else None
        name2i[b['name']] = len(bones)
        bones.append({**b, 'parent': name2i.get(parent, -1)})
    for s in sockets:
        if s['bone'] >= 0:
            s['bone'] = name2i.get(skel_bones[s['bone']]['name'], -1)
    return bones

def _rot3(rot):
    return [round(rot.get('Pitch', 0), 4), round(rot.get('Yaw', 0), 4), round(rot.get('Roll', 0), 4)]

def _pos3(vec):
    return [round(vec.get('X', 0), 3), round(vec.get('Y', 0), 3), round(vec.get('Z', 0), 3)]

def _extract_physics(phys_json, name2i):
    """Physics asset AggGeom primitives, bone-relative (as authored)."""
    capsules, boxes, spheres = [], [], []
    data = get_json_data(phys_json)
    for e in data:
        pr = e.get('Properties', {})
        ag = pr.get('AggGeom')
        if not ag:
            continue
        bone = name2i.get(pr.get('BoneName', ''), -1)
        for sp in ag.get('SphylElems', []):
            capsules.append({
                'bone': bone,
                'center': _pos3(sp.get('Center') or {}),
                'rot': _rot3(sp.get('Rotation') or {}),
                'radius': round(sp.get('Radius', 0), 2),
                'length': round(sp.get('Length', 0), 2),
            })
        for bx in ag.get('BoxElems', []):
            boxes.append({
                'bone': bone,
                'center': _pos3(bx.get('Center') or {}),
                'rot': _rot3(bx.get('Rotation') or {}),
                'extent': [round(bx.get('X', 0), 2), round(bx.get('Y', 0), 2), round(bx.get('Z', 0), 2)],
            })
        for s in ag.get('SphereElems', []):
            spheres.append({
                'bone': bone,
                'center': _pos3(s.get('Center') or {}),
                'radius': round(s.get('Radius', 0), 2),
            })
    return capsules, boxes, spheres

def _asset_side(path):
    """'L'/'R' from a sided asset name (SK_Angler_ChassisLegR, PHYS_X_ShoulderL.0), else None."""
    name = os.path.basename(path or '').split('.')[0]
    if name.endswith(('L', '_L')):
        return 'L'
    if name.endswith(('R', '_R')):
        return 'R'
    return None

def _mirror_physics(capsules, boxes, spheres, bones, name2i):
    """Mirror bone-relative prims onto the opposite side's bones (_L <-> _R).

    Some meshes reuse the other side's physics asset (SK_Angler_ChassisLegR ->
    PHYS_Angler_ChassisLegL); the game mirrors it at runtime. Reflecting across the
    XZ plane: center Y negates, FRotator yaw/roll negate, pitch/extents unchanged.
    Exact when the L/R bone frames are mirror images (Y-negated positions, pitch-only
    rotations), which holds for these symmetric rigs.
    """
    swap = {'_L': '_R', '_R': '_L'}

    def other_bone(i):
        if i < 0:
            return i
        name = bones[i]['name']
        for a, b in swap.items():
            if a in name:
                return name2i.get(name.replace(a, b), i)
        return i

    def flip(v):
        return [v[0], -v[1] or 0.0, v[2]]

    for cap in capsules:
        cap['bone'] = other_bone(cap['bone'])
        cap['center'] = flip(cap['center'])
        cap['rot'] = [cap['rot'][0], -cap['rot'][1] or 0.0, -cap['rot'][2] or 0.0]
    for bx in boxes:
        bx['bone'] = other_bone(bx['bone'])
        bx['center'] = flip(bx['center'])
        bx['rot'] = [bx['rot'][0], -bx['rot'][1] or 0.0, -bx['rot'][2] or 0.0]
    for sp in spheres:
        sp['bone'] = other_bone(sp['bone'])
        sp['center'] = flip(sp['center'])

def _extract_bounds(sk_json):
    try:
        sk = next((e for e in get_json_data(sk_json) if e.get('Type') == 'SkeletalMesh'), None)
    except Exception:
        return None
    if sk is None:
        return None
    b = sk.get('ImportedBounds') or {}
    o = b.get('Origin') or {}
    ex = b.get('BoxExtent') or {}
    return {
        'origin': _pos3(o),
        'extent': _pos3(ex),
        'sphere_radius': round(b.get('SphereRadius', 0), 2),
    }

def _extract_adapters(adapter_refs):
    """Resolve each adapter BP -> its StaticMesh's 'Adapter' socket offset.

    That socket's RelativeLocation is the weapon root offset relative to the
    parent module's socket bone, applied by the game when mounting.
    """
    from utils import path_to_index
    adapters = []
    for ref in adapter_refs or []:
        mount_way = ref.get('mount_way')
        adapter_path = ref.get('adapter_path')
        offset = None
        try:
            bp_file = asset_path_to_file_path(adapter_path)
            bp_data = get_json_data(bp_file)
            bp_index = path_to_index(adapter_path) if isinstance(bp_data, list) else None
            bp_gen = bp_data[bp_index] if bp_index is not None else bp_data
            cdo = bp_gen.get('ClassDefaultObject') if bp_gen else None
            cdo_data = asset_to_data(cdo) if cdo else {}
            static_mesh_ref = (cdo_data.get('Properties') or {}).get('StaticMesh')
            if static_mesh_ref:
                sm_json = asset_path_to_file_path(static_mesh_ref['ObjectPath'])
                for e in get_json_data(sm_json):
                    if e.get('Type') == 'StaticMeshSocket' and (e.get('Properties') or {}).get('SocketName') == 'Adapter':
                        loc = (e.get('Properties') or {}).get('RelativeLocation') or {}
                        offset = [round(loc.get('X', 0), 3), round(loc.get('Y', 0), 3), round(loc.get('Z', 0), 3)]
                        break
        except Exception as e:
            logger.debug(f"Adapter socket resolution failed for {adapter_path}: {e}")
        adapters.append({'mount_way': mount_way, 'offset': offset})
    return [a for a in adapters if a['offset'] is not None]


# ---------------- per-module model ----------------

def _load_mesh_bones(module_id, uemodel):
    """The mesh's own reference skeleton, or None (falls back to the SKEL pose)."""
    uemodel_path = resolve_path_case_insensitive(uemodel)
    if not os.path.exists(uemodel_path):
        return None
    try:
        return load_ueformat_bones(uemodel_path)
    except Exception as e:
        logger.warning(f"Model extraction {module_id}: could not read mesh bones from {uemodel_path}, "
                       f"using the skeleton asset's ref pose: {e}")
        return None

def _has_rig(character_module):
    """Whether the Site can pose this module's bones: only a chassis whose Control Rig is parsed."""
    ref = getattr(character_module, 'chassis_animation_ref', None)
    if not ref:
        return False
    from parsers.chassis_animation import ChassisAnimation
    return bool(getattr(ChassisAnimation.get_from_ref(ref), 'rig_id', None))

def _load_skin(module_id, uemodel_path, bones):
    """A chassis mesh's skin, or None with an error: the Site can then draw it only unposed."""
    try:
        return load_ueformat_skin(uemodel_path, bones)
    except ValueError as e:
        logger.error(f"Model extraction {module_id}: no skin, so its legs cannot be posed: {e}")
        return None

def extract_module_model(character_module):
    """Build the minimal model structure for one CharacterModule. Returns dict or None."""
    mesh_refs = getattr(character_module, 'meshes', []) or []
    if not mesh_refs:
        return None

    has_rig = _has_rig(character_module)
    bones = []
    sockets = []
    capsules, boxes, spheres = [], [], []
    meshes = []
    bounds = None
    source = None

    for ref in mesh_refs:
        mesh_asset_path = ref.get('mesh_path')
        if not mesh_asset_path:
            continue
        try:
            sk_json, uemodel, skel_json, phys_json = _mesh_json_files(mesh_asset_path)
        except Exception as e:
            logger.debug(f"Model extraction {character_module.id}: could not resolve {mesh_asset_path}: {e}")
            continue

        name2i = {}
        if skel_json and os.path.exists(resolve_path_case_insensitive(skel_json)):
            try:
                m_bones, m_sockets = _extract_skeleton(skel_json)
                if not bones:
                    # First skeletal mesh defines the module skeleton; later
                    # components (e.g. the 4 chassis legs) share it.
                    mesh_bones = _load_mesh_bones(character_module.id, uemodel)
                    if mesh_bones:
                        m_bones = _merge_mesh_bones(mesh_bones, m_bones, m_sockets)
                    bones = m_bones
                    sockets = m_sockets
            except Exception as e:
                logger.debug(f"Model extraction {character_module.id}: skeleton failed: {e}")
        # Physics prims reference bones by name; always resolve against the
        # module skeleton (shared across the module's components).
        name2i = {b['name']: i for i, b in enumerate(bones)}

        if phys_json and os.path.exists(resolve_path_case_insensitive(phys_json)):
            try:
                m_caps, m_boxes, m_spheres = _extract_physics(phys_json, name2i)
                mesh_side, phys_side = _asset_side(mesh_asset_path), _asset_side(phys_json)
                if mesh_side and phys_side and mesh_side != phys_side:
                    _mirror_physics(m_caps, m_boxes, m_spheres, bones, name2i)
                # Tag each prim with its component's health pool (armor zone).
                armor_zone = ref.get('armor_zone')
                if armor_zone:
                    for prim in (*m_caps, *m_boxes, *m_spheres):
                        prim['armor_zone'] = armor_zone
                capsules.extend(m_caps); boxes.extend(m_boxes); spheres.extend(m_spheres)
            except Exception as e:
                logger.debug(f"Model extraction {character_module.id}: physics failed: {e}")

        if bounds is None:
            bounds = _extract_bounds(sk_json)
        if source is None:
            source = mesh_asset_path

        uemodel_path = resolve_path_case_insensitive(uemodel)
        if os.path.exists(uemodel_path):
            try:
                verts, indices = load_ueformat_mesh(uemodel_path)
                mesh = {
                    'asset': os.path.basename(sk_json)[:-len('.json')],
                    'verts': [round(v, 2) for v in verts],
                    'indices': [int(i) for i in indices],
                    'num_tris': len(indices) // 3,
                }
                if ref.get('armor_zone'):
                    mesh['armor_zone'] = ref['armor_zone']
                if has_rig:
                    mesh['skin'] = _load_skin(character_module.id, uemodel_path, bones)
                meshes.append(mesh)
            except Exception as e:
                logger.debug(f"Model extraction {character_module.id}: geometry failed for {uemodel_path}: {e}")

    if not meshes and not bones and not capsules and not boxes and not spheres:
        return None

    adapters = _extract_adapters(getattr(character_module, 'adapters', []) or [])

    return {
        'version': MODEL_FILE_VERSION,
        'id': character_module.id,
        'source': source,
        'coordinate_system': 'UE cm; X forward, Y right, Z up',
        'bounds': bounds,
        'bones': bones,
        'sockets': sockets,
        'adapters': adapters,
        'capsules': capsules,
        'boxes': boxes,
        'spheres': spheres,
        'meshes': meshes,
    }

def parse_models():
    """Extract and write a model for every parsed CharacterModule. Returns the count.

    Each model is written as soon as it is built and then dropped: held together,
    the models take about 2 GiB, the pipeline's peak (WRFrontiersDB G-0006-11).
    """
    from parsers.character_module import CharacterModule

    out_dir = os.path.join(OPTIONS.output_dir, 'Models')
    os.makedirs(out_dir, exist_ok=True)
    written = 0
    for cm_id, cm in CharacterModule.objects.items():
        try:
            model = extract_module_model(cm)
        except Exception as e:
            logger.warning(f"Model extraction failed for {cm_id}: {e}")
            continue
        if model is None:
            continue
        safe_id = cm_id.replace('/', '_')
        with open(os.path.join(out_dir, f'{safe_id}.json'), 'w', encoding='utf-8') as f:
            json.dump(model, f, separators=(',', ':'))
        written += 1
    logger.info(f"Wrote {written} module models to {out_dir}")
    return written

if __name__ == "__main__":
    parse_models()

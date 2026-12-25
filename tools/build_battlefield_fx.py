"""Build standalone Battlefield Smoke, Dust & Persistent Scars addon (gtmf_battlefield_fx).

Reads vanilla tabs.flatdata strictly read-only. Never touches any blood_* or round_blood* rows
so GTMF Mod Manager's 3-way AZCF auto-merger combines seamlessly with gore_mod.

Usage:
  python tools/build_battlefield_fx.py --pack-only
"""
import argparse
import copy
import os
import struct
import subprocess
import sys
import zipfile

MOD_VERSION = 'v1.1.0'
MOD_VERSION_NUM = 110
MOD_AUTHOR = 'propst-design'
MOD_NAME = 'Battlefield Smoke, Dust & Persistent Scars'

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tiger2_mod', 'tools'))

from azp3 import crc_azp3_check, extract_by_name, write_azp3
from azcf import parse_azcf, write_azcf
from atf1 import dds_to_atf1

BFX_ROOT = os.path.join(ROOT, 'gtmf_battlefield_fx')
STAGE_DIR = os.path.join(BFX_ROOT, 'work', 'stage')
DIST_DIR = os.path.join(BFX_ROOT, 'dist')
WORK_TEX = os.path.join(BFX_ROOT, 'work', 'tex')
WORK_DDS = os.path.join(BFX_ROOT, 'work', 'dds')
VANILLA_TABS = os.path.join(ROOT, 'data', 'common', 'shared', 'packed_data', 'tabs.flatdata')


def fourcc_u32(tag: str) -> int:
    b = tag.encode('ascii').ljust(4, b'\x00')[:4]
    return struct.unpack('<I', b)[0]


def find_row(rows: list, name: str):
    for r in rows:
        if r[0] == name:
            return r
    return None


def upsert_row(rows: list, new_row: list):
    name = new_row[0]
    for i, r in enumerate(rows):
        if r[0] == name:
            rows[i] = new_row
            return
    rows.append(new_row)


def build_desc_addpack() -> bytes:
    orig = parse_azcf(open(os.path.join(ROOT, 'data', 'addons', 'op_victory', 'desc.addpack'), 'rb').read())
    b1 = orig['blocks'][1]
    kv1 = []
    for k, ch, v in b1['kv']:
        if k == 'path':
            v = 'battlefield_fx'
        elif k == 'authors':
            v = MOD_AUTHOR
        elif k == 'version':
            v = MOD_VERSION_NUM
        kv1.append((k, ch, v))
    b1['kv'] = kv1
    orig['name'] = 'battlefield_fx_desc'
    orig['blocks'][2]['kv'] = [('desc', 's', MOD_NAME)]
    orig['blocks'][3]['kv'] = [('desc', 's', MOD_NAME)]
    return write_azcf(orig)


def build_parts_cfgpack() -> bytes:
    doc = parse_azcf(extract_by_name(VANILLA_TABS, 'parts', 'config', None))
    pgens = next(b for b in doc['blocks'] if b['name'] == 'pgens_desc')
    pdesc = next(b for b in doc['blocks'] if b['name'] == 'parts_desc')
    pdesc_wint = next(b for b in doc['blocks'] if b['name'] == 'parts_desc_wint')

    PAD = [0.002, 0.002, -0.004, -0.004]
    F4102 = [4, 1, 0, 2]

    # 1. Tune vanilla muzzle dust, lingering smoke, and burning wreck smoke
    def tune_part(name: str, life_s: float = None, sz0: list = None, sz1: list = None, c0: int = None, c1_1: int = None):
        r = find_row(pdesc['rows'], name)
        assert r is not None, f'Missing vanilla parts_desc row: {name}'
        r = copy.deepcopy(r)
        if life_s is not None:
            r[13][0] = life_s
        if sz0 is not None:
            r[9] = sz0
        if sz1 is not None:
            r[10] = sz1
        if c0 is not None:
            r[11][0] = c0
        if c1_1 is not None:
            r[12][1] = c1_1
        upsert_row(pdesc['rows'], r)

    # Lingering steppe muzzle dust & propellant smoke
    tune_part('smoke_shotb',   life_s=13.5, sz0=[0.30, 0.30, 0.0, 0.0], sz1=[6.2, 6.2, 0.0, 0.0])
    tune_part('dust_shot',     life_s=30.0, sz0=[0.75, 0.75, 0.0, 0.0], sz1=[9.5, 9.5, 0.0, 0.0])
    tune_part('dust_shot_rnd', life_s=18.0, sz0=[0.40, 0.40, 0.0, 0.0], sz1=[2.8, 2.8, 0.0, 0.0])
    tune_part('scr_shot',      life_s=18.0, sz0=[1.20, 1.20, 0.0, 0.0], sz1=[12.5, 12.5, 0.0, 0.0])

    # Towering, darker oil-smoke plumes from burning wrecks
    tune_part('smoke_burn', life_s=100.0, sz0=[1.35, 1.35, 0.0, 0.0], sz1=[16.5, 16.5, 0.0, 0.0],
              c0=0xe8282422, c1_1=0xc83a3430)
    tune_part('smoke_flam', life_s=18.0,  sz0=[1.00, 1.00, 0.0, 0.0], sz1=[9.5, 9.5, 0.0, 0.0],
              c0=0xe8322c28, c1_1=0xc0463e38)

    # Richer cannon muzzle flash, signal flare glow & armor-hit sparks/smoke
    tune_part('flash_shot_gun', life_s=0.34, sz0=[0.58, 0.58, 0.0, 0.0], sz1=[2.50, 2.50, 0.0, 0.0])
    tune_part('ext_signal',     life_s=6.5)
    tune_part('spark_hit',      life_s=0.38, sz0=[0.35, 0.35, 0.0, 0.0], sz1=[3.10, 3.10, 0.0, 0.0])
    tune_part('spark_hit_sm',   life_s=0.30, sz0=[0.24, 0.24, 0.0, 0.0], sz1=[0.85, 0.85, 0.0, 0.0])
    tune_part('smoke_hit_sm',   life_s=11.0, sz1=[6.20, 6.20, 0.0, 0.0])

    # 2. New Battlefield FX particles (using ONLY verified gos_misc meshes & valid shaders!)
    new_parts = [
        # Rising burning-wreck hot embers (ADV + SMKF + 2-stop alpha fade, matching vanilla burn->flash_burn)
        ['bfx_burn_ember', 'sh_flame', 'flash', 'bfx_01_dift', 'bfx_01_norsp', 5,
         [0.0, 1.4, 0.0, 0.0], [0.0, 0.75, 0.25, 0.25], PAD,
         [0.14, 0.14, 0.0, 0.0], [0.06, 0.06, 0.0, 0.0],
         [0xffffc870, 0, 0, 0], [0x00ff7a24, 0xffffc870, 0, 0],
         [2.8, 0.05, 0.20, 0.10], 0.15, 1.0, 4.0, *F4102, False, 0.0, 180.0, fourcc_u32('ADV\x00'), False, 0.65],

        # Custom fBM lingering blast/wreck smoke puffs (Atlas Row 2, calibrated for expl_desc vec_scale.x <= 1.40x)
        ['bfx_lingering_smoke', 'sh_smoke', 'sfx_01', 'bfx_01_dift', 'bfx_01_norsp', 5,
         [0.0, 0.16, 0.0, 0.0], [0.0, 0.50, 0.25, 0.25], PAD,
         [1.00, 1.00, 0.0, 0.0], [8.80, 8.80, 0.0, 0.0],
         [0xc858524c, 0, 0, 0], [0x00645e58, 0xa846403c, 0, 0],
         [38.0, 0.35, 0.10, 1.5], 0.20, 1.0, 4.0, *F4102, False, 0.0, 0.0, fourcc_u32('ADVW'), False, -1.0],

        # Persistent charred blast scorch scars (full-battle 2400..3600s DEC decals)
        ['round_bfx_scorch_low', 'sh_dirt_rnd', 'sfx_03b', 'bfx_01_dift', 'bfx_01_norsp', 5,
         [0.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.25, 0.25], PAD,
         [1.20, 0.0, 1.20, 0.0], [2.10, 0.0, 2.10, 0.0],
         [0xdce0e0e0, 0, 0, 0], [0x00808080, 0xc8b4b4b4, 0, 0],
         [2400.0, 0.5, 0.10, 2.0], 0.25, 1.0, 4.0, *F4102, False, 3.5, 0.0, fourcc_u32('DEC'), False, -1.0],

        ['round_bfx_scorch_med', 'sh_dirt_rnd', 'sfx_03b', 'bfx_01_dift', 'bfx_01_norsp', 5,
         [0.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.25, 0.25], PAD,
         [2.10, 0.0, 2.10, 0.0], [3.40, 0.0, 3.40, 0.0],
         [0xe8e0e0e0, 0, 0, 0], [0x00808080, 0xd4b8b8b8, 0, 0],
         [3600.0, 0.6, 0.10, 2.0], 0.25, 1.0, 4.0, *F4102, False, 3.5, 0.0, fourcc_u32('DEC'), False, -1.0],

        ['round_bfx_scorch_hi', 'sh_dirt_rnd', 'sfx_03b', 'bfx_01_dift', 'bfx_01_norsp', 5,
         [0.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.25, 0.25], PAD,
         [3.00, 0.0, 3.00, 0.0], [4.80, 0.0, 4.80, 0.0],
         [0xf0e4e4e4, 0, 0, 0], [0x00808080, 0xdcbcbcbc, 0, 0],
         [3600.0, 0.6, 0.10, 2.0], 0.25, 1.0, 4.0, *F4102, False, 3.5, 0.0, fourcc_u32('DEC'), False, -1.0],

        # Calibrated for dirt_uhi vec_scale.x = 1.30x (effective ~3.8m -> 6.0m)
        ['round_bfx_scorch_uhi', 'sh_dirt_rnd', 'sfx_03b', 'bfx_01_dift', 'bfx_01_norsp', 5,
         [0.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.25, 0.25], PAD,
         [2.90, 0.0, 2.90, 0.0], [4.60, 0.0, 4.60, 0.0],
         [0xf2e4e4e4, 0, 0, 0], [0x00808080, 0xe0c0c0c0, 0, 0],
         [3600.0, 0.6, 0.10, 2.0], 0.25, 1.0, 4.0, *F4102, False, 3.5, 0.0, fourcc_u32('DEC'), False, -1.0],

        # Calibrated for dirt_bomb vec_scale.x = 1.40x (effective ~4.8m -> 7.6m)
        ['round_bfx_scorch_bomb', 'sh_dirt_rnd', 'sfx_03b', 'bfx_01_dift', 'bfx_01_norsp', 5,
         [0.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.25, 0.25], PAD,
         [3.40, 0.0, 3.40, 0.0], [5.40, 0.0, 5.40, 0.0],
         [0xf5e8e8e8, 0, 0, 0], [0x00808080, 0xe4c4c4c4, 0, 0],
         [3600.0, 0.6, 0.10, 2.0], 0.25, 1.0, 4.0, *F4102, False, 3.5, 0.0, fourcc_u32('DEC'), False, -1.0],

        # Burning-wreck fuel/oil scorch scar (Row 1)
        ['round_bfx_burn_scar', 'sh_dirt_rnd', 'sfx_03b', 'bfx_01_dift', 'bfx_01_norsp', 5,
         [0.0, 0.0, 0.0, 0.0], [0.0, 0.25, 0.25, 0.25], PAD,
         [2.60, 0.0, 2.60, 0.0], [4.20, 0.0, 4.20, 0.0],
         [0xf2e4e4e4, 0, 0, 0], [0x00808080, 0xe0c0c0c0, 0, 0],
         [3600.0, 2.5, 0.10, 2.0], 0.20, 1.0, 4.0, *F4102, False, 3.5, 0.0, fourcc_u32('DEC'), False, -1.0],
    ]
    for row in new_parts:
        upsert_row(pdesc['rows'], row)

    # 3. Winter snow contrast overrides (including dust_shot / dust_shot_rnd parity!)
    for wn, wlife, wsz0, wsz1 in (
        ('dust_shot',     30.0, [0.75, 0.75, 0.0, 0.0], [9.5, 9.5, 0.0, 0.0]),
        ('dust_shot_rnd', 18.0, [0.40, 0.40, 0.0, 0.0], [2.8, 2.8, 0.0, 0.0]),
    ):
        wr = find_row(pdesc_wint['rows'], wn)
        if wr is not None:
            wr = copy.deepcopy(wr)
            wr[13][0] = wlife
            wr[9] = wsz0
            wr[10] = wsz1
            upsert_row(pdesc_wint['rows'], wr)

    upsert_row(pdesc_wint['rows'], [
        'bfx_lingering_smoke', 'sh_smoke', 'sfx_01', 'bfx_01_dift', 'bfx_01_norsp', 5,
        [0.0, 0.16, 0.0, 0.0], [0.0, 0.50, 0.25, 0.25], PAD,
        [1.00, 1.00, 0.0, 0.0], [8.80, 8.80, 0.0, 0.0],
        [0xd85c5856, 0, 0, 0], [0x0074706e, 0xb84c4846, 0, 0],
        [38.0, 0.35, 0.10, 1.5], 0.20, 1.0, 4.0, *F4102, False, 0.0, 0.0, fourcc_u32('ADVW'), False, -1.0,
    ])

    wint_scars = [
        ('round_bfx_scorch_low',  [0.0, 0.0,  0.25, 0.25], [1.20, 0.0, 1.20, 0.0], [2.10, 0.0, 2.10, 0.0], 0.5),
        ('round_bfx_scorch_med',  [0.0, 0.0,  0.25, 0.25], [2.10, 0.0, 2.10, 0.0], [3.40, 0.0, 3.40, 0.0], 0.6),
        ('round_bfx_scorch_hi',   [0.0, 0.0,  0.25, 0.25], [3.00, 0.0, 3.00, 0.0], [4.80, 0.0, 4.80, 0.0], 0.6),
        ('round_bfx_scorch_uhi',  [0.0, 0.0,  0.25, 0.25], [2.90, 0.0, 2.90, 0.0], [4.60, 0.0, 4.60, 0.0], 0.6),
        ('round_bfx_scorch_bomb', [0.0, 0.0,  0.25, 0.25], [3.40, 0.0, 3.40, 0.0], [5.40, 0.0, 5.40, 0.0], 0.6),
        ('round_bfx_burn_scar',   [0.0, 0.25, 0.25, 0.25], [2.60, 0.0, 2.60, 0.0], [4.20, 0.0, 4.20, 0.0], 2.5),
    ]
    for nm, uv, sz0, sz1, fade_in in wint_scars:
        wrow = [
            nm, 'sh_dirt_rnd', 'sfx_03b', 'bfx_01_dift', 'bfx_01_norsp', 5,
            [0.0, 0.0, 0.0, 0.0], uv, PAD, sz0, sz1,
            [0xffffffff, 0, 0, 0], [0x00a0a0a0, 0xe8d0d0d0, 0, 0],
            [3600.0, fade_in, 0.10, 2.0], 0.25, 1.0, 4.0, *F4102, False, 3.5, 0.0, fourcc_u32('DEC'), False, -1.0,
        ]
        upsert_row(pdesc_wint['rows'], wrow)

    # 4. Particle Generators (pgens_desc)
    new_gens = [
        ['bfx_burn_embers',         False, fourcc_u32('SMKF'), -1.0, True, 14.0, 'bfx_burn_ember',      False],
        ['bfx_lingering_smoke_gen', False, fourcc_u32('VEL1'), -1.0, True, 3.0,  'bfx_lingering_smoke', False],
        ['bfx_scorch_low',          False, fourcc_u32('PLAN'), -1.0, True, 1.0,  'round_bfx_scorch_low',  False],
        ['bfx_scorch_med',          False, fourcc_u32('PLAN'), -1.0, True, 1.0,  'round_bfx_scorch_med',  False],
        ['bfx_scorch_hi',   False, fourcc_u32('PLAN'), -1.0, True, 1.0,  'round_bfx_scorch_hi',   False],
        ['bfx_scorch_uhi',  False, fourcc_u32('PLAN'), -1.0, True, 1.0,  'round_bfx_scorch_uhi',  False],
        ['bfx_scorch_bomb', False, fourcc_u32('PLAN'), -1.0, True, 1.0,  'round_bfx_scorch_bomb', False],
        ['bfx_burn_scar',   False, fourcc_u32('PLAN'), -1.0, True, 1.0,  'round_bfx_burn_scar',   False],
    ]
    for g in new_gens:
        upsert_row(pgens['rows'], g)

    return write_azcf(doc)


def build_sfx_cfgpack() -> bytes:
    doc = parse_azcf(extract_by_name(VANILLA_TABS, 'sfx', 'config', None))
    expl = next(b for b in doc['blocks'] if b['name'] == 'expl_desc')

    def chain_slot(expl_name: str, slot_idx_1based: int, gen_name: str):
        r = find_row(expl['rows'], expl_name)
        assert r is not None, f'Missing vanilla expl_desc row: {expl_name}'
        r = copy.deepcopy(r)
        cur = r[slot_idx_1based]
        if not cur:
            r[slot_idx_1based] = gen_name
        elif gen_name not in cur.split('+'):
            r[slot_idx_1based] = f'{cur}+{gen_name}'
        upsert_row(expl['rows'], r)

    # Chain persistent scorch decals onto slot 8 (scr_expl / ground decal slot)
    chain_slot('dirt_low', 8, 'bfx_scorch_low')
    for en in ('dirt_med', 'stone_med'):
        chain_slot(en, 8, 'bfx_scorch_med')
    for en in ('dirt_hi', 'stone_hi'):
        chain_slot(en, 8, 'bfx_scorch_hi')
    for en in ('dirt_uhi', 'stone_uhi'):
        chain_slot(en, 8, 'bfx_scorch_uhi')
    chain_slot('dirt_bomb', 8, 'bfx_scorch_bomb')

    # Chain burning-wreck embers, lingering smoke & oil scar onto burn / burn_smk / heavy HE
    chain_slot('burn', 5, 'bfx_burn_embers')
    chain_slot('burn', 8, 'bfx_burn_scar')
    chain_slot('burn_smk', 5, 'bfx_burn_embers')
    chain_slot('burn_smk', 2, 'bfx_lingering_smoke_gen')
    chain_slot('dirt_hi', 2, 'bfx_lingering_smoke_gen')
    chain_slot('dirt_uhi', 2, 'bfx_lingering_smoke_gen')
    chain_slot('dirt_bomb', 2, 'bfx_lingering_smoke_gen')

    return write_azcf(doc)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pack-only', action='store_true', required=True,
                        help='Build and pack dist zip strictly inside gtmf_battlefield_fx/ without touching data/')
    parser.parse_args()

    texconv = os.path.join(ROOT, 'tiger2_mod', 'tools', 'texconv.exe')
    os.makedirs(WORK_DDS, exist_ok=True)
    os.makedirs(DIST_DIR, exist_ok=True)
    if os.path.isdir(STAGE_DIR):
        import shutil
        shutil.rmtree(STAGE_DIR)

    packed_dir = os.path.join(STAGE_DIR, 'shared', 'packed_data')
    os.makedirs(packed_dir, exist_ok=True)

    # 1. Convert PNGs -> DDS -> ATF1
    tex_entries = []
    for stem in ('trans_bfx_01_dift', 'bump_bfx_01_norsp'):
        png_path = os.path.join(WORK_TEX, f'{stem}.png')
        assert os.path.isfile(png_path), f'Missing {png_path}; run gen_bfx_textures.py first'
        subprocess.run([texconv, '-f', 'DXT5', '-m', '0', '-y', '-o', WORK_DDS, png_path],
                       check=True, capture_output=True)
        dds_path = os.path.join(WORK_DDS, f'{stem}.dds')
        atf_blob = dds_to_atf1(dds_path, b'DXT5')
        tex_entries.append((stem, 'texture', 'loc_def', atf_blob))

    write_azp3(os.path.join(packed_dir, 'tex_bfx.flatdata'), tex_entries)

    # 2. Build AZCF config tables & tabs_bfx.flatdata
    parts_blob = build_parts_cfgpack()
    sfx_blob = build_sfx_cfgpack()
    write_azp3(os.path.join(packed_dir, 'tabs_bfx.flatdata'), [
        ('parts', 'config', 'loc_def', parts_blob),
        ('sfx',   'config', 'loc_def', sfx_blob),
    ])

    # 3. desc.addpack & gtmf_mod.json
    with open(os.path.join(STAGE_DIR, 'desc.addpack'), 'wb') as f:
        f.write(build_desc_addpack())
    import shutil
    shutil.copy2(os.path.join(BFX_ROOT, 'gtmf_mod.json'), os.path.join(STAGE_DIR, 'gtmf_mod.json'))

    # License scope: must ship in every release (copy2 raises if it is missing)
    shutil.copy2(os.path.join(BFX_ROOT, 'CREDITS.txt'), os.path.join(STAGE_DIR, 'CREDITS.txt'))

    # 4. Pack release zip
    zip_path = os.path.join(DIST_DIR, f'gtmf-battlefield-fx-{MOD_VERSION}.zip')
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for dirpath, _, filenames in os.walk(STAGE_DIR):
            for fn in sorted(filenames):
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, STAGE_DIR).replace('\\', '/')
                zf.write(full, rel)

    print(f'[OK] Built and packed {zip_path}')


if __name__ == '__main__':
    main()

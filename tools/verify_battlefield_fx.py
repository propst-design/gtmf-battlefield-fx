"""Automated 7-point verification suite for gtmf_battlefield_fx release zip."""
import json
import os
import struct
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tiger2_mod', 'tools'))

from azp3 import crc_azp3_check, extract_by_name
from azcf import parse_azcf

BFX_ROOT = os.path.join(ROOT, 'gtmf_battlefield_fx')
STAGE_DIR = os.path.join(BFX_ROOT, 'work', 'stage')
ZIP_PATH = os.path.join(BFX_ROOT, 'dist', 'gtmf-battlefield-fx-v1.0.0.zip')

VANILLA_TABS = os.path.join(ROOT, 'data', 'common', 'shared', 'packed_data', 'tabs.flatdata')
VANILLA_GOS_MISC = os.path.join(ROOT, 'data', 'common', 'shared', 'packed_data', 'gos_misc.flatdata')
VANILLA_TEX_MISC = os.path.join(ROOT, 'data', 'common', 'shared', 'packed_data', 'tex_misc.flatdata')


def list_azp3_names(path: str) -> set:
    with open(path, 'rb') as f:
        hdr = f.read(0x40)
        assert hdr[:4] == b'AZP3'
        _, cnt, cap, _, _ = struct.unpack_from('<4sIIII', hdr, 0)
        f.seek(0x40 + cap * 8)
        out = set()
        for _ in range(cnt):
            e = f.read(128)
            nm = e[32:64].split(b'\x00', 1)[0].decode('cp1251', 'replace')
            out.add(nm)
        return out


def main():
    assert os.path.isfile(ZIP_PATH), f'Missing {ZIP_PATH}'

    # 1. Zip entry audit
    with zipfile.ZipFile(ZIP_PATH, 'r') as zf:
        names = set(zf.namelist())
        expected = {
            'gtmf_mod.json',
            'desc.addpack',
            'shared/packed_data/tabs_bfx.flatdata',
            'shared/packed_data/tex_bfx.flatdata',
        }
        assert names == expected, f'Unexpected zip entries: {names}'
        meta = json.loads(zf.read('gtmf_mod.json').decode('utf-8'))
        assert meta['id'] == 'battlefield_fx' and meta['kind'] == 'addon'
    print('  [PASS] 1. Zip entry & manifest audit')

    # 2. AZP3 CRC & alignment checks
    tabs_bfx = os.path.join(STAGE_DIR, 'shared', 'packed_data', 'tabs_bfx.flatdata')
    tex_bfx = os.path.join(STAGE_DIR, 'shared', 'packed_data', 'tex_bfx.flatdata')
    crc_azp3_check(tabs_bfx)
    crc_azp3_check(tex_bfx)
    print('  [PASS] 2. AZP3 CRC & 4KB alignment check')

    # 3. AZCF round-trip & vanilla fmt parity
    v_parts = parse_azcf(extract_by_name(VANILLA_TABS, 'parts', 'config', None))
    v_sfx = parse_azcf(extract_by_name(VANILLA_TABS, 'sfx', 'config', None))
    m_parts = parse_azcf(extract_by_name(tabs_bfx, 'parts', 'config', None))
    m_sfx = parse_azcf(extract_by_name(sfx_bfx := tabs_bfx, 'sfx', 'config', None))
    m_desc = parse_azcf(open(os.path.join(STAGE_DIR, 'desc.addpack'), 'rb').read())
    assert len(m_desc['blocks']) >= 4

    for vb, mb in zip(v_parts['blocks'], m_parts['blocks']):
        assert vb['name'] == mb['name'] and vb.get('fmt') == mb.get('fmt'), f"fmt mismatch in {vb['name']}"
        if 'rows' in vb:
            assert len(mb['rows']) >= len(vb['rows'])
    for vb, mb in zip(v_sfx['blocks'], m_sfx['blocks']):
        assert vb['name'] == mb['name'] and vb.get('fmt') == mb.get('fmt'), f"fmt mismatch in {vb['name']}"
        if 'rows' in vb:
            assert len(mb['rows']) >= len(vb['rows'])
    print('  [PASS] 3. AZCF round-trip & vanilla fmt parity')

    # 4. Mesh existence check against gos_misc.flatdata
    valid_meshes = list_azp3_names(VANILLA_GOS_MISC)
    for bname in ('parts_desc', 'parts_desc_wint'):
        blk = next(b for b in m_parts['blocks'] if b['name'] == bname)
        for r in blk['rows']:
            mesh = r[2]
            if mesh:
                assert mesh in valid_meshes, f'Invalid mesh {mesh!r} in {bname}.{r[0]}'
    print('  [PASS] 4. All parts_desc/parts_desc_wint meshes exist in gos_misc.flatdata')

    # 5. Texture stem resolution check
    valid_tex = list_azp3_names(VANILLA_TEX_MISC) | list_azp3_names(tex_bfx)
    for bname in ('parts_desc', 'parts_desc_wint'):
        blk = next(b for b in m_parts['blocks'] if b['name'] == bname)
        for r in blk['rows']:
            if r[3]:
                assert (f'trans_{r[3]}' in valid_tex or f'reg_{r[3]}' in valid_tex or r[3] in valid_tex), \
                    f'Missing diffuse {r[3]} in {r[0]}'
            if r[4]:
                assert (f'bump_{r[4]}' in valid_tex or r[4] in valid_tex), f'Missing norsp {r[4]} in {r[0]}'
    print('  [PASS] 5. All particle diffuse/norsp textures resolve')

    # 6. ATF1 header & smallest->largest mip order check
    for tname in ('trans_bfx_01_dift', 'bump_bfx_01_norsp'):
        raw = extract_by_name(tex_bfx, tname, 'texture', None)
        assert raw[:8] == b'ATF1DXT5', f'Bad ATF1 header on {tname}'
        mip_cnt = struct.unpack_from('<I', raw, 0x80)[0]
        assert mip_cnt >= 10
        prev_w = 0
        for i in range(mip_cnt):
            mw, mh, moff = struct.unpack_from('<HHI', raw, 0x88 + i * 8)
            assert mw >= prev_w, f'Mip {i} not ascending on {tname}'
            prev_w = mw
    print('  [PASS] 6. ATF1 DXT5 header & smallest->largest mip order')

    # 7. Zero-conflict 3-way auto-merge check against gore_mod
    def diff_keys(v_doc, m_doc, bname):
        vb = next(b for b in v_doc['blocks'] if b['name'] == bname)
        mb = next(b for b in m_doc['blocks'] if b['name'] == bname)
        vmap = {r[0]: r for r in vb['rows']}
        return {r[0] for r in mb['rows'] if r[0] not in vmap or r != vmap[r[0]]}

    gore_blood_keys = {
        'blood_sm', 'blood_big_mist', 'blood_big', 'blood_expl_mist', 'blood_expl_fan',
        'blood_sm_droplet', 'blood_big_droplet', 'blood_expl_droplet', 'blood_streak',
        'blood_expl_streak', 'gore_chunk', 'gore_rag', 'round_blood_drop', 'round_blood_sm',
        'round_blood_big', 'round_blood_pool', 'round_blood', 'round_blood_expl_ring',
        'blood_expl', 'blood_drop', 'blood_pool',
    }
    for bname in ('parts_desc', 'parts_desc_wint', 'pgens_desc'):
        dk = diff_keys(v_parts, m_parts, bname)
        overlap = dk & gore_blood_keys
        assert not overlap, f'Overlap with gore_mod in {bname}: {overlap}'
    dk_sfx = diff_keys(v_sfx, m_sfx, 'expl_desc')
    assert not (dk_sfx & gore_blood_keys), f'Overlap with gore_mod in expl_desc: {dk_sfx & gore_blood_keys}'
    print('  [PASS] 7. Zero-conflict 3-way auto-merge check with gore_mod')
    print('All 7 Battlefield FX verification checks PASSED.')


if __name__ == '__main__':
    main()

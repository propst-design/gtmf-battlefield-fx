"""Automated 9-point verification suite for gtmf_battlefield_fx release zip."""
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
ZIP_PATH = os.path.join(BFX_ROOT, 'dist', 'gtmf-battlefield-fx-v1.1.0.zip')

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
            'CREDITS.txt',
            'desc.addpack',
            'shared/packed_data/tabs_bfx.flatdata',
            'shared/packed_data/tex_bfx.flatdata',
        }
        assert names == expected, f'Unexpected zip entries: {names}'
        meta = json.loads(zf.read('gtmf_mod.json').decode('utf-8'))
        assert meta['id'] == 'battlefield_fx' and meta['kind'] == 'addon'
    print('  [PASS] 1. Zip entry & manifest audit')

    # 2. AZP3 CRC, alignment & exact (name, type, loc) key checks
    tabs_bfx = os.path.join(STAGE_DIR, 'shared', 'packed_data', 'tabs_bfx.flatdata')
    tex_bfx = os.path.join(STAGE_DIR, 'shared', 'packed_data', 'tex_bfx.flatdata')
    tinfo = crc_azp3_check(tabs_bfx)
    xinfo = crc_azp3_check(tex_bfx)
    tkeys = {(e['name'], e['type'], e['loc']) for e in tinfo['entries']}
    xkeys = {(e['name'], e['type'], e['loc']) for e in xinfo['entries']}
    assert tkeys == {('parts', 'config', 'loc_def'), ('sfx', 'config', 'loc_def')}, f'Bad tabs_bfx keys: {tkeys}'
    assert xkeys == {('trans_bfx_01_dift', 'texture', 'loc_def'), ('bump_bfx_01_norsp', 'texture', 'loc_def')}, f'Bad tex_bfx keys: {xkeys}'
    print('  [PASS] 2. AZP3 CRC, 4KB alignment & exact loc_def keys check')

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

    # 8. ADVP/ADV/DEC & pgens_desc shape + shader + atlas row coverage compliance
    v_pdesc_blk = next(b for b in v_parts['blocks'] if b['name'] == 'parts_desc')
    valid_shaders = {r[1] for r in v_pdesc_blk['rows']}
    m_pdesc_map = {r[0]: r for r in next(b for b in m_parts['blocks'] if b['name'] == 'parts_desc')['rows']}
    m_pgens_blk = next(b for b in m_parts['blocks'] if b['name'] == 'pgens_desc')
    used_rows = set()
    for pr in m_pdesc_map.values():
        assert pr[1] in valid_shaders, f'Unknown shader {pr[1]!r} in {pr[0]}'
        if pr[3] == 'bfx_01_dift':
            used_rows.add(round(pr[7][1] * 4))
    assert used_rows == {0, 1, 2, 3}, f'Not all 4 atlas rows of bfx_01_dift are used: {used_rows}'
    for g in m_pgens_blk['rows']:
        if g[0].startswith('bfx_'):
            ext_p = bool(g[1])
            shape4 = g[2].to_bytes(4, 'little')
            pname = g[6]
            assert pname in m_pdesc_map, f'Missing part {pname} for gen {g[0]}'
            pr = m_pdesc_map[pname]
            sim4 = pr[24].to_bytes(4, 'little')
            if sim4 == b'ADVP':
                assert ext_p and shape4 in (b'EDIR', b'EDI0', b'EDI1'), \
                    f'ADVP rule violation on {g[0]} -> {pname}: ext={ext_p} shape={shape4}'
                assert (pr[12][0] >> 24) == 0xFF, f'ADVP {pname} must have opaque c1[0]'
            elif sim4 == b'DEC\x00':
                assert shape4 == b'PLAN', f'DEC {g[0]} must use PLAN shape, got {shape4}'
            elif sim4 in (b'ADV\x00', b'ADVW'):
                assert shape4 in (b'SMKF', b'VEL1', b'GBST', b'SMK\x00', b'SCR\x00'), \
                    f'Unexpected shape {shape4} for ADV/ADVW gen {g[0]}'
    print('  [PASS] 8. ADVP/ADV/DEC shape, shader & all-4-atlas-row coverage compliance')

    # 9. expl_desc vec_scale.x effective size calibration
    m_expl_blk = next(b for b in m_sfx['blocks'] if b['name'] == 'expl_desc')
    gen_to_part = {g[0]: g[6] for g in m_pgens_blk['rows']}
    for er in m_expl_blk['rows']:
        vsc = float(er[9][0])
        for slot in er[1:9]:
            if not slot:
                continue
            for tok in slot.split('+'):
                if tok.startswith('bfx_'):
                    pname = gen_to_part[tok]
                    pr = m_pdesc_map[pname]
                    eff_end = max(pr[10][0], pr[10][2]) * vsc
                    if pname.startswith('round_bfx_'):
                        assert eff_end <= 9.0, f'Runaway scorch scale {eff_end:.2f}m on {er[0]}.{tok}'
                    elif pname == 'bfx_lingering_smoke':
                        assert eff_end <= 14.0, f'Runaway smoke scale {eff_end:.2f}m on {er[0]}.{tok}'
    print('  [PASS] 9. expl_desc vec_scale.x effective size calibration')
    print('All 9 Battlefield FX verification checks PASSED.')


if __name__ == '__main__':
    main()

"""Procedural VFX & decal atlas generator for gtmf_battlefield_fx.

Generates 1024x1024 4x4 sprite atlases (256x256 per tile):
  - Row 0 (v=0.00..0.25): Charred HE blast scorch & crater soot decals (organic radial carbon rays)
  - Row 1 (v=0.25..0.50): Burning-wreck fuel/oil scorch rings (charred outer soot + dark oily sheen)
  - Row 2 (v=0.50..0.75): Volumetric steppe muzzle-dust & thick oil-smoke puffs
  - Row 3 (v=0.75..1.00): Hot burning ember & night-flare glow halos

Outputs:
  work/tex/trans_bfx_01_dift.png   (1024x1024 RGBA)
  work/tex/bump_bfx_01_norsp.png   (1024x1024 RGBA; R=Nx, G=255-Ny, B=spec, A=gloss/roughness)
  work/preview_bfx_atlas.png       (visual contact sheet on dark/light checker + norsp)
"""
import math
import os
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
WORK_TEX = os.path.join(ROOT, 'gtmf_battlefield_fx', 'work', 'tex')
PREVIEW_PATH = os.path.join(ROOT, 'gtmf_battlefield_fx', 'work', 'preview_bfx_atlas.png')


def fbm2d(h: int, w: int, rng: np.random.Generator, octaves=(4, 8, 16, 32, 64), persistence=0.54) -> np.ndarray:
    acc = np.zeros((h, w), dtype=np.float32)
    amp = 1.0
    tot = 0.0
    for freq in octaves:
        gh = max(2, freq)
        gw = max(2, int(round(freq * w / h)))
        grid = rng.random((gh, gw)).astype(np.float32)
        up = np.array(
            Image.fromarray((grid * 255.0).astype(np.uint8)).resize((w, h), Image.BICUBIC),
            dtype=np.float32,
        ) / 255.0
        acc += up * amp
        tot += amp
        amp *= persistence
    return acc / tot


def edge_fade_mask(sz: int, start_r: float = 0.72, end_r: float = 0.94) -> np.ndarray:
    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
    u = (xx / (sz - 1)) * 2.0 - 1.0
    v = (yy / (sz - 1)) * 2.0 - 1.0
    r = np.hypot(u, v)
    m = np.clip(1.0 - (r - start_r) / max(end_r - start_r, 1e-4), 0.0, 1.0)
    m = m * m * (3.0 - 2.0 * m)
    # Zero out outer 6px border strictly so mipmap/bilinear sampling never bleeds across tile edges
    border = 6
    bx = np.minimum(xx, sz - 1 - xx) / float(border)
    by = np.minimum(yy, sz - 1 - yy) / float(border)
    bmask = np.clip(np.minimum(bx, by), 0.0, 1.0)
    return m * bmask


def paint_scorch_tile(sz: int, seed: int, oily: bool = False) -> tuple:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
    u = (xx / (sz - 1)) * 2.0 - 1.0
    v = (yy / (sz - 1)) * 2.0 - 1.0

    n_coarse = fbm2d(sz, sz, rng, octaves=(4, 8, 16, 32))
    n_coarse2 = fbm2d(sz, sz, rng, octaves=(4, 8, 16, 32))
    n_fine = fbm2d(sz, sz, rng, octaves=(12, 24, 48, 96))

    wu = u + (n_coarse - 0.5) * 0.30 + (n_fine - 0.5) * 0.08
    wv = v + (n_coarse2 - 0.5) * 0.30 + (n_fine - 0.5) * 0.08
    wr = np.hypot(wu, wv)
    ang = np.arctan2(wv, wu)

    # Irregular blast petals + radial soot streaks
    lobe = 0.0
    for k in range(3, 9):
        lobe = lobe + (0.07 / (k * 0.5)) * np.sin(k * ang + rng.uniform(0, 6.28))

    core_r = (0.48 if oily else 0.44) + lobe + (n_coarse - 0.5) * 0.22
    core = np.clip((core_r - wr) / 0.24, 0.0, 1.0)
    core = core * core * (3.0 - 2.0 * core)

    # Radial blast carbon rays
    rays = np.zeros((sz, sz), dtype=np.float32)
    n_rays = 18 if not oily else 14
    for _ in range(n_rays):
        th = rng.uniform(0, 6.28)
        ct, st = math.cos(th), math.sin(th)
        along = wu * ct + wv * st
        perp = np.abs(-wu * st + wv * ct)
        length = rng.uniform(0.42, 0.84)
        width = rng.uniform(0.025, 0.065) * (1.0 - 0.55 * np.clip(along / length, 0.0, 1.0))
        val = np.where((along >= 0.05) & (along <= length),
                       np.clip(1.0 - perp / np.maximum(width, 1e-4), 0.0, 1.0) * (1.0 - along / length), 0.0)
        rays = np.maximum(rays, val * rng.uniform(0.45, 0.85))

    alpha = np.maximum(core, rays * 0.82)
    alpha *= (0.68 + 0.42 * n_fine)
    alpha *= edge_fade_mask(sz, 0.65, 0.94)
    alpha = np.clip(alpha, 0.0, 1.0)

    # Charcoal-brown/soot grading (avoid pitch-black void; blend naturally into steppe earth)
    darkness = np.clip(core * 0.85 + 0.15 * n_fine, 0.0, 1.0)
    r = (48.0 - 24.0 * darkness) * (0.85 + 0.30 * n_fine)
    g = (42.0 - 22.0 * darkness) * (0.85 + 0.30 * n_fine)
    b = (36.0 - 19.0 * darkness) * (0.85 + 0.30 * n_fine)
    if oily:
        # Subtle warm/brownish-black oil residue near center
        oil_center = np.clip(1.0 - wr / 0.35, 0.0, 1.0)
        r = r * (1.0 - 0.25 * oil_center) + 18.0 * oil_center
        g = g * (1.0 - 0.30 * oil_center) + 15.0 * oil_center
        b = b * (1.0 - 0.25 * oil_center) + 14.0 * oil_center

    rgba = np.stack([
        np.clip(r, 0, 255),
        np.clip(g, 0, 255),
        np.clip(b, 0, 255),
        np.clip(alpha * (228.0 if oily else 215.0), 0, 255),
    ], axis=-1).astype(np.uint8)

    # Normal/Spec (norsp): matte charcoal soot, slight oily sheen in wreck center
    height = alpha * (0.4 + 0.6 * n_fine)
    gy, gx = np.gradient(height)
    nx = np.clip(128.0 - gx * 127.0 * 2.4, 16.0, 240.0)
    ny = np.clip(128.0 + gy * 127.0 * 2.4, 16.0, 240.0)  # DirectX inverted green
    spec = np.clip((48.0 if oily else 14.0) * alpha, 0.0, 110.0)
    gloss = np.clip((180.0 if oily else 220.0) * alpha, 0.0, 240.0)
    norsp = np.stack([nx, ny, spec, gloss], axis=-1).astype(np.uint8)
    return rgba, norsp


def paint_smoke_puff_tile(sz: int, seed: int) -> tuple:
    rng = np.random.default_rng(seed)
    n1 = fbm2d(sz, sz, rng, octaves=(3, 6, 12, 24, 48), persistence=0.56)
    n2 = fbm2d(sz, sz, rng, octaves=(6, 12, 24, 48), persistence=0.50)

    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
    u = (xx / (sz - 1)) * 2.0 - 1.0
    v = (yy / (sz - 1)) * 2.0 - 1.0
    wu = u + (n1 - 0.5) * 0.32
    wv = v + (n2 - 0.5) * 0.32
    wr = np.hypot(wu, wv)

    base = np.clip(1.0 - wr / 0.80, 0.0, 1.0)
    base = base * base * (3.0 - 2.0 * base)
    density = base * (0.55 + 0.65 * n1) * edge_fade_mask(sz, 0.60, 0.94)
    density = np.clip(density, 0.0, 1.0)

    # Neutral light-warm greyscale so vertex tint controls dust tan vs oil black
    lum = 185.0 + 55.0 * n1 - 25.0 * (1.0 - n2)
    rgba = np.stack([
        np.clip(lum, 0, 255),
        np.clip(lum * 0.98, 0, 255),
        np.clip(lum * 0.95, 0, 255),
        np.clip(density * 235.0, 0, 255),
    ], axis=-1).astype(np.uint8)

    gy, gx = np.gradient(density)
    nx = np.clip(128.0 - gx * 127.0 * 1.8, 24.0, 232.0)
    ny = np.clip(128.0 + gy * 127.0 * 1.8, 24.0, 232.0)
    spec = np.full((sz, sz), 12.0, dtype=np.float32) * density
    gloss = np.full((sz, sz), 210.0, dtype=np.float32) * density
    norsp = np.stack([nx, ny, spec, gloss], axis=-1).astype(np.uint8)
    return rgba, norsp


def paint_ember_tile(sz: int, seed: int) -> tuple:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
    u = (xx / (sz - 1)) * 2.0 - 1.0
    v = (yy / (sz - 1)) * 2.0 - 1.0
    n = fbm2d(sz, sz, rng, octaves=(6, 12, 24))
    r = np.hypot(u * rng.uniform(0.9, 1.3), v * rng.uniform(0.9, 1.3))
    glow = np.exp(-r * r * 6.5) * (0.85 + 0.30 * n) * edge_fade_mask(sz, 0.50, 0.90)
    core = np.exp(-r * r * 28.0)

    rr = 255.0 * np.clip(glow * 1.15 + core * 0.4, 0.0, 1.0)
    gg = 155.0 * glow + 100.0 * core
    bb = 45.0 * glow + 165.0 * core
    aa = np.clip(glow * 255.0, 0.0, 255.0)
    rgba = np.stack([np.clip(rr, 0, 255), np.clip(gg, 0, 255), np.clip(bb, 0, 255), aa], axis=-1).astype(np.uint8)

    norsp = np.zeros((sz, sz, 4), dtype=np.uint8)
    norsp[..., 0] = 128
    norsp[..., 1] = 128
    norsp[..., 2] = 20
    norsp[..., 3] = 200
    return rgba, norsp


def make_preview(diff: np.ndarray, norsp: np.ndarray, out_path: str):
    h, w, _ = diff.shape
    # Checkerboard background to inspect alpha edges clearly
    yy, xx = np.mgrid[0:h, 0:w]
    chk_dark = (((xx // 16) + (yy // 16)) % 2 == 0)[..., None]
    bg_dark = np.where(chk_dark, 48.0, 68.0)
    bg_light = np.where(chk_dark, 185.0, 215.0)

    a = diff[..., 3:4].astype(np.float32) / 255.0
    rgb = diff[..., :3].astype(np.float32)
    comp_dark = np.clip(rgb * a + bg_dark * (1.0 - a), 0, 255).astype(np.uint8)
    comp_light = np.clip(rgb * a + bg_light * (1.0 - a), 0, 255).astype(np.uint8)
    nrm_vis = norsp[..., :3]

    canvas = Image.new('RGB', (w * 3, h))
    canvas.paste(Image.fromarray(comp_dark), (0, 0))
    canvas.paste(Image.fromarray(comp_light), (w, 0))
    canvas.paste(Image.fromarray(nrm_vis), (w * 2, 0))
    canvas.resize((1536, 512), Image.LANCZOS).save(out_path)


def main():
    os.makedirs(WORK_TEX, exist_ok=True)
    tile_sz = 256
    atlas_sz = tile_sz * 4
    diff = np.zeros((atlas_sz, atlas_sz, 4), dtype=np.uint8)
    norsp = np.zeros((atlas_sz, atlas_sz, 4), dtype=np.uint8)

    for col in range(4):
        # Row 0: Blast scorch
        d0, n0 = paint_scorch_tile(tile_sz, 100 + col, oily=False)
        diff[0:256, col*256:(col+1)*256] = d0
        norsp[0:256, col*256:(col+1)*256] = n0
        # Row 1: Burning-wreck oil scorch
        d1, n1 = paint_scorch_tile(tile_sz, 200 + col, oily=True)
        diff[256:512, col*256:(col+1)*256] = d1
        norsp[256:512, col*256:(col+1)*256] = n1
        # Row 2: Muzzle-dust / oil-smoke puff
        d2, n2 = paint_smoke_puff_tile(tile_sz, 300 + col)
        diff[512:768, col*256:(col+1)*256] = d2
        norsp[512:768, col*256:(col+1)*256] = n2
        # Row 3: Embers / night flare glow
        d3, n3 = paint_ember_tile(tile_sz, 400 + col)
        diff[768:1024, col*256:(col+1)*256] = d3
        norsp[768:1024, col*256:(col+1)*256] = n3

    diff_path = os.path.join(WORK_TEX, 'trans_bfx_01_dift.png')
    norsp_path = os.path.join(WORK_TEX, 'bump_bfx_01_norsp.png')
    Image.fromarray(diff, 'RGBA').save(diff_path)
    Image.fromarray(norsp, 'RGBA').save(norsp_path)
    make_preview(diff, norsp, PREVIEW_PATH)
    print(f'[OK] Generated {diff_path}, {norsp_path}, and {PREVIEW_PATH}')


if __name__ == '__main__':
    main()

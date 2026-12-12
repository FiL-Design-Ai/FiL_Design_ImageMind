"""Unit tests for FiL Tile Diffusion Engine (common/upscale_diffusion.py)
and in-place diffusion mode of FiLUpscaleTileCalc.
"""

from __future__ import annotations

import numpy as np
import torch

from FiL_Design_ImageMind.common.tile_calc import compute_layout
from FiL_Design_ImageMind.common.upscale_diffusion import (
    get_tile_traversal_indices,
    run_tile_diffusion_pipeline,
)


class FakeVAE:
    """Mock VAE for fast testing without GPU memory overhead."""

    def encode(self, pixels: torch.Tensor) -> torch.Tensor:
        # pixels: [B, H, W, 3] -> latent [B, 4, H // 8, W // 8]
        b, h, w, _ = pixels.shape
        return torch.zeros((b, 4, max(1, h // 8), max(1, w // 8)), dtype=torch.float32)

    def decode(self, samples: torch.Tensor) -> torch.Tensor:
        # samples: [B, 4, lh, lw] -> pixels [B, lh * 8, lw * 8, 3]
        b, _, lh, lw = samples.shape
        return torch.full((b, lh * 8, lw * 8, 3), 0.75, dtype=torch.float32)


class FakeModel:
    """Mock ComfyUI model."""
    load_device = torch.device("cpu")


def test_tile_traversal_linear():
    indices = get_tile_traversal_indices(cols=3, rows=2, mode="Linear")
    assert indices == [0, 1, 2, 3, 4, 5]


def test_tile_traversal_chess():
    # Grid 3x2:
    # (0,0)=0 (w), (0,1)=1 (b), (0,2)=2 (w)
    # (1,0)=3 (b), (1,1)=4 (w), (1,2)=5 (b)
    # White: [0, 2, 4], Black: [1, 3, 5]
    indices = get_tile_traversal_indices(cols=3, rows=2, mode="Chess")
    assert indices == [0, 2, 4, 1, 3, 5]


def test_tile_traversal_single_tile():
    assert get_tile_traversal_indices(cols=1, rows=1, mode="Chess") == [0]


def test_run_tile_diffusion_pipeline_linear_and_chess(monkeypatch):
    # Mock sample_unified to pass through latent
    def fake_sample_unified(model, *, seed, steps, cfg, sampler_name, scheduler, positive, negative, latent, denoise):
        return latent

    monkeypatch.setattr("FiL_Design_ImageMind.common.upscale_diffusion.sample_unified", fake_sample_unified)

    # 512x512 canvas, 2x2 grid of 256x256 tiles with 32px overlap
    aw, ah = 512, 512
    tw, th = 288, 288
    layout = compute_layout(aw, ah, tw, th, 32, 32)

    test_image = torch.full((1, ah, aw, 3), 0.5, dtype=torch.float32)
    fake_vae = FakeVAE()
    fake_model = FakeModel()

    # Linear pass
    out_canvas, tiles = run_tile_diffusion_pipeline(
        image=test_image,
        layout=layout,
        tw=tw,
        th=th,
        model=fake_model,
        vae=fake_vae,
        positive=[[torch.zeros((1, 1, 768)), {}]],
        negative=[[torch.zeros((1, 1, 768)), {}]],
        seed=42,
        steps=10,
        cfg=7.0,
        denoise=0.25,
        traversal_mode="Linear",
        seam_fix_mode="None",
    )

    assert out_canvas.shape == (1, ah, aw, 3)
    assert tiles.shape[0] == layout.tile_count
    assert tiles.shape[1] == th
    assert tiles.shape[2] == tw

    # Chess pass
    out_chess, tiles_chess = run_tile_diffusion_pipeline(
        image=test_image,
        layout=layout,
        tw=tw,
        th=th,
        model=fake_model,
        vae=fake_vae,
        positive=[[torch.zeros((1, 1, 768)), {}]],
        negative=[[torch.zeros((1, 1, 768)), {}]],
        seed=42,
        steps=10,
        cfg=7.0,
        denoise=0.25,
        traversal_mode="Chess",
        seam_fix_mode="None",
    )
    assert out_chess.shape == (1, ah, aw, 3)


def test_run_tile_diffusion_pipeline_band_pass_seam_fix(monkeypatch):
    def fake_sample_unified(model, *, seed, steps, cfg, sampler_name, scheduler, positive, negative, latent, denoise):
        return latent

    monkeypatch.setattr("FiL_Design_ImageMind.common.upscale_diffusion.sample_unified", fake_sample_unified)

    aw, ah = 512, 512
    tw, th = 288, 288
    layout = compute_layout(aw, ah, tw, th, 32, 32)
    test_image = torch.full((1, ah, aw, 3), 0.5, dtype=torch.float32)

    out_canvas, _ = run_tile_diffusion_pipeline(
        image=test_image,
        layout=layout,
        tw=tw,
        th=th,
        model=FakeModel(),
        vae=FakeVAE(),
        positive=[[torch.zeros(1), {}]],
        negative=None,
        cfg=1.0,
        seed=42,
        steps=10,
        traversal_mode="Chess",
        seam_fix_mode="Band Pass",
        seam_fix_denoise=0.15,
        seam_fix_width=64,
    )
    assert out_canvas.shape == (1, ah, aw, 3)


def test_run_tile_diffusion_pipeline_half_tile_seam_fix(monkeypatch):
    def fake_sample_unified(model, *, seed, steps, cfg, sampler_name, scheduler, positive, negative, latent, denoise):
        return latent

    monkeypatch.setattr("FiL_Design_ImageMind.common.upscale_diffusion.sample_unified", fake_sample_unified)

    aw, ah = 512, 512
    tw, th = 288, 288
    layout = compute_layout(aw, ah, tw, th, 32, 32)
    test_image = torch.full((1, ah, aw, 3), 0.5, dtype=torch.float32)

    out_canvas, _ = run_tile_diffusion_pipeline(
        image=test_image,
        layout=layout,
        tw=tw,
        th=th,
        model=FakeModel(),
        vae=FakeVAE(),
        positive=[[torch.zeros(1), {}]],
        negative=None,
        cfg=1.0,
        seed=42,
        steps=10,
        traversal_mode="Chess",
        seam_fix_mode="Half Tile",
        seam_fix_denoise=0.15,
    )
    assert out_canvas.shape == (1, ah, aw, 3)


def test_node_execute_in_place_diffusion(monkeypatch):
    from FiL_Design_ImageMind.nodes.node_ultimate_upscale import FiLUltimateUpscale

    def fake_sample_unified(model, *, seed, steps, cfg, sampler_name, scheduler, positive, negative, latent, denoise):
        return latent

    monkeypatch.setattr("FiL_Design_ImageMind.common.upscale_diffusion.sample_unified", fake_sample_unified)

    img = np.full((1, 256, 256, 3), 0.5, dtype=np.float32)
    fake_model = FakeModel()
    fake_vae = FakeVAE()

    result = FiLUltimateUpscale.execute(
        image=img,
        scale_by=2.0,
        tile_size=512,
        overlap=64,
        model=fake_model,
        vae=fake_vae,
        positive=[[torch.zeros(1), {}]],
        cfg=1.0,
        steps=15,
        denoise=0.20,
        traversal_mode="Chess",
        seam_fix_mode="Band Pass",
    )

    out_img, tiles = result[0], result[1]
    assert out_img.shape == (1, 512, 512, 3)
    assert tiles.shape[1] == 512 and tiles.shape[2] == 512

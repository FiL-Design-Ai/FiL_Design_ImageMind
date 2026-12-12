"""Unit tests for FiLUltimateUpscale node."""

from __future__ import annotations

import torch

from FiL_Design_ImageMind.nodes.node_ultimate_upscale import FiLUltimateUpscale


class FakeVAE:
    def encode(self, pixels: torch.Tensor) -> torch.Tensor:
        b, h, w, _ = pixels.shape
        return torch.zeros((b, 4, max(1, h // 8), max(1, w // 8)), dtype=torch.float32)

    def decode(self, samples: torch.Tensor) -> torch.Tensor:
        b, _, lh, lw = samples.shape
        return torch.full((b, lh * 8, lw * 8, 3), 0.75, dtype=torch.float32)


class FakeModel:
    load_device = torch.device("cpu")


def test_ultimate_upscale_schema():
    schema = FiLUltimateUpscale.GET_SCHEMA()
    assert schema.node_id == "FiLUltimateUpscale"
    assert schema.display_name == "👑 Ultimate Upscale"
    input_names = [inp.id for inp in schema.inputs]
    assert "image" in input_names
    assert "scale_by" in input_names
    assert "tile_size" in input_names
    assert "denoise" in input_names
    assert "seam_fix_mode" in input_names
    output_names = [out.display_name for out in schema.outputs]
    assert output_names == ["image", "tiles"]


def test_ultimate_upscale_execute_no_model():
    img = torch.zeros((1, 128, 128, 3), dtype=torch.float32)
    out_img, tiles = FiLUltimateUpscale.execute(
        image=img,
        scale_by=2.0,
        tile_size=128,
        overlap=32,
    )
    assert isinstance(out_img, torch.Tensor)
    assert isinstance(tiles, torch.Tensor)
    # 128 * 2 = 256
    assert out_img.shape[1] == 256
    assert out_img.shape[2] == 256


def test_ultimate_upscale_execute_with_diffusion(monkeypatch):
    def fake_sample_unified(model, *, seed, steps, cfg, sampler_name, scheduler, positive, negative, latent, denoise):
        return latent

    monkeypatch.setattr(
        "FiL_Design_ImageMind.common.upscale_diffusion.sample_unified",
        fake_sample_unified,
    )

    img = torch.full((1, 128, 128, 3), 0.5, dtype=torch.float32)
    out_img, tiles = FiLUltimateUpscale.execute(
        image=img,
        model=FakeModel(),
        vae=FakeVAE(),
        positive=[[torch.zeros((1, 1, 8)), {}]],
        cfg=1.0,
        scale_by=2.0,
        tile_size=128,
        overlap=32,
        denoise=0.35,
        steps=5,
        traversal_mode="Chess",
        seam_fix_mode="Band Pass",
        seam_fix_denoise=0.20,
    )
    assert isinstance(out_img, torch.Tensor)
    assert out_img.shape[1] == 256
    assert out_img.shape[2] == 256
    assert tiles.ndim == 4


def test_ultimate_upscale_execute_none_image():
    out_img, tiles = FiLUltimateUpscale.execute(image=None)
    assert out_img is not None
    assert tiles is not None


def test_ultimate_upscale_execute_with_diffusion_multi_batch(monkeypatch):
    def fake_sample_unified(model, *, seed, steps, cfg, sampler_name, scheduler, positive, negative, latent, denoise):
        return latent

    monkeypatch.setattr(
        "FiL_Design_ImageMind.common.upscale_diffusion.sample_unified",
        fake_sample_unified,
    )

    # 2 images in batch
    img = torch.full((2, 128, 128, 3), 0.5, dtype=torch.float32)
    out_img, tiles = FiLUltimateUpscale.execute(
        image=img,
        model=FakeModel(),
        vae=FakeVAE(),
        positive=[[torch.zeros((1, 1, 8)), {}]],
        cfg=1.0,
        scale_by=2.0,
        tile_size=128,
        overlap=32,
        denoise=0.35,
        steps=5,
        traversal_mode="Linear",
        seam_fix_mode="Half Tile",
        seam_fix_denoise=0.20,
    )
    assert isinstance(out_img, torch.Tensor)
    assert out_img.shape[0] == 2
    assert out_img.shape[1] == 256
    assert out_img.shape[2] == 256
    assert tiles.ndim == 4

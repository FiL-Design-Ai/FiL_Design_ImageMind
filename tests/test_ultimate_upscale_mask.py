"""Pixel protection, mask routing and legacy compatibility without model inference."""
import pytest
import torch

from FiL_Design_ImageMind.common import upscale_diffusion as engine
from FiL_Design_ImageMind.common.tile_calc import compute_layout
from FiL_Design_ImageMind.common.upscale_mask import (
    blend_refinement, latent_refine_mask, prepare_refine_mask, validate_refine_strength,
)
from FiL_Design_ImageMind.nodes.node_ultimate_upscale import FiLUltimateUpscale


class LossyVAE:
    def encode(self, pixels):
        return pixels.movedim(-1, 1)

    def decode(self, samples):
        return torch.full_like(samples.movedim(1, -1), 0.9)


@pytest.fixture
def sampler(monkeypatch):
    calls = []

    def sample(**kwargs):
        calls.append(kwargs["latent"].get("noise_mask"))
        return kwargs["latent"]

    monkeypatch.setattr(engine, "sample_unified", sample)
    monkeypatch.setattr(engine.comfy.model_management, "soft_empty_cache", lambda: None)
    return calls


def run(image, mask=None, **kwargs):
    h, w = image.shape[1:3]
    return engine.run_tile_diffusion_pipeline(
        image, compute_layout(w, h, 64, 64, 16, 16), 64, 64,
        object(), LossyVAE(), [[torch.zeros(1), {}]], None, cfg=1,
        refine_mask=mask, **kwargs,
    )


def test_mask_resize_preserves_black_support_and_broadcasts():
    image = torch.zeros(2, 3, 5, 3)
    mask = torch.zeros(1, 3, 5)
    mask[:, :, 3:] = 0.5
    result = prepare_refine_mask(mask, image, 64, 64)
    support = torch.nn.functional.interpolate(mask.unsqueeze(1), (64, 64), mode="nearest-exact")[:, 0]
    assert result.shape == (2, 64, 64)
    assert torch.equal(result[0], result[1])
    assert torch.count_nonzero(result[0][support[0] == 0]) == 0
    assert result.max() <= 0.5


@pytest.mark.parametrize("mask", [torch.zeros(8, 8), torch.zeros(1, 4, 8),
    torch.zeros(3, 8, 8), torch.full((1, 8, 8), float("nan")), torch.full((1, 8, 8), 1.1)])
def test_bad_masks_are_rejected(mask):
    with pytest.raises(ValueError, match="Ultimate Upscale"):
        prepare_refine_mask(mask, torch.zeros(2, 8, 8, 3), 64, 64)


@pytest.mark.parametrize("strength", [-1, 1.01, float("nan"), float("inf")])
def test_bad_strength_is_rejected(strength):
    with pytest.raises(ValueError, match="refine_strength"):
        validate_refine_strength(strength)


def test_soft_mask_and_strength_mix_once_and_keep_exact_endpoints():
    base = torch.full((1, 1, 3, 3), 0.2, dtype=torch.float64)
    refined = torch.full_like(base, 0.8)
    mask = torch.tensor([[[0.0, 0.5, 1.0]]])
    result = blend_refinement(base, refined, mask, 0.5)
    torch.testing.assert_close(result[0, 0, :, 0], torch.tensor([0.2, 0.35, 0.5], dtype=base.dtype))
    assert torch.equal(result[:, :, :1], base[:, :, :1])
    assert result.dtype == base.dtype and result.device == base.device
    assert blend_refinement(base, refined, None, 1.0) is refined


@pytest.mark.parametrize("strength, mask", [(0.0, None), (1.0, torch.zeros(1, 65, 79))])
def test_node_disabled_refinement_needs_no_vae_or_conditioning(monkeypatch, strength, mask):
    from FiL_Design_ImageMind.nodes import node_ultimate_upscale as node
    monkeypatch.setattr(node, "run_tile_diffusion_pipeline", lambda **kwargs: pytest.fail("Must skip diffusion"))
    image = torch.rand(2, 65, 79, 3)
    expected = FiLUltimateUpscale.execute(image, scale_by=1, tile_size=64)
    result = FiLUltimateUpscale.execute(image, model=object(), scale_by=1, tile_size=64,
                                       refine_strength=strength, refine_mask=mask)
    assert torch.equal(result[0], expected[0])
    assert torch.equal(result[1], expected[1])


@pytest.mark.parametrize("height,width", [(64, 64), (64, 112), (112, 64), (112, 112)])
@pytest.mark.parametrize("seam", ["None", "Band Pass", "Half Tile"])
@pytest.mark.parametrize("order,batch", [("Linear", 1), ("Chess", 3)])
def test_protection_survives_assembly_and_all_seam_modes(sampler, height, width, seam, order, batch):
    image = torch.rand(1, height, width, 3) * 0.3
    mask = torch.zeros(1, height, width)
    mask[:, :, width // 2:] = 1
    result, tiles = run(image, mask, refine_strength=0.6, seam_fix_mode=seam,
                        traversal_mode=order, batch_size=batch)
    assert torch.equal(result[mask == 0], image[mask == 0])
    assert torch.any(result[mask == 1] != image[mask == 1])
    for idx, (sx, sy, ex, ey) in enumerate(compute_layout(width, height, 64, 64, 16, 16).tile_rects):
        protected = mask[0, sy:ey, sx:ex] == 0
        assert torch.equal(tiles[idx][protected], image[0, sy:ey, sx:ex][protected])
    assert sampler and all(m is not None for m in sampler)


def test_black_tiles_are_not_sampled_in_a_mixed_batch(sampler):
    image = torch.zeros(1, 64, 160, 3)
    mask = torch.zeros(1, 64, 160)
    mask[:, :, 112:] = 1
    _, tiles = run(image, mask, batch_size=3)
    assert len(sampler) == 1 and sampler[0].shape[0] == 1
    assert torch.equal(tiles[:2], torch.zeros_like(tiles[:2]))


@pytest.mark.parametrize("individual", [False, True])
def test_masks_follow_image_batch_items(sampler, individual):
    image = torch.rand(2, 64, 64, 3) * 0.3
    mask = torch.ones(2 if individual else 1, 64, 64)
    if individual:
        mask[1] = 0
    result, _ = run(image, mask)
    assert len(sampler) == (1 if individual else 2)
    if individual:
        assert torch.equal(result[1], image[1])


@pytest.mark.parametrize("shape", [(2, 4, 3, 5), (2, 4, 1, 3, 5)])
def test_latent_masks_use_actual_dimensions_without_mixing_batch_and_time(shape):
    mask = torch.stack([torch.zeros(17, 29), torch.full((17, 29), 0.5)])
    noise_mask = latent_refine_mask(mask, torch.zeros(shape))
    assert noise_mask.shape == (shape[0], 1, *shape[2:])
    assert torch.count_nonzero(noise_mask[0]) == 0
    assert torch.all(noise_mask[1] == 0.5)
    from comfy.sampler_helpers import prepare_mask
    stock_mask = prepare_mask(noise_mask, shape, torch.device("cpu"))
    assert stock_mask.shape == shape
    assert torch.count_nonzero(stock_mask[0]) == 0
    assert torch.all(stock_mask[1] == 0.5)


@pytest.mark.parametrize("not_video", [False, True])
def test_video_vae_keeps_tiles_independent_in_one_sampling_batch(sampler, not_video):
    class VideoVAE:
        latent_dim = 3

        def encode(self, pixels):
            sizes.append(len(pixels))
            samples = pixels.movedim(-1, 1)
            if self.not_video:
                return samples.unsqueeze(2)
            return samples.movedim(1, 0).unsqueeze(0)[:, :, ::4]

        def decode(self, samples):
            return samples.movedim(1, -1)

    sizes = []
    vae = VideoVAE()
    vae.not_video = not_video
    tiles = torch.rand(3, 32, 32, 3)
    mask = torch.tensor([0.25, 0.5, 1.0])[:, None, None].expand(-1, 32, 32)
    result = engine._sample_and_decode_tile_batch(
        tiles, object(), vae, [], [], 42, 4, 1.0, "euler", "simple", 0.2, refine_mask=mask,
    )
    assert sizes == ([3] if not_video else [1, 1, 1])
    assert len(sampler) == 1
    assert torch.equal(sampler[0][:, 0, 0], mask)
    assert torch.equal(result, tiles)


def test_legacy_defaults_equal_white_mask_and_full_strength(sampler):
    image = torch.rand(1, 112, 112, 3) * 0.3
    expected = run(image)
    actual = run(image, torch.ones(1, 112, 112))
    assert torch.equal(expected[0], actual[0])
    assert torch.equal(expected[1], actual[1])


def test_new_schema_fields_append_after_existing_inputs():
    names = [inp.id for inp in FiLUltimateUpscale.GET_SCHEMA().inputs]
    assert names[-3:] == ["batch_size", "refine_mask", "refine_strength"]
    # A default alone does not let the server validate pre-mask API graphs.
    strength = FiLUltimateUpscale.GET_SCHEMA().inputs[-1]
    assert strength.optional and strength.default == 1.0


def test_pipeline_soft_mask_mix_is_not_applied_twice(sampler):
    image = torch.full((1, 64, 64, 3), 0.2)
    result, tiles = run(image, torch.full((1, 64, 64), 0.5), refine_strength=0.5)
    torch.testing.assert_close(result, torch.full_like(result, 0.375))
    torch.testing.assert_close(tiles, torch.full_like(tiles, 0.375))


def test_node_protects_projected_mask_on_odd_source_dimensions(sampler):
    image = torch.rand(1, 65, 79, 3) * 0.3
    mask = torch.zeros(1, 65, 79)
    mask[:, :, 40:] = 1
    base, _ = FiLUltimateUpscale.execute(image, scale_by=1, tile_size=64)
    result, _ = FiLUltimateUpscale.execute(
        image, model=object(), vae=LossyVAE(), positive=[[torch.zeros(1), {}]], cfg=1,
        scale_by=1, tile_size=64, refine_mask=mask, seam_fix_mode="Half Tile",
    )
    projected = prepare_refine_mask(mask, image, 128, 128)
    assert torch.equal(result[projected == 0], base[projected == 0])


@pytest.mark.parametrize("mode", ["Band Pass", "Half Tile"])
def test_fully_protected_seam_windows_skip_vae_and_sampler(mode):
    class ForbiddenVAE:
        def encode(self, pixels):
            pytest.fail("Protected seam must not encode or sample")

    image = torch.rand(1, 112, 112, 3)
    layout = compute_layout(112, 112, 64, 64, 16, 16)
    args = dict(canvas=image, layout=layout, model=object(), vae=ForbiddenVAE(),
                positive=[], negative=[], seed=0, steps=5, cfg=1,
                sampler_name="euler", scheduler="normal", refine_mask=torch.zeros(1, 112, 112))
    if mode == "Band Pass":
        result = engine.apply_band_pass_seam_fix(**args)
    else:
        result = engine.apply_half_tile_seam_fix(tw=64, th=64, **args)
    assert torch.equal(result, image)

import pytest
import torch

from comfy.sample import fix_empty_latent_channels
from comfy.supported_models import Krea2, QwenImage
from comfy_extras.nodes_flux import EmptyFlux2LatentImage
from comfy_extras.nodes_hunyuan import EmptyHunyuanLatentVideo
from comfy_extras.nodes_minimax_h3 import MiniMaxH3ImageConditioning
from comfy_extras.nodes_resolution import ResolutionSelector
from comfy_extras.nodes_sd3 import EmptySD3LatentImage
from nodes import EmptyLatentImage

from FiL_Design_ImageMind.common.model_resolution import PROFILES, calculate_resolution
from FiL_Design_ImageMind.nodes.node_model_resolution import FiLModelResolution


@pytest.mark.parametrize(("profile", "ratio", "mp", "expected"), [
    ("minimax_h3_image", "21:9", 8, (4416, 1888)),
    ("minimax_h3_image", "9:21", 8, (1888, 4416)),
    ("minimax_h3_image", "16:9", 8, (3872, 2176)),
    ("minimax_h3_image", "1:1", 16, (4096, 4096)),
    ("minimax_h3_image", "21:9", 16, (6272, 2688)),
    ("minimax_h3_image", "1:1", 20, (4576, 4576)),
    ("krea_2", "1:1", 0.5, (720, 720)),
    ("krea_2", "1:1", 1, (1024, 1024)),
    ("krea_2", "1:1", 4, (2048, 2048)),
    ("krea_2", "1:1", (1032 / 1024) ** 2, (1024, 1024)),
    ("z_image", "1:1", 1, (1024, 1024)),
    ("z_image", "1:1", 1.56, (1280, 1280)),
    ("qwen_image", "1:1", 1.68, (1328, 1328)),
    ("sdxl", "1:1", 1, (1024, 1024)),
    ("flux_1", "1:1", 1, (1024, 1024)),
    ("flux_2", "1:1", 4, (2048, 2048)),
    ("moss_image", "1:1", 0.25, (512, 512)),
    ("moss_image", "1:1", 1.5, (1248, 1248)),
    ("moss_image", "1:1", 2, (1456, 1456)),
    ("moss_image", "1:1", 4, (2048, 2048)),
    ("ideogram_4_6_dev", "1:1", 0.0625, (256, 256)),
    ("ideogram_4_6_dev", "6:1", 0.0625, (1536, 256)),
    ("ideogram_4_6_dev", "1:6", 0.25, (256, 1536)),
    ("ideogram_4_6_dev", "1:1", 2.25, (1536, 1536)),
    ("ideogram_4_6_dev", "1:1", 16, (4096, 4096)),
    ("ideogram_4_6_dev", "6:1", 16, (8160, 1360)),
    ("hidream_i1_dev", "1:1", 1, (1024, 1024)),
    ("wan_21", "26:15", 0.38, (832, 480)),
    ("wan_21", "16:9", 0.88, (1280, 720)),
])
def test_dimensions(profile, ratio, mp, expected):
    assert calculate_resolution(profile, ratio, mp) == expected


def test_matches_stock_resolution_selector_and_manual_ratio():
    expected = ResolutionSelector.execute("21:9 (Ultrawide)", 8, 32).result
    assert calculate_resolution("minimax_h3_image", " 21 : 9 ", 8) == expected


@pytest.mark.parametrize("ratio", ["5:4", "9:7", "4:3", "7:5", "3:2", "8:5", "5:3",
                                   "16:9", "2:1", "19:9", "21:9", "3:1", "32:9"])
@pytest.mark.parametrize("profile", list(PROFILES))
def test_preset_extremes_and_inverse(ratio, profile):
    inverse = ":".join(reversed(ratio.split(":")))
    p = PROFILES[profile]
    for mp in {p["min_mp"], p["default_mp"], *p["quick_mp"], p["max_mp"]}:
        width, height = calculate_resolution(profile, ratio, mp)
        assert (height, width) == calculate_resolution(profile, inverse, mp)
        assert width % p["multiple"] == height % p["multiple"] == 0
        assert p["min_side"] <= height <= width <= p["max_side"]
        if profile == "ideogram_4_6_dev":
            assert width <= 6 * height and width * height <= 4096**2


@pytest.mark.parametrize(("profile", "ratio", "mp"), [
    ("unknown", "1:1", 8),
    ("moss_image", "1:1", 0.24),
    ("moss_image", "1:1", 4.01),
    ("ideogram_4_6_dev", "1:7", 1),
    ("ideogram_4_6_dev", "1:1", 0.0624),
    ("ideogram_4_6_dev", "7:1", 1),
    ("ideogram_4_6_dev", "1:1", 16.01),
    ("minimax_h3_image", "0:1", 8),
    ("minimax_h3_image", "-2:1", 8),
    ("minimax_h3_image", "1.5:1", 8),
    ("minimax_h3_image", "1:999999999", 8),
    ("minimax_h3_image", "1:1", float("nan")),
    ("minimax_h3_image", "1:1", float("inf")),
    ("minimax_h3_image", "1:1", 20.01),
    ("krea_2", "1:1", 0.49),
    ("krea_2", "1:1", 4.01),
    ("z_image", "1:1", 2.26),
])
def test_rejects_invalid_input(profile, ratio, mp):
    assert isinstance(FiLModelResolution.validate_inputs(profile, ratio, mp), str)
    with pytest.raises(ValueError):
        FiLModelResolution.execute(profile, ratio, mp)


def assert_latent_matches(actual, expected, shape):
    assert actual.keys() == expected.keys()
    samples = actual["samples"]
    assert tuple(samples.shape) == shape
    assert samples.dtype == expected["samples"].dtype
    assert samples.device == expected["samples"].device
    assert torch.equal(samples, expected["samples"])
    assert {k: v for k, v in actual.items() if k != "samples"} == {
        k: v for k, v in expected.items() if k != "samples"
    }


class TextEncoderStub:
    def tokenize(self, *args, **kwargs):
        return []

    def encode_from_tokens_scheduled(self, tokens):
        return []


@pytest.mark.parametrize(("ratio", "shape"), [
    ("21:9", (1, 24, 1, 118, 276)), ("9:21", (1, 24, 1, 276, 118)),
])
def test_h3_matches_conditioning(ratio, shape):
    width, height, latent = FiLModelResolution.execute("minimax_h3_image", ratio, 8).result
    _, stock = MiniMaxH3ImageConditioning.execute(TextEncoderStub(), "", width, height).result
    assert_latent_matches(latent, stock, shape)


class LatentFormatStub:
    def __init__(self, latent_format):
        self.latent_format = latent_format

    def get_model_object(self, name):
        assert name == "latent_format"
        return self.latent_format


@pytest.mark.parametrize(("profile", "model", "stock_node", "shape"), [
    ("krea_2", Krea2, lambda w, h: EmptyLatentImage().generate(w, h)[0], (1, 16, 1, 128, 128)),
    ("qwen_image", QwenImage, lambda w, h: EmptySD3LatentImage.execute(w, h).result[0], (1, 16, 1, 166, 166)),
])
def test_model_matches_stock_latent_after_sampler_adaptation(profile, model, stock_node, shape):
    width, height, latent = FiLModelResolution.execute(profile, "1:1", PROFILES[profile]["default_mp"]).result
    stock = stock_node(width, height)
    model = LatentFormatStub(model.latent_format())
    stock["samples"] = fix_empty_latent_channels(model, stock["samples"], stock["downscale_ratio_spacial"])
    assert_latent_matches(latent, stock, shape)
    assert fix_empty_latent_channels(model, latent["samples"], latent["downscale_ratio_spacial"]) is latent["samples"]


@pytest.mark.parametrize("profile", ["z_image", "flux_1", "hidream_i1_dev"])
def test_matches_stock_sd3_latent(profile):
    width, height, latent = FiLModelResolution.execute(profile, "1:1", 1).result
    stock, = EmptySD3LatentImage.execute(width, height).result
    assert_latent_matches(latent, stock, (1, 16, 128, 128))


def test_sdxl_matches_stock_latent():
    width, height, latent = FiLModelResolution.execute("sdxl", "1:1", 1).result
    stock, = EmptyLatentImage().generate(width, height)
    assert_latent_matches(latent, stock, (1, 4, 128, 128))


@pytest.mark.parametrize("profile", ["flux_2", "ideogram_4_6_dev", "moss_image"])
def test_flux2_matches_stock_latent(profile):
    width, height, latent = FiLModelResolution.execute(profile, "16:9", 1).result
    assert (width, height) == (1360, 768)
    stock, = EmptyFlux2LatentImage.execute(width, height).result
    assert_latent_matches(latent, stock, (1, 128, 48, 85))


def test_wan_matches_one_frame_of_stock_video_latent():
    width, height, latent = FiLModelResolution.execute("wan_21", "26:15", 0.38).result
    stock, = EmptyHunyuanLatentVideo.execute(width, height, length=1).result
    assert_latent_matches(latent, stock, (1, 16, 1, 60, 104))

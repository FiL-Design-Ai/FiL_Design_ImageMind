"""Model-specific dimensions and empty LATENT for ComfyUI V3."""

import torch
from comfy import model_management
from comfy_api.latest import io
from comfy_extras.nodes_flux import EmptyFlux2LatentImage
from comfy_extras.nodes_sd3 import EmptySD3LatentImage
from nodes import EmptyLatentImage

from ..common.contracts.nodes.model_resolution import CONTRACT
from ..common.model_resolution import DEFAULT_PROFILE, DEFAULT_RATIO, MAX_MP, MIN_MP, MP_STEP, PROFILES, calculate_resolution


class FiLModelResolution(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="FiLModelResolution",
            display_name=CONTRACT.title,
            category=CONTRACT.category,
            description=CONTRACT.description,
            inputs=[
                io.Combo.Input("profile", options=list(PROFILES), default=DEFAULT_PROFILE),
                io.String.Input("aspect_ratio", default=DEFAULT_RATIO),
                io.Float.Input("megapixels", default=PROFILES[DEFAULT_PROFILE]["default_mp"],
                               min=MIN_MP, max=MAX_MP, step=MP_STEP),
            ],
            outputs=[io.Int.Output("width"), io.Int.Output("height"), io.Latent.Output("latent")],
        )

    @classmethod
    def validate_inputs(cls, profile: str, aspect_ratio: str, megapixels: float) -> bool | str:
        try:
            calculate_resolution(profile, aspect_ratio, megapixels)
        except ValueError as exc:
            return str(exc)
        return True

    @classmethod
    def execute(cls, profile: str, aspect_ratio: str, megapixels: float) -> io.NodeOutput:
        width, height = calculate_resolution(profile, aspect_ratio, megapixels)
        latent_format = PROFILES[profile]["latent"]
        if latent_format == "sdxl":
            latent, = EmptyLatentImage().generate(width, height)
        elif latent_format == "sd3":
            latent = EmptySD3LatentImage.execute(width, height).result[0]
        elif latent_format == "flux2":
            latent = EmptyFlux2LatentImage.execute(width, height).result[0]
        elif latent_format == "wan21":
            latent = {
                "samples": torch.zeros(
                    (1, 16, 1, height // 8, width // 8),
                    device=model_management.intermediate_device(),
                    dtype=model_management.intermediate_dtype(),
                ),
                "downscale_ratio_spacial": 8,
            }
        elif latent_format == "h3_image":
            latent = {
                "samples": torch.zeros(
                    (1, 24, 1, height // 16, width // 16), device=model_management.intermediate_device(),
                ),
            }
        else:
            raise ValueError(f"Unsupported latent format: {latent_format}")
        return io.NodeOutput(width, height, latent)

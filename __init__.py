"""FiL Design ImageMind custom nodes for ComfyUI (V3 API)."""

try:
    from typing import override
except ImportError:  # Python 3.10/3.11 — the decorator is documentation-only
    def override(method):  # type: ignore[misc]
        return method

from comfy_api.latest import ComfyExtension, io

from . import server_routes
from .common.release_gate import filter_release_nodes

WEB_DIRECTORY = "./frontend/dist"

# Try registering server routes immediately when imported by ComfyUI
try:
    server_routes.register_routes()
except Exception as e:
    import logging
    logging.getLogger("FiL_Design_ImageMind").warning("Initial server_routes registration deferred: %s", e)


class FiLExtension(ComfyExtension):
    @override
    async def on_load(self) -> None:
        from server import PromptServer

        from .common.pause_gate import prepare_pause_prompt

        PromptServer.instance.add_on_prompt_handler(prepare_pause_prompt)
        try:
            server_routes.register_routes()
        except Exception as e:
            import logging
            logging.getLogger("FiL_Design_ImageMind").error("Failed to register server routes on_load: %s", e)

    @override
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        from .nodes.node_seed import FiLSeed
        from .nodes.node_provider import FiLProviderLoader
        from .nodes.node_scanner import FiLOpticScanner
        from .nodes.node_photo_reconstruction import FiLPhotoReconstruction
        from .nodes.node_cleaner import FiLNeuroCleaner
        from .nodes.node_upscale import FiLUpscaleTileCalc
        from .nodes.node_upscale_simple import FiLUpscaleSimple
        from .nodes.node_tile_assembly import FiLTileAssembly
        from .nodes.node_ksampler import FiLKSampler
        from .nodes.node_two_stage_sampler_v2 import FiLTwoStageSamplerV2
        from .nodes.node_save_image import FiLSaveImage
        from .nodes.node_hiresfix import FiLHighResFix
        from .nodes.node_noise_control import FiLNoiseControl
        from .nodes.node_decomposer import FiLImageDecomposer
        from .nodes.node_style_mixer import FiLStyleMixer
        from .nodes.node_cinema_rig import FiLCinemaRig
        from .nodes.node_color_wizard import FiLColorWizard
        from .nodes.node_switch import FiLSignalSwitch
        from .nodes.node_dataset import FiLDatasetForge
        from .nodes.node_channel import FiLChannel
        from .nodes.node_model_cycler import FiLModelCycler
        from .nodes.node_lora_loader import FiLLoraLoader
        from .nodes.node_edit_encoder import FiLEditEncoder
        from .nodes.node_prompt_director import FiLPromptDirector
        from .nodes.node_prompter import FiLPrompter
        from .nodes.node_show_any import FiLShowAny
        from .nodes.node_pause import FiLPause
        from .nodes.node_krea2_tiled_diffusion import FiLKrea2TiledDiffusion
        from .nodes.node_latent_upscale_pro import FiLLatentUpscalePro
        from .nodes.node_lora_prompter import FiLLoraPrompter
        from .nodes.node_ultimate_upscale import FiLUltimateUpscale
        from .nodes.node_model_resolution import FiLModelResolution
        return filter_release_nodes([
            FiLSeed,
            FiLProviderLoader,
            FiLOpticScanner,
            FiLPhotoReconstruction,
            FiLNeuroCleaner,
            FiLUpscaleTileCalc,
            FiLUpscaleSimple,
            FiLTileAssembly,
            FiLKSampler,
            FiLTwoStageSamplerV2,
            FiLSaveImage,
            FiLHighResFix,
            FiLNoiseControl,
            FiLImageDecomposer,
            FiLStyleMixer,
            FiLCinemaRig,
            FiLColorWizard,
            FiLSignalSwitch,
            FiLDatasetForge,
            FiLChannel,
            FiLModelCycler,
            FiLLoraLoader,
            FiLEditEncoder,
            FiLPromptDirector,
            FiLPrompter,
            FiLShowAny,
            FiLPause,
            FiLKrea2TiledDiffusion,
            FiLLatentUpscalePro,
            FiLLoraPrompter,
            FiLUltimateUpscale,
            FiLModelResolution,
        ])


async def comfy_entrypoint() -> FiLExtension:
    """ComfyUI V3 extension entry point."""
    server_routes.register_routes()
    return FiLExtension()

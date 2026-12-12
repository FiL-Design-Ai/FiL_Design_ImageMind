"""Native ComfyUI V3 two-stage image sampler."""
from comfy_api.latest import io

from ..common.brand import CATEGORY_SAMPLING
from ..common.sampling import _sampler_list

UPSCALE_METHODS = ["nearest-exact", "bilinear", "area", "bicubic", "bislerp"]


class FiLTwoStageSampler(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        samplers, schedulers = _sampler_list()
        inputs = [
            io.Model.Input("stage1_model", display_name="Stage 1 model (RAW)"),
            io.Model.Input("stage2_model", display_name="Stage 2 model (Turbo / refine)"),
            io.Conditioning.Input("positive", display_name="Positive"),
            io.Conditioning.Input("negative", display_name="Negative"),
            io.Latent.Input("latent", display_name="Latent"),
            io.Conditioning.Input("stage2_positive", display_name="Stage 2 positive", optional=True),
            io.Conditioning.Input("stage2_negative", display_name="Stage 2 negative", optional=True),
            io.Vae.Input("vae", display_name="VAE", optional=True,
                         tooltip="Matching VAE to decode the final latent. Without VAE, only the IMAGE branch is blocked; LATENT outputs remain available."),
            io.Int.Input("seed", display_name="Seed", default=0, min=0, max=0xFFFFFFFFFFFFFFFF, control_after_generate=True),
            io.Float.Input("handoff_percent", display_name="Handoff position", default=16.67, min=0, max=100, step=0.01,
                           tooltip="Manual mode: percent of Stage 1 schedule before handing off. 0 runs only Stage 2; 100 runs only Stage 1. Step fields are full schedule lengths."),
        ]
        for index, steps, cfg in [(1, 52, 4.0), (2, 12, 1.0)]:
            inputs.extend([
                io.Int.Input(f"stage{index}_steps", display_name=f"Stage {index} schedule steps", default=steps, min=2, max=10000,
                             tooltip="Full schedule length. Only the portion before or after handoff runs; the report shows executed steps."),
                io.Float.Input(f"stage{index}_cfg", display_name=f"Stage {index} CFG", default=cfg, min=0, max=100, step=0.1),
                io.Combo.Input(f"stage{index}_sampler_name", display_name=f"Stage {index} sampler", options=samplers, default="euler"),
                io.Combo.Input(f"stage{index}_scheduler", display_name=f"Stage {index} scheduler", options=schedulers, default="simple" if "simple" in schedulers else schedulers[0]),
            ])
        inputs.extend([
            io.Int.Input("final_width", display_name="Final width", default=0, min=0, max=16384, step=8,
                         tooltip="Final width in pixels. 0 keeps the aspect ratio from Final height; both 0 keeps the input size, or uses the Quality profile scale in Auto."),
            io.Int.Input("final_height", display_name="Final height", default=0, min=0, max=16384, step=8,
                         tooltip="Final height in pixels. 0 keeps the aspect ratio from Final width; both 0 keeps the input size, or uses the Quality profile scale in Auto."),
            io.Combo.Input("upscale_method", display_name="Latent resize method", options=UPSCALE_METHODS, default="bislerp"),
            io.Boolean.Input("zero_negative_stage2", display_name="Zero Stage 2 negative", default=False,
                             tooltip="Replace the Stage 2 negative with explicit zero conditioning. Off keeps the negative as supplied."),
            io.Combo.Input("preview_method", display_name="Live preview", options=["auto", "latent2rgb", "taesd", "none"], default="auto",
                           tooltip="Live preview during both stages, independent of startup preview=none. TAESD may fall back to latent2rgb if its decoder is missing."),
            io.Combo.Input("settings_mode", display_name="Settings mode", options=["manual", "auto"], default="manual",
                           tooltip="Manual uses the stage controls below. Auto applies the selected quality profile and chooses a valid handoff."),
            io.Combo.Input("auto_profile", display_name="Quality profile", options=["fast", "balanced", "maximum_detail"], default="maximum_detail",
                           tooltip="Auto mode targets 12, 16 or 20 executed steps. With both final sizes at 0 it also scales the latent 1x, 1.5x or 2x."),
        ])
        return io.Schema(
            node_id="FiLTwoStageSampler", display_name="🎲 Two-Stage Sampler", category=CATEGORY_SAMPLING,
            description="Two-stage image sampling with RAW-to-refine handoff, optional latent upscaling, live preview and a settings report.",
            inputs=inputs,
            outputs=[io.Latent.Output("latent", display_name="latent", tooltip="Final latent after any Stage 2 resize."),
                     io.Latent.Output("stage1_latent", display_name="stage1_latent", tooltip="Latent before any resize. It may still contain handoff noise; at a skipped Stage 1 it is the input latent."),
                     io.String.Output("report", display_name="report"),
                     io.Image.Output("image", display_name="image",
                                     tooltip="Final decoded image. Connect VAE to enable this branch; no placeholder image is produced.")],
            search_aliases=["two stage", "krea", "base", "refine", "sigma"],
        )

    @classmethod
    def execute(cls, vae=None, preview_method="auto", **kwargs):
        from ..common.two_stage_sampling import run_two_stage
        from ..common.sampling import _decode
        from comfy_execution.graph_utils import ExecutionBlocker
        import json

        latent, stage1_latent, report = run_two_stage(preview_method=preview_method, **kwargs)
        image = (_decode(vae, latent) if vae is not None else
                 ExecutionBlocker("Two-Stage Sampler: connect VAE to enable the image output."))
        report_data = json.loads(report)
        report_data["image_status"] = "decoded" if vae is not None else "unavailable_no_vae"
        return io.NodeOutput(latent, stage1_latent, json.dumps(report_data, indent=2), image)

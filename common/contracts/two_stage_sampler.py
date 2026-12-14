"""Widget contract for the native two-stage sampler."""
from .schema import NodeContract, NodeInputs, NodeOutput
from .widgets import _bool, _int, _float, _combo, _samplers, _schedulers
from ..brand import CATEGORY_SAMPLING

widgets = [
    _int("seed", 0, 0, 0xFFFFFFFFFFFFFFFF, label="Seed"),
    _float("handoff_percent", 16.67, 0, 100, 0.01, label="Handoff position",
           tooltip="Manual mode: percent of Stage 1 schedule before handing off. 0 runs only Stage 2; 100 runs only Stage 1."),
]
for index, steps, cfg in [(1, 52, 4.0), (2, 12, 1.0)]:
    widgets.extend([
        _int(f"stage{index}_steps", steps, 2, 10000, label=f"Stage {index} schedule steps",
             tooltip="Full schedule length; report shows the executed portion."),
        _float(f"stage{index}_cfg", cfg, 0, 100, 0.1, label=f"Stage {index} CFG"),
        _combo(f"stage{index}_sampler_name", _samplers(), "euler", label=f"Stage {index} sampler"),
        _combo(f"stage{index}_scheduler", _schedulers(), "simple", label=f"Stage {index} scheduler"),
    ])
widgets.extend([
    _int("final_width", 0, 0, 16384, 8, label="Final width"),
    _int("final_height", 0, 0, 16384, 8, label="Final height"),
    _combo("upscale_method", ["nearest-exact", "bilinear", "area", "bicubic", "bislerp"], "bislerp", label="Latent resize method"),
    _bool("zero_negative_stage2", False, label="Zero Stage 2 negative"),
    _combo("preview_method", ["auto", "latent2rgb", "taesd", "none"], "auto", label="Live preview"),
    _combo("settings_mode", ["manual", "auto"], "manual", label="Settings mode"),
    _combo("auto_profile", ["fast", "balanced", "maximum_detail"], "maximum_detail", label="Quality profile"),
])


def two_stage_sampler_contract(node_id: str, title: str) -> NodeContract:
    return NodeContract(
        id=node_id, title=title, category=CATEGORY_SAMPLING,
        description="Sigma-locked base/refine image sampler.", family="sampling",
        inputs=NodeInputs(required=widgets),
        outputs=[NodeOutput(name="latent", type="LATENT"), NodeOutput(name="stage1_latent", type="LATENT"),
                 NodeOutput(name="report", type="STRING"), NodeOutput(name="image", type="IMAGE")],
    )

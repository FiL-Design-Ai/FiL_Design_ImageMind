"""Frontend contract for `FiLUltimateUpscale`."""

from __future__ import annotations

from ..widgets import _combo, _float, _int, _samplers, _schedulers, _slider
from ..schema import NodeContract, NodeInputs, NodeOutput
from ...brand import CATEGORY_IMAGE

CONTRACT = NodeContract(
    id="FiLUltimateUpscale",
    title="👑 Ultimate Upscale",
    category=CATEGORY_IMAGE,
    description="Pixel upscale with optional masked tile refinement and seam repair. Protected areas retain the pixel-upscale base.",
    min_size=(370, 430),
    family="image",
    inputs=NodeInputs(
        required=[
            _slider("scale_by", default=2.0, minv=1.0, maxv=8.0, step=0.05, label="Scale by"),
            _int("tile_size", default=1024, minv=256, maxv=4096, step=64, label="Tile size"),
            _int("overlap", default=64, minv=16, maxv=512, step=8, label="Overlap"),
            _slider("denoise", default=0.35, minv=0.0, maxv=1.0, step=0.01, label="Denoise"),
            _int("steps", default=20, minv=1, maxv=100, step=1, label="Steps"),
            _float("cfg", default=6.0, minv=0.0, maxv=30.0, step=0.1, label="CFG"),
            _combo("sampler_name", values=_samplers(), default="euler", label="Sampler"),
            _combo("scheduler", values=_schedulers(), default="normal", label="Scheduler"),
            _int("seed", default=0, minv=0, maxv=0xFFFFFFFFFFFFFFFF, step=1, label="Seed"),
            _combo("traversal_mode", values=["Linear", "Chess"], default="Linear", label="Traversal mode"),
            _combo("seam_fix_mode", values=["None", "Band Pass", "Half Tile"], default="None", label="Seam fix mode"),
            _slider("seam_fix_denoise", default=0.20, minv=0.0, maxv=1.0, step=0.01, label="Seam fix denoise"),
            _int("seam_fix_width", default=64, minv=16, maxv=256, step=8, label="Seam fix width"),
            _int("batch_size", default=1, minv=1, maxv=8, step=1, label="Batch size"),
            _slider("refine_strength", default=1.0, minv=0.0, maxv=1.0, step=0.01, label="Refinement mix"),
        ],
        optional=[],
    ),
    outputs=[
        NodeOutput(name="image", type="IMAGE"),
        NodeOutput(name="tiles", type="IMAGE"),
    ],
)

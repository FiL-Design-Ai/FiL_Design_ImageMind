"""FiL_Design_ImageMind node-contract registry.

The contracts describe the *frontend-visible* widget layer; the Python node
classes still own their own `define_schema()` for ComfyUI core. Every node class
must have an entry here — `tests/test_node_contracts.py` enforces that parity.

Each contract lives in its own module under `nodes/`; this file only collects
them. It used to hold all nineteen inline, at 900 lines, importing from eight
modules under `common/` — so changing one node's widgets meant editing the file
every other node's contract was read from, and every importer of the registry
paid to build all of them. `tests/test_contract_generation.py` keeps the
collected result honest: what the frontend imports must be what this produces.

`scripts/gen_contracts.mjs` renders that result into
`frontend/src/api/contracts.ts`.
"""

from __future__ import annotations

from ..brand import CATEGORY_ROOT, SETTINGS_PREFIX
from .nodes.channel import CONTRACT as CHANNEL
from .nodes.cinema_rig import CONTRACT as CINEMA_RIG
from .nodes.cleaner import CONTRACT as CLEANER
from .nodes.color_wizard import CONTRACT as COLOR_WIZARD
from .nodes.dataset import CONTRACT as DATASET_FORGE
from .nodes.decomposer import CONTRACT as DECOMPOSER
from .nodes.edit_encoder import CONTRACT as EDIT_ENCODER
from .nodes.hiresfix import CONTRACT as HIRESFIX
from .nodes.ksampler import CONTRACT as KSAMPLER
from .nodes.two_stage_sampler_v2 import CONTRACT as TWO_STAGE_SAMPLER_V2
from .nodes.save_image import CONTRACT as SAVE_IMAGE
from .nodes.lora_loader import CONTRACT as LORA_LOADER
from .nodes.model_cycler import CONTRACT as MODEL_CYCLER
from .nodes.noise_control import CONTRACT as NOISE_CONTROL
from .nodes.prompt_director import CONTRACT as PROMPT_DIRECTOR
from .nodes.prompter import CONTRACT as PROMPTER
from .nodes.show_any import CONTRACT as SHOW_ANY
from .nodes.pause import CONTRACT as PAUSE
from .nodes.provider import CONTRACT as PROVIDER
from .nodes.scanner import CONTRACT as SCANNER
from .nodes.photo_reconstruction import CONTRACT as PHOTO_RECONSTRUCTION
from .nodes.seed import CONTRACT as SEED
from .nodes.style_mixer import CONTRACT as STYLE_MIXER
from .nodes.switch import CONTRACT as SWITCH
from .nodes.tile_assembly import CONTRACT as TILE_ASSEMBLY
from .nodes.upscale import CONTRACT as UPSCALE
from .nodes.upscale_simple import CONTRACT as UPSCALE_SIMPLE
from .nodes.krea2_tiled_diffusion import CONTRACT as KREA2_TILED_DIFFUSION
from .nodes.lora_prompter import CONTRACT as LORA_PROMPTER
from .nodes.latent_upscale_pro import CONTRACT as LATENT_UPSCALE_PRO
from .nodes.ultimate_upscale import CONTRACT as ULTIMATE_UPSCALE
from .nodes.model_resolution import CONTRACT as MODEL_RESOLUTION
from .schema import NodeContract

NODE_SCHEMAS: dict[str, NodeContract] = {
    contract.id: contract
    for contract in (
        SEED,
        PROVIDER,
        SCANNER,
        PHOTO_RECONSTRUCTION,
        CLEANER,
        UPSCALE,
        UPSCALE_SIMPLE,
        TILE_ASSEMBLY,
        KSAMPLER,
        TWO_STAGE_SAMPLER_V2,
        SAVE_IMAGE,
        HIRESFIX,
        NOISE_CONTROL,
        DECOMPOSER,
        STYLE_MIXER,
        CINEMA_RIG,
        COLOR_WIZARD,
        SWITCH,
        DATASET_FORGE,
        CHANNEL,
        MODEL_CYCLER,
        LORA_LOADER,
        EDIT_ENCODER,
        PROMPT_DIRECTOR,
        PROMPTER,
        SHOW_ANY,
        PAUSE,
        KREA2_TILED_DIFFUSION,
        LATENT_UPSCALE_PRO,
        LORA_PROMPTER,
        ULTIMATE_UPSCALE,
        MODEL_RESOLUTION,
    )
}

CANONICAL_IDS: tuple[str, ...] = tuple(NODE_SCHEMAS)

# Contract widgets that deliberately have no matching input in the node's
# `define_schema()` — purely frontend controls rendered by the Vue panel.
# Anything not listed here must exist in the schema; tests/test_node_contracts.py
# enforces that, which is what caught a stale `seed` widget left on
# FiLProviderLoader after the input was removed from the node.
UI_ONLY_WIDGETS: dict[str, set[str]] = {
    "FiLSeed": {"mode", "use_last_seed", "new_fixed"},
}

# The other direction: schema widgets that deliberately have no contract entry,
# because they stay native ComfyUI widgets and no panel renders them.
# `force_input=True` inputs are sockets by declaration and are excluded
# automatically — only real widgets need listing here.
#
# Without this pair of maps the parity was one-way, which is how
# `vision_megapixels` and `latent_megapixels` lived in FiLEditEncoder's schema
# for a whole feature's worth of work while its contract knew seven widgets of
# nine. See tests/test_node_contracts.py.
SCHEMA_ONLY_WIDGETS: dict[str, set[str]] = {
    # Transient argument for the panel's Regenerate and Continue actions.
    "FiLPause": {"action"},
    # Provider-side generation seed. Advanced, rarely touched, and the scanner
    # panel is already the largest in the pack — it stays a native widget.
    "FiLOpticScanner": {"seed"},
    # FiLUpscaleTileCalc in-place diffusion parameters stay native ComfyUI widgets
    # while the Vue panel handles the interactive SVG grid HUD and geometry.
    "FiLUpscaleTileCalc": {
        "denoise", "seed", "steps", "cfg", "sampler_name", "scheduler",
        "traversal_mode", "seam_fix_mode", "seam_fix_denoise", "seam_fix_width", "batch_size",
    },
}

# NOTE: no hand-written id list guards this module any more. A duplicated list
# here only ever compared two copies of the same file's content, which is how
# FiLColorWizard shipped registered-but-contract-less. Parity against the actual
# node classes is enforced by tests/test_node_contracts.py.


def get_node_contract(node_id: str) -> NodeContract:
    if node_id not in NODE_SCHEMAS:
        raise KeyError(f"Unknown {CATEGORY_ROOT} node contract: {node_id!r}")
    return NODE_SCHEMAS[node_id]


def get_node_schemas() -> dict[str, dict[str, object]]:
    """Return `{node_id: NodeContract.model_json_schema()}` for the API endpoint."""
    return {node_id: contract.model_json_schema() for node_id, contract in NODE_SCHEMAS.items()}


def public_node_contracts_v2() -> dict[str, object]:
    """Top-level payload returned by `GET /fil_design_imagemind/node_contracts`.

    - `node_ids` — Mapping of node ID to {title, category} (quick lookup for UI).
    - `schemas` — Pydantic JSON Schema per node (used by the Vue 3 + TS
      frontend to type widgets at compile time without a server round-trip).
    - `data` — per-node `NodeContract.model_dump()` (the actual widget
      values, consumed by `scripts/gen_contracts.mjs` to render the typed
      frontend catalog).
    - `settings_prefix` — e.g. `FiL_Design_ImageMind.` (used by ComfyUI settings keys).
    """
    return {
        "node_ids": {node_id: {"title": c.title, "category": c.category} for node_id, c in NODE_SCHEMAS.items()},
        "schemas": get_node_schemas(),
        "data": {node_id: c.model_dump(mode="json") for node_id, c in NODE_SCHEMAS.items()},
        "settings_prefix": SETTINGS_PREFIX,
    }

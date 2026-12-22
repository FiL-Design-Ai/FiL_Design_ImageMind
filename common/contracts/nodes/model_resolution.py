"""Frontend contract for Model Resolution."""

from ...brand import CATEGORY_IMAGE
from ...model_resolution import DEFAULT_PROFILE, DEFAULT_RATIO, MAX_MP, MIN_MP, MP_STEP, PROFILES
from ..schema import NodeContract, NodeInputs, NodeOutput
from ..widgets import _combo, _slider, _string


CONTRACT = NodeContract(
    id="FiLModelResolution",
    title="📏 Model Resolution",
    category=CATEGORY_IMAGE,
    description="Calculate pixel dimensions and an empty latent for the selected model.",
    min_size=(284, 380),
    family="image",
    inputs=NodeInputs(required=[
        _combo("profile", list(PROFILES), DEFAULT_PROFILE, label="Model"),
        _string("aspect_ratio", DEFAULT_RATIO, label="Aspect ratio"),
        _slider("megapixels", PROFILES[DEFAULT_PROFILE]["default_mp"], MIN_MP, MAX_MP, MP_STEP, label="Target size"),
    ]),
    outputs=[
        NodeOutput(name="width", type="INT"),
        NodeOutput(name="height", type="INT"),
        NodeOutput(name="latent", type="LATENT"),
    ],
)

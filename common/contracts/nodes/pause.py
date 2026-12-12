"""Frontend contract for the image and latent checkpoint."""

from ...brand import CATEGORY_TOOLS
from ..schema import NodeContract, NodeInputs, NodeOutput
from ..widgets import _segmented

CONTRACT = NodeContract(
    id="FiLPause",
    title="⏸️ Pause",
    category=CATEGORY_TOOLS,
    description="Review an image before continuing with the same image and latent.",
    family="tool",
    min_size=(330, 220),
    inputs=NodeInputs(required=[_segmented("mode", ["pause", "pass"], "pause")]),
    outputs=[
        NodeOutput(name="image", type="IMAGE"),
        NodeOutput(name="latent", type="LATENT"),
    ],
)

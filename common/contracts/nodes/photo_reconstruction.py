"""Frontend contract for the experimental photo reconstruction node."""

from ...brand import CATEGORY_ANALYSIS
from ..schema import NodeContract, NodeOutput

CONTRACT = NodeContract(
    id="FiLPhotoReconstruction",
    title="📷 Photo Reconstruction (Experimental)",
    category=CATEGORY_ANALYSIS,
    description="Write a photographic prompt from one reference, then check it against the image.",
    family="llm",
    outputs=[
        NodeOutput(name="prompt", type="STRING"),
        NodeOutput(name="review_json", type="STRING"),
    ],
)

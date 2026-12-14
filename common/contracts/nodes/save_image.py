"""Frontend contract for FiL Save Image."""

from ...brand import CATEGORY_IMAGE
from ..schema import NodeContract, NodeInputs, NodeOutput
from ..widgets import _string

CONTRACT = NodeContract(
    id="FiLSaveImage",
    title="💾 FiL Save Image",
    category=CATEGORY_IMAGE,
    description="Save and preview image batches with file templates, formats, and collision policies.",
    family="image",
    inputs=NodeInputs(required=[_string("settings", "{}", label="Save settings")]),
    outputs=[NodeOutput(name="images", type="IMAGE"), NodeOutput(name="file_path", type="STRING")],
)

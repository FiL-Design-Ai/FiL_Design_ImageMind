import json

from comfy_api.latest import io

from ..common.contracts.nodes.photo_reconstruction import CONTRACT
from ..common.io_types import FilProviderConfig
from ..common.localization import t
from ..common.models import ModelClient
from ..common.photo_reconstruction import reconstruct_photo
from ..common.processing import ImageProcessor, normalize_model_name

_processor = ImageProcessor()
_model_client = ModelClient()


class FiLPhotoReconstruction(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="FiLPhotoReconstruction",
            display_name=CONTRACT.title,
            category=CONTRACT.category,
            description=t("photo_reconstruction_description", CONTRACT.description),
            inputs=[
                io.Image.Input("image", tooltip=t("photo_reconstruction_image", "Connect one reference image.")),
                FilProviderConfig.Input(
                    "config", tooltip=t("photo_reconstruction_config", "Connect a Gemini model from Provider Loader."),
                ),
            ],
            outputs=[
                io.String.Output(
                    display_name="prompt", tooltip=t("photo_reconstruction_prompt", "Reviewed photographic prompt."),
                ),
                io.String.Output(
                    display_name="review_json",
                    tooltip=t("photo_reconstruction_review", "Draft, visual landmarks, corrections and source details."),
                ),
            ],
            search_aliases=["photo reconstruction", "raw realism", "reference to photo"],
        )

    @classmethod
    def execute(cls, image, config: dict) -> io.NodeOutput:
        model = normalize_model_name(config.get("model", "")) if config.get("provider") == "google" else ""
        if not model.lower().removeprefix("models/").startswith("gemini-"):
            raise ValueError(t("photo_reconstruction_config", "Connect a Gemini model from Provider Loader."))
        if image.shape[0] != 1:
            raise ValueError(t("photo_reconstruction_image", "Connect one reference image."))

        with _processor.with_max_side(config.get("max_image_side", 1024)) as processor:
            encoded, width, height = processor.process_single(image, preserve_detail=True)
        prompt, review = reconstruct_photo(encoded, width, height, model, config, generate=_model_client.generate)
        return io.NodeOutput(prompt, json.dumps(review, ensure_ascii=False))

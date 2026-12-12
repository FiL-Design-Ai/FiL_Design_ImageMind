"""FiL checkpoint for IMAGE and LATENT streams."""

from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
from uuid import uuid4

from comfy_api.latest import io, ui
from comfy_execution.graph_utils import ExecutionBlocker

from ..common.contracts.nodes.pause import CONTRACT
from ..common.localization import t
from ..common.pause_gate import REGENERATE


@dataclass(frozen=True)
class _Capture:
    node_id: str
    image: io.Image.Type | None
    latent: io.Latent.Type | None
    preview: dict


# Keep a small number of graph values alive across jobs. PNGs are only for
# display. Replay uses the original tensors and complete latent dictionaries.
_CAPTURES: OrderedDict[str, _Capture] = OrderedDict()
_LOCK = Lock()
_CAPTURE_LIMIT = 8


class FiLPause(io.ComfyNode):
    @classmethod
    def define_schema(cls) -> io.Schema:
        return io.Schema(
            node_id="FiLPause",
            display_name=CONTRACT.title,
            category=CONTRACT.category,
            description=t("pause_description", CONTRACT.description),
            is_output_node=True,
            inputs=[
                io.Image.Input("image", optional=True),
                io.Latent.Input("latent", optional=True),
                io.Combo.Input("mode", options=["pause", "pass"], default="pause", socketless=True),
                io.String.Input("action", optional=True, default="", socketless=True, advanced=True),
            ],
            outputs=[io.Image.Output(display_name="image"), io.Latent.Output(display_name="latent")],
            hidden=[io.Hidden.unique_id, io.Hidden.prompt, io.Hidden.extra_pnginfo],
        )

    @classmethod
    def fingerprint_inputs(cls, mode="pause", action="", **kwargs):
        # A cached capture can outlive its replay entry after eviction. Pass
        # and Continue remain cacheable, while Pause always issues a fresh key.
        return float("nan") if action == REGENERATE or (mode == "pause" and not action) else None

    @classmethod
    def execute(cls, mode="pause", image=None, latent=None, action="") -> io.NodeOutput:
        node_id = str(cls.hidden.unique_id)
        if action and action != REGENERATE:
            with _LOCK:
                capture = _CAPTURES.get(action)
                if capture is None or capture.node_id != node_id:
                    raise ValueError(t("pause_expired", "Pause data expired. Run the workflow to capture it again."))
                _CAPTURES.move_to_end(action)
            return cls._result(capture.image, capture.latent, {**capture.preview, "status": "continued", "token": action})

        if image is None and latent is None:
            raise ValueError(t("pause_connect", "Connect an IMAGE or LATENT input."))
        images = ui.PreviewImage(image, cls=cls).as_dict()["images"] if image is not None else []
        samples = latent.get("samples") if latent is not None else None
        preview = {
            "images": images,
            "latent_shape": list(samples.shape) if samples is not None else [],
            "node_id": node_id,
        }
        if mode == "pass" and action != REGENERATE:
            return cls._result(image, latent, {**preview, "status": "passed"})

        token = uuid4().hex
        with _LOCK:
            _CAPTURES[token] = _Capture(node_id, image, latent, preview)
            if len(_CAPTURES) > _CAPTURE_LIMIT:
                _CAPTURES.popitem(last=False)
        return cls._result(None, None, {**preview, "status": "paused", "token": token})

    @staticmethod
    def _result(image, latent, preview):
        # The private UI key leaves image rendering to the Vue panel.
        return io.NodeOutput(
            image if image is not None else ExecutionBlocker(None),
            latent if latent is not None else ExecutionBlocker(None),
            ui={"fil_pause": [preview]},
        )

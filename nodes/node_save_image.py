"""ComfyUI output node for saving and previewing image batches."""

import asyncio
import ipaddress
import logging
import os
import uuid
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from threading import RLock

import folder_paths
import numpy as np
from aiohttp import web
from comfy.cli_args import args
from comfy_api.latest import io
from PIL import Image

from ..common.brand import CATEGORY_IMAGE
from ..common.save_image_folder import (
    LOCAL_ONLY,
    OUTSIDE_OUTPUT,
    folder_view,
    initial_folder,
    local_windows_client,
    pick_folder,
    selected_folder,
)
from ..common.save_image_roots import DEFAULT_ROOT, save_root, save_roots
from ..common.save_image_storage import (
    Frame,
    generation_data,
    output_folder_parts,
    read_settings,
    save_frame,
    supported_formats,
)

LOGGER = logging.getLogger(__name__)
FRAMES: OrderedDict[str, Frame] = OrderedDict()
FRAME_LOCK = RLock()
MAX_STORED_FRAMES = 512
PREVIEW_SUBFOLDER = "fil_save_image_main"


def register_preview(frame):
    with FRAME_LOCK:
        FRAMES[frame.token] = frame
        while len(FRAMES) > MAX_STORED_FRAMES:
            FRAMES.popitem(last=False)


def get_frame(token):
    with FRAME_LOCK:
        return FRAMES.get(token) if isinstance(token, str) else None


class FiLSaveImage(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="FiLSaveImage",
            display_name="💾 FiL Save Image",
            category=CATEGORY_IMAGE,
            description="Save and preview image batches with file templates, formats, and collision policies.",
            search_aliases=["save image", "image preview", "image export"],
            is_output_node=True,
            inputs=[
                io.Image.Input("images"),
                io.String.Input("settings", default="{}"),
                io.String.Input("filename", optional=True, force_input=True,
                                tooltip="Optional source name for the {input} tag."),
                io.String.Input("caption", optional=True, force_input=True),
            ],
            hidden=[io.Hidden.prompt, io.Hidden.extra_pnginfo, io.Hidden.unique_id],
            outputs=[io.Image.Output("images"), io.String.Output("file_path")],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        # Like an output writer, this node repeats a side effect on each queue.
        return float("nan")

    @classmethod
    def execute(cls, images, settings="{}", filename="", caption=""):
        config = read_settings(settings)
        frames = []
        preview_dir = Path(folder_paths.get_temp_directory()) / PREVIEW_SUBFOLDER
        preview_dir.mkdir(exist_ok=True, parents=True)
        prompt = cls.hidden.prompt
        extra = cls.hidden.extra_pnginfo
        generation = generation_data(prompt, cls.hidden.unique_id)
        now = datetime.now()
        batch_id = uuid.uuid4().hex
        for index, image in enumerate(images):
            array = np.rint(image.detach().cpu().numpy().clip(0, 1) * 255).astype(np.uint8)
            token = uuid.uuid4().hex
            preview = preview_dir / f"{token}.png"
            image = Image.fromarray(array.squeeze(-1) if array.shape[-1] == 1 else array)
            image.save(preview, compress_level=1)
            frame = Frame(token, preview, index, batch_id, image.width, image.height,
                          filename, caption, config, prompt, extra, generation, now)
            register_preview(frame)
            frames.append(frame)
        rows = []
        for frame in frames:
            if config["auto"]:
                row = save_frame(frame, config, global_disabled=args.disable_metadata)
            else:
                row = frame.result("preview")
            rows.append(row)
        path = next((row.get("file_path", row["path"]) for row in rows if row["status"] == "saved"), "")
        return io.NodeOutput(images, path, ui={"fil_results": rows})


def register_save_image_routes(routes, prefix, reject_cross_site):
    picker_lock = asyncio.Lock()

    @routes.get(f"{prefix}/formats")
    async def formats_route(request):
        return web.json_response({"formats": supported_formats()})

    @routes.get(f"{prefix}/roots")
    async def roots_route(request):
        if reject_cross_site(request):
            return web.json_response({"error": "forbidden"}, status=403)
        if not local_windows_client(request):
            return web.json_response({"error": LOCAL_ONLY}, status=403)
        return web.json_response({"roots": await asyncio.to_thread(save_roots)})

    @routes.post(f"{prefix}/folders")
    async def folders_route(request):
        if reject_cross_site(request):
            return web.json_response({"error": "forbidden"}, status=403)
        if not local_windows_client(request):
            return web.json_response({"error": LOCAL_ONLY}, status=403)
        if request.content_type != "application/json":
            return web.json_response({"error": "Expected JSON."}, status=415)
        try:
            body = await request.json()
        except ValueError:
            body = None
        folder = body.get("folder") if isinstance(body, dict) else None
        if not isinstance(folder, str) or len(folder) > 1200:
            return web.json_response({"error": "Expected a folder path."}, status=400)
        initial = body.get("initial", False)
        name = body.get("name")
        root_id = body.get("root", DEFAULT_ROOT)
        if not isinstance(root_id, str) or len(root_id) > 64 or not isinstance(initial, bool) or ("name" in body and (
            not isinstance(name, str) or len(name) > 240 or initial
        )):
            return web.json_response({"error": "Invalid folder request."}, status=400)
        try:
            root = await asyncio.to_thread(save_root, root_id)
            outside = OUTSIDE_OUTPUT if root_id == DEFAULT_ROOT else "Select a folder inside the selected save location."
            return web.json_response(await asyncio.to_thread(
                folder_view, root, folder, initial=initial, name=name, outside_message=outside,
            ))
        except FileExistsError:
            return web.json_response({"error": "A file or folder with that name already exists."}, status=409)
        except ValueError as error:
            return web.json_response({"error": str(error)}, status=400)
        except OSError:
            LOGGER.exception("FiL Save Image could not access the output directory")
            return web.json_response({"error": "Could not access the output folder."}, status=500)

    @routes.post(f"{prefix}/pick_folder")
    async def pick_folder_route(request):
        if reject_cross_site(request):
            return web.json_response({"error": "forbidden"}, status=403)
        if not local_windows_client(request):
            return web.json_response({"error": LOCAL_ONLY}, status=403)
        if request.content_type != "application/json":
            return web.json_response({"error": "Expected JSON."}, status=415)
        try:
            body = await request.json()
            folder = body.get("folder") if isinstance(body, dict) else None
            if not isinstance(folder, str) or len(folder) > 1200:
                raise ValueError
        except ValueError:
            return web.json_response({"error": "Expected a folder path."}, status=400)
        if picker_lock.locked():
            return web.json_response({"error": "A folder selection dialog is already open."}, status=409)
        async with picker_lock:
            try:
                root = Path(folder_paths.get_output_directory()).resolve()
                choice = await pick_folder(initial_folder(folder, root), root)
                return web.json_response({"folder": selected_folder(choice, root) if choice else None})
            except (OSError, RuntimeError, asyncio.TimeoutError, KeyError, UnicodeError):
                LOGGER.exception("FiL Save Image could not open the folder picker")
                return web.json_response({"error": "Could not open the folder selection dialog."}, status=500)
            except ValueError as error:
                return web.json_response({"error": str(error)}, status=400)

    @routes.post(f"{prefix}/save")
    async def save_route(request):
        if reject_cross_site(request):
            return web.json_response({"error": "forbidden"}, status=403)
        if request.content_type != "application/json":
            return web.json_response({"error": "Expected JSON."}, status=415)
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")
            frame = get_frame(body.get("token"))
            if not frame or not frame.preview.is_file():
                return web.json_response({"error": "Preview expired. Run the workflow again."}, status=404)
            overrides = body.get("settings", {})
            if isinstance(overrides, str):
                overrides = read_settings(overrides)
            if not isinstance(overrides, dict):
                raise ValueError("Save settings must be an object.")
            settings = read_settings({**frame.settings, **overrides})
            result = await asyncio.to_thread(
                save_frame, frame, settings, confirmed=body.get("confirm") is True,
                global_disabled=args.disable_metadata,
            )
        except ValueError as error:
            return web.json_response({"error": str(error)}, status=400)
        except OSError:
            LOGGER.exception("FiL Save Image could not write the file")
            return web.json_response({"error": "Could not write the image or sidecar."}, status=500)
        return web.json_response(result, status=409 if result["status"] == "confirm" else 200)

    @routes.post(f"{prefix}/open")
    async def open_route(request):
        if reject_cross_site(request):
            return web.json_response({"error": "forbidden"}, status=403)
        try:
            local_client = ipaddress.ip_address(request.remote or "").is_loopback
        except ValueError:
            local_client = False
        if not local_client or not hasattr(os, "startfile"):
            return web.json_response({"error": "Opening folders is available on the local Windows server."}, status=403)
        if request.content_type != "application/json":
            return web.json_response({"error": "Expected JSON."}, status=415)
        try:
            body = await request.json()
            frame = get_frame(body.get("token")) if isinstance(body, dict) else None
        except ValueError:
            frame = None
        location = frame.last_location if frame else None
        if not location:
            return web.json_response({"error": "Save this frame before opening its folder."}, status=404)
        root_id, directory = location
        try:
            root = await asyncio.to_thread(save_root, root_id)
            output_folder_parts(str(directory), root)
            if not directory.is_dir():
                raise ValueError
        except (ValueError, OSError):
            return web.json_response({"error": "Save this frame before opening its folder."}, status=404)
        try:
            os.startfile(str(directory))
        except OSError:
            return web.json_response({"error": "Could not open the output folder."}, status=500)
        return web.json_response({"opened": True})

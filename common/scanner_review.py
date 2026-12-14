"""Compile and edit stored Scene Maps using the production Scanner."""

import logging
from dataclasses import dataclass
import asyncio
from typing import Any

from aiohttp import web



TEXT_SETTINGS = (
    "agent", "agent_focus", "detail_level", "language", "model_type", "response_format",
    "photo_style", "nsfw_photo_style", "art_style", "nsfw_art_style",
    "prompt", "negative_prompt", "custom_style", "creative_freedom",
)
SCENE_FIELDS = (
    "subject", "framing", "crop", "composition", "source_medium", "medium_evidence",
    "pose", "occlusions", "background_color", "lighting",
)
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Field:
    key: str
    holder: dict
    member: str
    position: str

    def display(self, positions: dict, effective_box) -> dict:
        extent = positions.get(self.position)
        return {
            "value": self.holder[self.member],
            "box": effective_box(extent) if extent is not None else None,
        }


def scene_fields(scene: dict) -> dict[str, Field]:
    fields = {}

    def add(key, holder, member, position):
        if isinstance(holder.get(member), str):
            fields[key] = Field(key, holder, member, position)

    for name in SCENE_FIELDS:
        add(name, scene, name, name)
    for name in ("head", "gaze", "expression"):
        if portrait := scene.get("portrait"):
            add(f"portrait.{name}", portrait, name, name)
    for name in ("edge", "overlay", "recess", "attachments"):
        if hardware := scene.get("skin_hardware"):
            add(f"skin_hardware.{name}", hardware, name, "skin_hardware")
    for item in scene.get("elements", ()):
        item_id = item["id"]
        prefix = f"elements.{item_id}"
        add(f"{prefix}.appearance", item, "appearance", item_id)
        if material := item.get("material"):
            for name in ("name", "cue"):
                add(f"{prefix}.material.{name}", material, name, item_id)
        for index, material in enumerate(item.get("additional_materials", ())):
            for name in ("name", "cue"):
                add(f"{prefix}.additional_materials.{index}.{name}", material, name, item_id)
    for item in scene.get("details", ()):
        for name in ("observed", "surface", "skin_boundary"):
            add(f"details.{item['id']}.{name}", item, name, item["id"])
    return fields


def review_options(raw: Any) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("Invalid Scanner settings.")
    options = {}
    for key in TEXT_SETTINGS:
        if key not in raw:
            continue
        value = raw[key]
        if not isinstance(value, str) or len(value) > 20_000:
            raise ValueError("Invalid Scanner settings.")
        options[key] = value
    seed = raw.get("seed", 0)
    if type(seed) is not int or not -(2**53 - 1) <= seed <= 2**53 - 1:
        raise ValueError("Invalid Scanner seed.")
    options["seed"] = seed
    options.setdefault("language", "en")
    return options


def register_review(routes, route, reject_origin):
    async def compile_review(request):
        from .scanner_scene_map import parse_scene_json as parse_scene
        from .scanner_scene_map_profiles import StoredSceneMap as stored_map
        from .scanner_positions import effective_box
        from ..nodes.node_scanner import FiLOpticScanner as scanner

        if reject_origin(request):
            return web.json_response({"error": "Forbidden."}, status=403)
        if request.content_length is not None and request.content_length > 1_200_000:
            return web.json_response({"error": "Scene Map is too large."}, status=413)
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError("Invalid review request.")
            raw = body.get("scene_map")
            if not isinstance(raw, str) or not raw.lstrip().startswith("{") or len(raw) > 1_000_000:
                raise ValueError("A saved Scene Map is required.")
            options = review_options(body.get("options", {}))
            saved = parse_scene(raw, stored_map)
            fields = scene_fields(saved.model_dump()["scene"])
            edit = body.get("edit")
            if edit is not None:
                if not isinstance(edit, dict) or not isinstance(edit.get("field"), str):
                    raise ValueError("Invalid observation.")
                field = fields.get(edit["field"])
                value = edit.get("value")
                if field is None or not isinstance(value, str) or not 1 <= len(value.strip()) <= 1800:
                    raise ValueError("The observation must contain 1–1800 characters.")
                snapshot = saved.model_dump()
                # Edit the field in its real position in the validated map.
                editable = scene_fields(snapshot["scene"])[field.key]
                editable.holder[editable.member] = value.strip()
                saved = stored_map.model_validate(snapshot)
                raw = saved.model_dump_json()
                fields = scene_fields(snapshot["scene"])
            compiled = await asyncio.to_thread(scanner.execute, scene_map=raw, scene_map_enabled=True, **options)
        except (ValueError, TypeError, RecursionError):
            return web.json_response({"error": "Could not compile this Scene Map or observation."}, status=400)
        except Exception:
            logger.exception("Optic Scanner review compilation failed")
            return web.json_response({"error": "Scanner compilation failed."}, status=500)

        preview = compiled.ui["fil_scanner"][0]
        return web.json_response({
            "prompt": compiled.result[0],
            "scene_map": raw,
            "preview": preview,
            "fields": {code: field.display(saved.positions, effective_box) for code, field in fields.items()},
            "image_sha256": saved.source.image_sha256 if saved.source else None,
        })

    routes.post(route)(compile_review)

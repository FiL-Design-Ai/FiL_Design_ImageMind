"""Refine MOSS object boxes from the reference image using an optional local SAM."""

from functools import lru_cache
from itertools import combinations
import json
import logging
import math
from pathlib import Path
from threading import Lock

import numpy as np


_LOGGER = logging.getLogger(__name__)
_CHECKPOINT = "sam_vit_b_01ec64.safetensors"
_LOCK = Lock()
Box = tuple[int, int, int, int]  # Top-left origin, yxyx, exclusive bottom/right.


def moss_mask_checkpoint() -> tuple[str, int, int] | None:
    """Resolve only the supported ViT-B checkpoint without loading it."""
    import folder_paths

    try:
        path = Path(folder_paths.models_dir) / "sams" / _CHECKPOINT
        stat = path.stat()
    except (AttributeError, OSError, TypeError):
        return None
    return str(path), stat.st_size, stat.st_mtime_ns


@lru_cache(maxsize=1)
def _load_sam(checkpoint: tuple[str, int, int]):
    from safetensors import SafetensorError
    from safetensors.torch import load_file
    from segment_anything import sam_model_registry

    model = sam_model_registry["vit_b"]()
    try:
        weights = load_file(checkpoint[0], device="cpu")
    except SafetensorError as exc:
        raise ValueError("Invalid SAM ViT-B checkpoint") from exc
    model.load_state_dict(weights, strict=True)
    return model.eval()


def _iou(first: Box, second: Box) -> float:
    ay, ax, by, bx = first
    cy, cx, dy, dx = second
    intersection = max(0, min(by, dy) - max(ay, cy)) * max(0, min(bx, dx) - max(ax, cx))
    union = (by - ay) * (bx - ax) + (dy - cy) * (dx - cx) - intersection
    return intersection / union if union else 0.0


def _center(box: Box) -> tuple[int, int]:
    y0, x0, y1, x1 = box
    return (y0 + y1) // 2, (x0 + x1) // 2


def _contains(outer: Box, inner: Box) -> bool:
    return outer[0] <= inner[0] and outer[1] <= inner[1] and outer[2] >= inner[2] and outer[3] >= inner[3]


def _mask_box(mask: np.ndarray, seed: Box, excluded_centers: list[tuple[int, int]]) -> Box | None:
    height, width = mask.shape
    y0, x0, y1, x1 = seed
    if not mask[_center(seed)] or any(mask[center] for center in excluded_centers):
        return None

    ys, xs = np.nonzero(mask)
    box = (int(ys.min()), int(xs.min()), int(ys.max()) + 1, int(xs.max()) + 1)
    # An unexpected contact with the frame border often identifies the background.
    if any(
        new_distance <= 2 < old_distance
        for new_distance, old_distance in zip(
            (box[0], box[1], height - box[2], width - box[3]),
            (y0, x0, height - y1, width - x1),
        )
    ):
        return None
    return box if _iou(box, seed) >= 0.18 else None


def _refine_box(predictor, seed: Box, width: int, height: int, excluded_centers: list[tuple[int, int]]) -> Box:
    y0, x0, y1, x1 = seed
    best = seed
    best_score = 0.8
    for margin in (0.0, 0.25):
        dy, dx = (y1 - y0) * margin, (x1 - x0) * margin
        search = np.array([max(0, x0 - dx), max(0, y0 - dy), min(width, x1 + dx), min(height, y1 + dy)])
        nearby = [(x, y) for y, x in excluded_centers if search[0] <= x <= search[2] and search[1] <= y <= search[3]]
        masks, scores, _ = predictor.predict(
            box=search, multimask_output=True,
            point_coords=np.asarray(nearby) if nearby else None,
            point_labels=np.zeros(len(nearby), dtype=np.int32) if nearby else None,
        )
        for mask, score in zip(masks, scores):
            if score <= best_score or not math.isfinite(float(score)):
                continue
            candidate = _mask_box(mask, seed, excluded_centers)
            if candidate is not None:
                best, best_score = candidate, float(score)
    return best


def project_moss_box(box, from_height: int, from_width: int, to_height: int, to_width: int) -> Box:
    y0, x0, y1, x1 = box
    return (
        max(0, y0 * to_height // from_height),
        max(0, x0 * to_width // from_width),
        min(to_height, (y1 * to_height + from_height - 1) // from_height),
        min(to_width, (x1 * to_width + from_width - 1) // from_width),
    )


def _refine_items(items: list[dict], frame: np.ndarray, predictor, width: int, height: int) -> int:
    source_h, source_w = frame.shape[:2]
    predictor.set_image(frame)
    offset = (height // 2, width // 2, height // 2, width // 2)
    seeds = {
        index: project_moss_box([v + p for v, p in zip(item["bbox"], offset)], height, width, source_h, source_w)
        for index, item in enumerate(items)
        if item["label"] in ("object", "character")
    }
    proposals = {}
    for index, seed in seeds.items():
        # Do not suppress contained/nested subjects. For distinct subjects, the
        # neighbor's center is evidence against a single merged SAM mask.
        excluded_centers = [
            _center(other) for rival, other in seeds.items()
            if rival != index and _iou(seed, other) < 0.5
            and not _contains(seed, other) and not _contains(other, seed)
        ]
        proposals[index] = _refine_box(predictor, seed, source_w, source_h, excluded_centers)
    collisions = {
        index
        for a, b in combinations(seeds, 2)
        if _iou(seeds[a], seeds[b]) < 0.5 and _iou(proposals[a], proposals[b]) >= 0.85
        for index in (a, b)
    }
    refined = 0
    for index, bbox in proposals.items():
        if index in collisions or bbox == seeds[index]:
            continue
        projected = project_moss_box(bbox, source_h, source_w, height, width)
        # Canonical MOSS permits only symmetric centered bounds on odd canvases.
        centered = [min(v - p, p) for v, p in zip(projected, offset)]
        if centered[0] < centered[2] and centered[1] < centered[3] and centered != items[index]["bbox"]:
            items[index]["bbox"] = centered
            refined += 1
    return refined


def refine_moss_reference_layout(
    layout: str, image, frame_index: int, width: int, height: int, checkpoint: tuple[str, int, int] | None,
) -> tuple[str, dict]:
    if checkpoint is None:
        return layout, {"status": "checkpoint_unavailable", "refined": 0}
    doc = json.loads(layout)
    if not any(item["label"] in ("object", "character") for item in doc["items"]):
        return layout, {"status": "no_objects", "refined": 0}
    try:
        import torch
        from segment_anything import SamPredictor

        # Run the optional local refiner on CPU so it can coexist with the vision model.
        frame = image[frame_index].detach().cpu().clamp(0, 1).mul(255).round().to(torch.uint8).numpy()
        with _LOCK, torch.inference_mode():
            refined = _refine_items(doc["items"], frame, SamPredictor(_load_sam(checkpoint)), width, height)
    except (ImportError, OSError, RuntimeError, ValueError, AttributeError, TypeError, IndexError) as exc:
        _LOGGER.warning("MOSS SAM refinement unavailable: %s", exc)
        return layout, {"status": "unavailable", "refined": 0}
    return (json.dumps(doc, ensure_ascii=False, indent=2) if refined else layout,
            {"status": "applied" if refined else "kept_original", "refined": refined})

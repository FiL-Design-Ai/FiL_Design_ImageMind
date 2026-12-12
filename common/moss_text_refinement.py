"""Refine MOSS text boxes with an optional local OCR engine."""

from dataclasses import dataclass
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
import json
import logging
import math
from pathlib import Path
import re
from threading import Lock
import unicodedata

import numpy as np

from .moss_mask_refinement import Box, project_moss_box


_LOGGER = logging.getLogger(__name__)
_LOCK = Lock()
_CYRILLIC_MODEL = "cyrillic_PP-OCRv5_rec_mobile.onnx"
# OCR recognizers can use either script for visually identical letters.
_OCR_EQUIVALENTS = str.maketrans("авекмнорстух–—−·", "abekmhopctyx---•")


@dataclass(frozen=True)
class TextLine:
    text: str
    box: Box
    score: float = 1.0


def moss_ocr_version() -> tuple[str, tuple[str, int, int] | None] | None:
    try:
        package = version("rapidocr-onnxruntime")
    except PackageNotFoundError:
        return None
    return package, _cyrillic_checkpoint()


def _cyrillic_checkpoint() -> tuple[str, int, int] | None:
    import folder_paths

    try:
        path = Path(folder_paths.models_dir) / "ocr" / _CYRILLIC_MODEL
        stat = path.stat()
    except (AttributeError, OSError, TypeError):
        return None
    return str(path), stat.st_size, stat.st_mtime_ns


@lru_cache(maxsize=2)
def _ocr_engine(checkpoint: tuple[str, int, int] | None):
    from rapidocr_onnxruntime import RapidOCR

    models = {"rec_model_path": checkpoint[0]} if checkpoint else {}
    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1, **models)


def _text_key(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold().translate(_OCR_EQUIVALENTS)
    return "".join(normalized.split())


def _ink_box(frame: np.ndarray, box: Box, horizontal_pad: int = 0, left_limit: int = 0) -> Box:
    """Tighten a detected line only when its surrounding background is flat."""
    y0, x0, y1, x1 = box
    height, width = frame.shape[:2]
    pad = max(4, round((y1 - y0) * 0.12))
    x_pad = max(pad, horizontal_pad)
    y, x = max(0, y0 - pad), max(left_limit, x0 - x_pad)
    crop = frame[y:min(height, y1 + pad), x:min(width, x1 + x_pad)].astype(np.int16)
    border = np.concatenate((crop[0], crop[-1], crop[:, 0], crop[:, -1]))
    background = np.median(border, axis=0)
    if (np.max(np.abs(border - background), axis=1) <= 12).mean() < 0.92:
        return box
    ink = np.max(np.abs(crop - background), axis=2) >= 24
    if ink.mean() < 0.02 or ink.mean() > 0.72 or any(
        edge.any() for edge in (ink[0], ink[-1], ink[:, 0], ink[:, -1])
    ):
        return box
    ys, xs = np.nonzero(ink)
    return y + int(ys.min()), x + int(xs.min()), y + int(ys.max()) + 1, x + int(xs.max()) + 1


def _read_lines(frame: np.ndarray) -> list[TextLine]:
    from PIL import Image

    checkpoint = _cyrillic_checkpoint()
    height, width = frame.shape[:2]
    # More detector pixels keep the fine print and large display lines separate.
    scale = min(1.5, 1920 / max(height, width))
    raster = np.asarray(Image.fromarray(frame).resize(
        (max(1, round(width * scale)), max(1, round(height * scale))), Image.Resampling.BICUBIC,
    ))
    bgr = np.ascontiguousarray(raster[:, :, ::-1])
    with _LOCK:
        try:
            rows, _ = _ocr_engine(checkpoint)(bgr, text_score=0.5)
        except Exception:
            if checkpoint is None:
                raise
            _LOGGER.warning("Could not use Cyrillic OCR weights; using the bundled recognizer", exc_info=True)
            rows, _ = _ocr_engine(None)(bgr, text_score=0.5)
    sy, sx = height / raster.shape[0], width / raster.shape[1]
    lines = []
    dashes = []
    for polygon, text, score in rows or ():
        key = _text_key(text)
        if not key:
            continue
        xs, ys = zip(*polygon)
        box = (max(0, math.floor(min(ys) * sy)), max(0, math.floor(min(xs) * sx)),
               min(height, math.ceil(max(ys) * sy)), min(width, math.ceil(max(xs) * sx)))
        if box[0] < box[2] and box[1] < box[3]:
            if key == "-":
                dashes.append(box)
            else:
                lines.append(TextLine(key, _ink_box(frame, box), score))
    # A detached dash can be the last glyph of a line, e.g. the top of a date range.
    fragments = []
    for dash in dashes:
        candidates = [
            line for line in lines
            if 0 <= dash[1] - line.box[3] <= line.box[2] - line.box[0]
            and line.box[0] <= (dash[0] + dash[2]) / 2 <= line.box[2]
        ]
        if len(candidates) == 1:
            line = candidates[0]
            dash = _ink_box(
                frame, dash, horizontal_pad=2 * (dash[2] - dash[0]),
                left_limit=min(dash[1], line.box[3] + 4),
            )
            fragments.append(TextLine(line.text + "-", _union(line.box, dash), line.score))
    lines.extend(fragments)
    return sorted(lines, key=lambda line: ((line.box[0] + line.box[2]) / 2, line.box[1]))


def _next_row(first: Box, second: Box) -> bool:
    ay, ax, by, bx = first
    cy, cx, dy, dx = second
    row_height = max(by - ay, dy - cy)
    overlap = min(bx, dx) - max(ax, cx)
    center_gap = (cy + dy - ay - by) / 2
    return (center_gap >= 0.5 * min(by - ay, dy - cy)
            and cy <= by + 2 * row_height
            and overlap >= 0.25 * min(bx - ax, dx - cx))


def _union(first: Box, second: Box) -> Box:
    return (min(first[0], second[0]), min(first[1], second[1]),
            max(first[2], second[2]), max(first[3], second[3]))


def _matches(text: str, lines: list[TextLine]) -> dict[Box, tuple[int, ...]]:
    key = _text_key(text)
    matches = {}
    pending = []
    for index, line in enumerate(lines):
        if line.score >= 0.8 and key.startswith(line.text):
            pending.append((index, line.box, (len(line.text),)))
    while pending:
        index, box, ends = pending.pop()
        end = ends[-1]
        if end == len(key):
            matches[box] = ends[:-1]
            continue
        for following_index in range(index + 1, len(lines)):
            line = lines[following_index]
            if key.startswith(line.text, end) and _next_row(lines[index].box, line.box):
                pending.append((following_index, _union(box, line.box), (*ends, end + len(line.text))))
    return matches


def _find_match(
    text: str, seed: Box, lines: list[TextLine], height: int, width: int,
) -> tuple[Box, tuple[int, ...]] | None:
    cy, cx = seed[0] + seed[2], seed[1] + seed[3]

    def distance(box: Box) -> float:
        dy = (box[0] + box[2] - cy) / (2 * height)
        dx = (box[1] + box[3] - cx) / (2 * width)
        return math.hypot(dy, dx)

    matches = _matches(text, lines)
    ranked = sorted((distance(box), box) for box in matches)
    if not ranked or ranked[0][0] > 0.25:
        return None
    if len(ranked) > 1 and ranked[1][0] - ranked[0][0] < 0.035:
        return None
    box = ranked[0][1]
    return box, matches[box]


def _restore_line_breaks(text: str, ends: tuple[int, ...]) -> str:
    if not ends or "\n" in text or "\r" in text:
        return text
    # Map OCR boundaries back onto the original string without copying OCR glyphs.
    offsets = {}
    length = 0
    for word in re.finditer(r"\S+", text):
        length += len(_text_key(word[0]))
        offsets[length] = word.end()
    starts = [0, *(offsets[end] for end in ends if end in offsets), len(text)]
    return "\n".join(text[start:stop].strip() for start, stop in zip(starts, starts[1:]))


def _refine_text_items(
    items, lines: list[TextLine], source_h: int, source_w: int, width: int, height: int,
    protected_text: tuple[str, ...] = (),
) -> int:
    origin = (height // 2, width // 2, height // 2, width // 2)
    proposals = {}
    for index, item in enumerate(items):
        if item["label"] != "text":
            continue
        top_left = [v + p for v, p in zip(item["bbox"], origin)]
        seed = project_moss_box(top_left, height, width, source_h, source_w)
        match = _find_match(item["text"], seed, lines, source_h, source_w)
        if match is not None:
            proposals[index] = match
    refined = 0
    for index, (box, ends) in proposals.items():
        if sum(other == box for other, _ in proposals.values()) > 1:
            continue
        projected = project_moss_box(box, source_h, source_w, height, width)
        centered = [min(v - p, p) for v, p in zip(projected, origin)]
        if centered[0] >= centered[2] or centered[1] >= centered[3]:
            continue
        item = items[index]
        original_text = item["text"]
        text = original_text if original_text in protected_text else _restore_line_breaks(original_text, ends)
        if centered != item["bbox"] or text != original_text:
            item.update(bbox=centered, text=text)
            refined += 1
    return refined


def refine_moss_reference_text(
    layout: str, image, frame_index: int, width: int, height: int, available: bool,
    protected_text: tuple[str, ...] = (),
) -> tuple[str, dict]:
    doc = json.loads(layout)
    count = sum(item["label"] == "text" for item in doc["items"])
    if not count:
        return layout, {"status": "no_text", "refined": 0, "kept_original": 0}
    if not available:
        return layout, {"status": "ocr_unavailable", "refined": 0, "kept_original": count}
    try:
        import torch

        frame = image[frame_index].detach().cpu().clamp(0, 1).mul(255).round().to(torch.uint8).numpy()
        lines = _read_lines(frame)
        refined = _refine_text_items(doc["items"], lines, *frame.shape[:2], width, height, protected_text)
    except Exception as exc:
        # OCR is optional. A missing runtime or engine read failure keeps the validated MOSS layout.
        _LOGGER.warning("MOSS text bbox refinement unavailable: %s", exc)
        return layout, {"status": "ocr_error", "refined": 0, "kept_original": count}
    return (json.dumps(doc, ensure_ascii=False, indent=2) if refined else layout,
            {"status": "applied" if refined else "kept_original", "refined": refined, "kept_original": count - refined})

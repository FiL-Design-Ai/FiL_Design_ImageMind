"""Use image measurements to retain the scale of a clearly visible cyan costume grid."""

import re
from typing import Annotated

import numpy as np
from pydantic import Field

from .scanner_scene_map import DetailID, SceneModel


_GRID = re.compile(r"\b(?:grid|lattice)\b", re.I)
_CYAN = re.compile(r"\b(?:cyan|blue)\b", re.I)
_EMISSIVE = re.compile(r"\b(?:light[- ]emitting|emissive)\b", re.I)
_TORSO = re.compile(r"\btorso\b", re.I)
_DARK_CELLS = re.compile(r"\bspace between (?:the )?grid lines (?:appears?|is) dark\b", re.I)
_WAIST_CROP = re.compile(r"\b(?:cropped below the waist|down to (?:the )?waist)\b", re.I)
_WIRE_REVEAL = re.compile(
    r"\bThe grip exposes (?:a|the) (?:glowing|luminous) (?:blue|cyan) wireframe grid on (?:her|his|their|the) torso\.",
    re.I,
)
_CHEST_OVERLAP = re.compile(
    r"(?:her|his|their) (?:left|right) hand and the fabric of (?:her|his|their|the) [a-z -]+ overlap "
    r"(?:her|his|their|the) chest, partially covering (?:the|a) (?:glowing|luminous) (?:blue|cyan) grid beneath[.!?]?",
    re.I,
)
_TAUT_REVEAL = re.compile(r"The fabric pulls taut from the grip\. " + _WIRE_REVEAL.pattern, re.I)
_REPEATED_VOLUME = re.compile(
    r"^(?:A )?three-dimensional glowing (?:cyan|blue) grid pattern (?:that )?contours "
    r"(?:the shape of )?(?:her|his|their|the) torso, shining brightly from beneath the clothing[.!?]?$",
    re.I,
)
_SMOOTH = np.array([1., 4., 7., 4., 1.], dtype=np.float32) / 17


class LuminousGrid(SceneModel):
    surface_id: DetailID
    pitch_per_mille: Annotated[int, Field(ge=15, le=45)]

    def description(self) -> str:
        return (
            "Under the lifted shirt, fine threads of cyan light make a close graph-paper grid across the continuous "
            "opaque black surface. Each small square shows a black center and one narrow blue line along each edge. "
            "The squares bend with the torso and get narrower along its sides."
        )

    def reveal(self, action: str) -> str:
        return _WIRE_REVEAL.sub("The grip reveals a luminous cyan pattern on the dark surface beneath.", action, count=1)

    def reveal_with_overlap(self, action: str, overlap: str | None) -> tuple[str, str | None]:
        if overlap and _CHEST_OVERLAP.fullmatch(overlap.strip()):
            revised, count = _TAUT_REVEAL.subn(
                "The fabric pulls taut from the grip and its edge partly overlaps the chest, with the luminous cyan pattern visible beneath it.",
                action, count=1,
            )
            if count:
                return revised, None
        return self.reveal(action), overlap


def repeats_grid_description(appearance: str) -> bool:
    return bool(_REPEATED_VOLUME.fullmatch(appearance))


def _horizontal_pitch(rgb: np.ndarray) -> float | None:
    height, width = rgb.shape[:2]
    x0, x1 = round(.19 * width), round(.72 * width)
    span = x1 - x0
    window = max(3, round(width * .012))
    pitches = []
    for yf in np.linspace(.72, .86, 33):
        y = round(yf * height)
        red, green, blue = rgb[y - 1:y + 2, x0:x1].mean(0).T
        bright = (np.minimum(blue, green) - .45 * red).clip(0, 255)
        bright[(blue - red < 35) | (blue < 128)] = 0
        signal = np.convolve(bright, _SMOOTH, mode="same")
        maxima = np.flatnonzero((signal[1:-1] >= signal[:-2]) & (signal[1:-1] > signal[2:])) + 1
        peaks = []
        for point in maxima:
            left = signal[max(0, point - window):point].min()
            right = signal[point + 1:point + 1 + window].min()
            if signal[point] - max(left, right) >= 15:
                peaks.append(point)
        if len(peaks) >= 9 and peaks[-1] - peaks[0] >= .65 * span:
            pitches.append(np.median(np.diff(peaks)) / width)
    if len(pitches) < 14:
        return None
    return float(np.median(pitches))


def read_luminous_grid(image, elements, reading, construction, grip) -> LuminousGrid | None:
    """Measure a grid exposed by a verified grip in a portrait that includes the waist."""
    if not grip or not construction or not _WAIST_CROP.search(reading.framing):
        return None
    action = grip.action(reading.action)
    if not action or not _WIRE_REVEAL.search(action):
        return None
    boundaries = {item.id for item in construction.boundaries if _DARK_CELLS.search(item.appearance)}
    surfaces = {item.id for item in reading.surfaces if repeats_grid_description(item.appearance)}
    candidates = [
        item.id for item in elements if item.id in boundaries & surfaces and item.material
        and _EMISSIVE.search(item.material.name) and _CYAN.search(item.appearance)
        and _GRID.search(item.appearance) and _TORSO.search(item.appearance)
    ]
    height, width = image.shape[1:3]
    if len(candidates) != 1 or not 256 <= width <= height:
        return None
    rgb = image[0, :, :, :3].detach().cpu().clamp(0, 1).mul(255).round().byte().numpy()
    pitch = dense_cyan_pitch(rgb)
    return LuminousGrid(surface_id=candidates[0], pitch_per_mille=pitch) if pitch else None


def dense_cyan_pitch(rgb):
    if not 256 <= rgb.shape[1] <= rgb.shape[0]:
        return None
    direct, reflected = _horizontal_pitch(rgb), _horizontal_pitch(rgb[:, ::-1])
    if direct is None or reflected is None or abs(direct - reflected) > .005:
        return None
    pitch = round(500 * (direct + reflected))
    if not 15 <= pitch <= 45:
        return None
    return pitch


def measure_described_grid(rgb: np.ndarray, surface: str) -> int | None:
    """Confirm close cyan spacing only when the observed layer is a blue grid."""
    if not (_GRID.search(surface) and _CYAN.search(surface)):
        return None
    return dense_cyan_pitch(rgb)

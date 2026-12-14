"""Model Resolution profiles and pixel dimensions."""

import json
import math
import re
from pathlib import Path
from typing import TypedDict


class ProfileLimits(TypedDict, total=False):
    max_ratio: int


class ResolutionProfile(ProfileLimits):
    label: str
    default_mp: float
    min_mp: float
    max_mp: float
    quick_mp: list[float]
    multiple: int
    min_side: int
    max_side: int
    latent: str


PROFILES: dict[str, ResolutionProfile] = json.loads(
    (Path(__file__).resolve().parents[1] / "data/modelResolutionProfiles.json").read_text(encoding="utf-8")
)
DEFAULT_PROFILE = "minimax_h3_image"
DEFAULT_RATIO = "1:1"
MIN_MP = min(profile["min_mp"] for profile in PROFILES.values())
MAX_MP = max(profile["max_mp"] for profile in PROFILES.values())
RATIO = re.compile(r"\s*([0-9]{1,9})\s*:\s*([0-9]{1,9})\s*")


def calculate_resolution(profile_id: str, aspect_ratio: str, megapixels: float) -> tuple[int, int]:
    if profile_id not in PROFILES:
        raise ValueError(f"Unknown model profile: {profile_id!r}")
    profile = PROFILES[profile_id]
    if not math.isfinite(megapixels) or not profile["min_mp"] <= megapixels <= profile["max_mp"]:
        raise ValueError(f'{profile["label"]} requires {profile["min_mp"]:g}–{profile["max_mp"]:g} MP.')

    match = RATIO.fullmatch(aspect_ratio)
    if not match:
        raise ValueError("Aspect ratio must be two positive integers in W:H format (up to 9 digits each).")
    w, h = map(int, match.groups())
    if min(w, h) < 1:
        raise ValueError("Aspect ratio must be two positive integers.")

    # Match the stock ResolutionSelector, including round-to-even ties.
    scale = math.sqrt(megapixels * 1024 * 1024 / (w * h))
    step = profile["multiple"]
    width = round(w * scale / step) * step
    height = round(h * scale / step) * step
    lower, upper = profile["min_side"], profile["max_side"]
    if limit := profile.get("max_ratio"):
        if max(w, h) > limit * min(w, h):
            raise ValueError(f'{profile["label"]} supports aspect ratios up to {limit}:1.')
        # Match the preview even when snapping pushes the canvas over the area cap.
        if max(width, height) > upper:
            scale = upper / max(w, h)
            width, height = (round(side * scale / step) * step for side in (w, h))
        short, long = sorted((width, height))
        area = int(profile["max_mp"] * 1024 * 1024)
        long = min(long, short * limit, area // (short * step) * step)
        width, height = (long, short) if w >= h else (short, long)
    if not (lower <= width <= upper and lower <= height <= upper):
        raise ValueError(f'Both sides must be within {lower}–{upper} px for {profile["label"]} (got {width} × {height}).')
    return width, height

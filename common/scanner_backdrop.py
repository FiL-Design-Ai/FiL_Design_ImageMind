"""Read a broad, chromatic upper background from the source pixels."""

import colorsys

import numpy as np
from PIL import Image, ImageDraw


def dark_blue_green_margins(rgb):
    """Confirm a dark, similar blue-green tone in both visible upper margins."""
    height, width = rgb.shape[:2]
    top, bottom = round(.045 * height), round(.125 * height)
    if bottom <= top or width < 100:
        return None
    tones = []
    for left, right in ((.035, .17), (.83, .965)):
        patch = rgb[top:bottom, round(left * width):round(right * width)].reshape(-1, 3)
        lower, tone, upper = np.quantile(patch, (.1, .5, .9), axis=0)
        red, green, blue = tone
        if not (upper.max() < 96 and (upper - lower).max() <= 20 and green - red >= 11 and 5 <= blue - green <= 28):
            return None
        degrees = colorsys.rgb_to_hsv(*(tone / 255))[0] * 360
        if not 188 <= degrees <= 215:
            return None
        tones.append(tone)
    if np.abs(tones[0] - tones[1]).max() > 14:
        return None
    return tuple(tuple(round(float(value)) for value in tone) for tone in tones)


def blue_field_reaches_lower_edge(rgb):
    """Check that the same flat blue occupies both upper margins and the lower frame."""
    height, width = rgb.shape[:2]
    if min(height, width) < 100:
        return False
    tones = []
    for top, bottom in ((.04, .12), (.87, .98)):
        for left, right in ((.035, .16), (.84, .965)):
            patch = rgb[round(top * height):round(bottom * height), round(left * width):round(right * width)]
            low, tone, high = np.quantile(patch.reshape(-1, 3), (.1, .5, .9), axis=0)
            red, green, blue = tone
            if red > green or blue - green < 45 or blue < 125 or (high - low).max() > 22:
                return False
            tones.append(tone)
    if np.ptp(np.asarray(tones), axis=0).max() > 24:
        return False
    lower = rgb[round(.88 * height):round(.98 * height), round(.1 * width):round(.9 * width)]
    return bool((np.linalg.norm(lower - np.mean(tones, axis=0), axis=-1) <= 32).mean() >= .65)


def upper_color(rgb):
    image = Image.fromarray(rgb).convert("RGB")
    image.thumbnail((112, 112), Image.Resampling.BOX)
    pixels = np.asarray(image).astype(float)
    h, w = pixels.shape[:2]
    if min(h, w) < 12:
        return None
    seed = np.median(pixels[: max(2, h // 8), w // 4 : 3 * w // 4], axis=(0, 1))
    peak = float(seed.max())
    if peak < 32 or (peak - seed.min()) / peak < 0.16:
        return None
    # Tolerate a modest brightness gradient while matching the channel proportions.
    bright = pixels.max(axis=2)
    norm = pixels / np.maximum(bright[:, :, None], 1)
    mask = (np.abs(norm - seed / peak).max(axis=2) < 0.15) & (np.abs(bright - peak) < 48)
    mask_img = Image.fromarray(np.uint8(mask) * 255).copy()
    for sx in (w // 4, w // 2, 3 * w // 4):
        if mask_img.getpixel((sx, 1)) == 255:
            ImageDraw.floodfill(mask_img, (sx, 1), 128)
    valid = np.asarray(mask_img) == 128
    if valid.mean() < 0.30 or valid[: h // 2].mean() < 0.65 or valid[: h // 4].any(axis=0).mean() < 0.90:
        return None
    color = np.median(pixels[valid], axis=0)
    hue, saturation, value = colorsys.rgb_to_hsv(*(color / 255))
    if saturation < 0.16:
        return None
    degrees = hue * 360
    bins = (
        (15, "red"),
        (43, "orange"),
        (67, "yellow"),
        (150, "green"),
        (193, "blue-green"),
        (258, "blue"),
        (287, "violet"),
        (340, "magenta"),
        (361, "red"),
    )
    name = next(name for limit, name in bins if degrees < limit)
    modifier = "dark " if value < 0.32 else "muted " if saturation < 0.50 else ""
    return {
        "rgb": [int(round(c)) for c in color],
        "coverage": round(float(valid.mean()), 3),
        "observation": f"A broad {modifier}{name} background extends across the upper frame.",
    }

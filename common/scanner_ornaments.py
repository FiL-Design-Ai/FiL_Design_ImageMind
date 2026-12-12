"""Carry a corroborated ornament into the photographic description."""

import re
from typing import Literal

from pydantic import Field

from .scanner_scene_map import DetailID, SceneModel, VisualText


OrnamentColor = Literal["red", "orange", "yellow", "green", "blue", "purple", "pink", "white", "black"]


class RetainedOrnament(SceneModel):
    source_id: DetailID
    surface_id: DetailID
    color: OrnamentColor
    material_cue: VisualText
    position_cue: VisualText
    appearance: VisualText | None = Field(default=None, exclude_if=lambda value: value is None)

    def description(self) -> str:
        return self.appearance or (
            f"A {self.color} gemstone sits in the central ornament of the headdress beneath the rim at the forehead."
        )


class RetainedEarDetails(SceneModel):
    hair_id: DetailID
    ear_id: DetailID
    side: Literal["left", "right"]
    hair_cue: VisualText
    ear_cue: VisualText
    material_cue: VisualText

    def description(self) -> str:
        return (f"A small metallic clip holds the silver hair at the frame-{self.side} temple. "
                "Silver cuffs line the visible rim of the ear on that side.")


_HEADGEAR = re.compile(r"\b(?:headgear|headdress|headpiece|crown)\b", re.I)
_HEADGEAR_COLOR = re.compile(
    r"\b(red|orange|yellow|green|blue|purple|pink|white|black|silver|gold) "
    r"(?:and [a-z]+ )?(?:headgear|headdress|headpiece|crown)\b", re.I,
)
_SINGULAR_COLORED_STONE = re.compile(
    r"\b(red|orange|yellow|green|blue|purple|pink|white|black) (?:gemstone|jewel|stone)\b", re.I,
)
_COLORED_STONE = re.compile(
    r"\b(?:red|orange|yellow|green|blue|purple|pink|white|black) (?:gemstone|jewel|stone)s?\b", re.I,
)
_RIM = r"\b(?:lower (?:edge|rim)|brim|crown rim)\b"
_CENTER = r"\b(?:(?:jeweled|jewelled|gem-set) cent(?:er|re)[ -]?piece|central (?:jewel|gemstone|stone))\b"
_CENTER_BELOW_RIM = re.compile(
    rf"{_RIM}[^.!?]{{0,140}}\babove\b[^.!?]{{0,16}}{_CENTER}"
    rf"|{_CENTER}[^.!?]{{0,70}}\b(?:below|beneath|under)\b[^.!?]{{0,20}}{_RIM}",
    re.I,
)
_FOREHEAD = re.compile(r"\b(?:forehead|brows?)\b", re.I)
_UNCERTAIN = re.compile(r"\b(?:no|not|without|possibly|may|might|unconfirmed)\b", re.I)
_FRAME_SIDE = re.compile(r"\bframe-(left|right)\b", re.I)
_METAL_HAIR_CLIP = re.compile(r"\b(?:metallic|metal|silver) (?:hair[ -]?clip|barrette)\b", re.I)
_SILVER_HAIR = re.compile(r"\bsilver hair\b", re.I)
_SILVER_CUFFS = re.compile(r"\bsilver (?:metal )?ear cuffs\b", re.I)
_VISIBLE_EAR = re.compile(r"\b(?:visible|exposed) ear(?: cartilage| rim)?\b", re.I)
_EAR_CONTACT = re.compile(r"\b(?:clasp\w*|encircl\w*|hug\w*) (?:the )?(?:earlobe|ear cartilage|ear rim)\b", re.I)
_ALREADY_EMITTED_EAR_DETAIL = re.compile(r"\b(?:hair[ -]?clip|barrette|ear cuffs?)\b", re.I)


def retain_headgear_ornament(scene, reading, construction, layout):
    """Combine the whole-frame color with the independently located centerpiece."""
    headgear = [item for item in scene.elements if _HEADGEAR.search(item.id.replace("_", " "))]
    if len(headgear) != 1 or not construction:
        return None
    [source] = headgear
    material_cue = source.material.cue if source.material else ""
    colors = {color.casefold() for color in _SINGULAR_COLORED_STONE.findall(material_cue)}
    if len(colors) != 1 or _UNCERTAIN.search(material_cue):
        return None
    [color] = colors
    surfaces = {item.id: item for item in reading.surfaces}
    for boundary in construction.boundaries:
        surface = surfaces.get(boundary.id)
        if (not surface or not _HEADGEAR.search(surface.id.replace("_", " "))
                or not _CENTER_BELOW_RIM.search(boundary.cue) or _UNCERTAIN.search(boundary.cue)
                or not _FOREHEAD.search(f"{boundary.cue} {boundary.appearance}")):
            continue
        existing = [surface.appearance, boundary.appearance]
        if layout:
            existing.extend(item.appearance for item in layout.placements if item.id == surface.id)
        if any(_COLORED_STONE.search(text) for text in existing):
            continue
        headgear_color = _HEADGEAR_COLOR.search(f"{boundary.cue} {source.appearance}")
        crown = f"{headgear_color[1].lower()} crown" if headgear_color else "crown"
        return RetainedOrnament(
            source_id=source.id, surface_id=surface.id, color=color,
            material_cue=material_cue, position_cue=boundary.cue,
            appearance=(f"A {color} gemstone in a centered setting sits low on the forehead above the eyebrows. "
                        f"The lower edge of the {crown} runs above the ornament."),
        )
    return None


def _unique_side(text):
    sides = {value.casefold() for value in _FRAME_SIDE.findall(text)}
    return next(iter(sides)) if len(sides) == 1 else None


def retain_ear_details(scene, reading):
    """Keep distinct, localized hair and ear pieces that the physical pass left out."""
    descriptions = [reading.action, reading.overlap, *(surface.appearance for surface in reading.surfaces)]
    if any(_ALREADY_EMITTED_EAR_DETAIL.search(text or "") for text in descriptions):
        return None
    hair = [item for item in scene.elements if _METAL_HAIR_CLIP.search(item.appearance)
            and _SILVER_HAIR.search(item.appearance) and not _UNCERTAIN.search(item.appearance)]
    ears = [item for item in scene.elements if _SILVER_CUFFS.search(item.appearance)
            and _VISIBLE_EAR.search(item.appearance) and not _UNCERTAIN.search(item.appearance)
            and item.material and _EAR_CONTACT.search(item.material.cue) and not _UNCERTAIN.search(item.material.cue)]
    if len(hair) != 1 or len(ears) != 1:
        return None
    [clip] = hair
    [cuffs] = ears
    clip_side = re.search(
        r"\b(?:hair[ -]?clip|barrette)\b[^.!?]{0,40}\bframe-(left|right)\b", clip.appearance, re.I,
    )
    side = _unique_side(cuffs.appearance)
    if not side or not clip_side or clip_side[1].casefold() != side:
        return None
    return RetainedEarDetails(
        hair_id=clip.id, ear_id=cuffs.id, side=side,
        hair_cue=clip.appearance, ear_cue=cuffs.appearance, material_cue=cuffs.material.cue,
    )

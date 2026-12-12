"""Ground photographic surface finish in the visible material."""

import re
from typing import Literal

from pydantic import Field, field_validator

from .scanner_scene_map import DetailID, SceneModel, VisualText


SURFACE_RESPONSE = """Inspect the full image and read how light and fine texture appear on the existing named surfaces. Describe how those same details would look in a real photographed costume or on a real performer. Choose only the surfaces where the image clearly supports a distinct finish or a meaningful contrast within the material. The supplied IDs are an index. Return one JSON object with no prose:
{"surfaces":[{"id":"existing_id","cue":"the visible mark or highlight that supports this observation","appearance":"one short photographic sentence with the named surface","sheen":"matte|satin|glossy|mirror|mixed","paint_cracks":null}]}
Use an empty list when there is no clear evidence and at most four entries. Use frame-left or frame-right only when it is necessary to locate the texture. Name the material or specific area in every appearance sentence. Locate highlights and their edge quality within a surface. Examples of possible evidence are a thin sharp band broken by seams, a broad soft reflection on a raised fold, pigment caught in shallow cracks, or tiny dark cavities between parts. Use only visible evidence. Preserve actual mirror chrome and wet coatings. When a dark fabric absorbs light between lit folds, describe both areas. On a performer's skin, name the localized reflections or pigment and how the nearby skin catches softer light. Avoid a single sheen adjective for the whole complexion. Do not invent pores, dirt, scratches, seams, fasteners, makeup, or their causes from a smooth patch. Keep the existing surface identity, anatomy, colors, pose, and coverage. Do not discuss eyes, the gesture, emissive lines, the background, equipment or the type of the input image. The output will supplement the existing visual description, so carry information specific to finish rather than repeating the design."""

SURFACE_RESPONSE += "\nFor face paint, fill paint_cracks only where fine breaks are visible in a coating under separate colored marks. List only the actual areas using cheeks, nose, forehead or chin. Use null for smooth paint, underlying bare skin, uncertain boundaries, or marks on other materials."

PaintArea = Literal["cheeks", "nose", "forehead", "chin"]


class SurfaceFinish(SceneModel):
    id: DetailID
    cue: VisualText
    appearance: VisualText
    sheen: Literal["matte", "satin", "glossy", "mirror", "mixed"]
    paint_cracks: list[PaintArea] | None = Field(default=None, exclude=True)

    @field_validator("paint_cracks", mode="before")
    @classmethod
    def known_painted_areas(cls, value):
        areas = ("cheeks", "nose", "forehead", "chin")
        return [area for area in areas if area in value] if isinstance(value, list) else None


class SurfaceResponse(SceneModel):
    surfaces: list[SurfaceFinish] = Field(max_length=4)

    @field_validator("surfaces")
    @classmethod
    def unique_surfaces(cls, surfaces):
        if len({surface.id for surface in surfaces}) != len(surfaces):
            raise ValueError("Repeated photographic surface finish ID.")
        return surfaces


_EMISSIVE_DETAIL = re.compile(r"\b(?:glow\w*|luminescen\w*|luminous|self[- ]?lit|emissi\w*)\b", re.I)
_FACE_DETAIL_ID = re.compile(r"(?:^|_)(?:eyes?|irises?|lips?|mouth)(?:_|$)", re.I)
_GLOBAL_GLOSS = re.compile(r"^(?:An? |(?P<article>The ))?(?:glossy|high-gloss) ", re.I)
_COVERAGE_GLOSS = re.compile(r"^(?P<opening>(?:In [^,.!?]+,\s*)?(?:A |The ))(?:glossy|high-gloss)\s+", re.I)
_SKIN_CUE = re.compile(r"\bskin\b", re.I)
_SKIN_COVERING = re.compile(r"\b(?:paint(?:ed)?|makeup|resin|porcelain|silicone|mask)\b", re.I)
_SATIN_COMPLEXION = re.compile(
    r"^(?:the )?skin (?:exhibits|has|shows) a (?:smooth,? )?satin(?:-like)? complexion with "
    r"(?P<highlight>(?:gentle|soft|small|faint|subtle) (?:highlights|reflections)) "
    r"(?:catching|along|across|on) (?P<region>[^.!?]+)[.!?]?$", re.I,
)
_SMOOTH_SKIN = re.compile(r"\bsmooth skin\b", re.I)
_DARK_ABSORPTION = re.compile(r"\b(?:dark|black)\b", re.I)
_ABSORBING_FOLDS = re.compile(
    r"\blight[- ]absorbing\b[^.!?]*\b(?P<detail>(?:muted|subtle|faint) highlights "
    r"(?:along|on) (?:the |its )?(?:folds|raised folds|ridges))\b", re.I,
)


def resolve_portrait_skin(blocks):
    """Photographic direction only. Work on compiled copies after the landmark review."""
    fields = {part["field"]: part for group in blocks for part in group}
    if "photographic.skin" in fields or "portrait.nose" not in fields:
        return False
    subject = fields.get("frame+subject", {}).get("text", "")
    if not re.search(r"\b(woman|man|person|human|performer|actor|actress|model)\b", subject, re.I):
        return False
    if re.search(r"\b(mask(?:ed)?|mannequin|doll|statue|porcelain|silicone)\b", subject, re.I):
        return False
    nose = fields["portrait.nose"]["text"]
    skin_appearance = fields.get("elements.skin.appearance", {}).get("text", "")
    natural_contour = re.search(r"\bnatural (?:facial|nose) contour\b", nose, re.I)
    if not re.search(r"\b(?:skin|bare|uncovered)\b|\b(?:lacks|without|no)\b[^.!?]{0,45}\bcovering\b",
                     nose, re.I) and not (natural_contour and _SKIN_CUE.search(skin_appearance)):
        return False
    evidence = " ".join(p["text"] for k, p in fields.items()
                        if k.startswith(("portrait.nose", "elements.skin.", "elements.face.")))
    if _SKIN_COVERING.search(evidence) or re.search(
            r"\b(?:metal(?:lic)?|chrome|ceramic|plastic|rubber|latex|prosthetic|plated|covered|hidden|obscured)\b",
            nose, re.I):
        return False
    if not re.search(r"\bclose[- ]?up\b|\btight portrait\b", fields.get("crop", {}).get("text", ""), re.I):
        return False

    # Preserve local shape, complexion, pigment and lighting in the original clauses.
    nose = re.sub(r"\bis rendered with (?:smooth, skin-toned material featuring )?", "has ", nose, flags=re.I)
    if natural_contour:
        nose = re.sub(r"\bshading lines\b", "gradations of light and shadow", nose, flags=re.I)
    fields["portrait.nose"]["text"] = re.sub(r"smooth and skin-toned", "skin-toned", nose, flags=re.I)
    for key in ("elements.skin.appearance", "elements.skin.surface"):
        if key in fields:
            line = re.sub(r"^Smooth, (?=\w+ skin\b)", "", fields[key]["text"])
            line = re.sub(r"\bsmooth, (?=matte (?:finish|surface))", "", line, flags=re.I)
            line = line.replace("a soft, diffused glow", "a faint, uneven sheen")
            fields[key]["text"] = line[:1].upper() + line[1:]

    light_field = fields.get("lighting", {})
    lighting = light_field.get("text", "").lower()
    if re.search(r"\b(red(?:dish)?|amber|orange|magenta)\b", lighting) and re.search(r"\b(blue|cyan|teal)\b", lighting):
        detail = ("In the photograph the colored light softens across the cheeks. Fine skin texture is "
                  "just discernible beside the nose, fading into the softly shaded cheek.")
        if "elements.skin.appearance" in fields:
            skin = fields["elements.skin.appearance"]
            skin["text"] = skin["text"].replace("visible pores", "subtle texture")
    elif re.search(r"\b(?:glow|light) originates from the (?:torso|chest)\b", lighting) and (
        "upper face remains in soft, natural ambient shadow" in lighting
    ):
        # Keep the low-key exposure and the observed source positions. Make the face's
        # bounced light and the colored spill read as two distinct contributions.
        light_field["text"] = re.sub(
            r"the upper face remains in soft, natural ambient shadow",
            "soft reflected ambient light barely lifts the face out of shadow, with gentle falloff across the cheeks",
            light_field["text"], flags=re.I,
        )
        detail = ("Unretouched skin with tiny irregular pores beside the nose and faint peach fuzz on the cheeks. "
                  "Muted warm and cool patches remain visible in the softly lit facial skin. "
                  "The blue spill is strongest along the underside of the chin and falls away across the cheeks.")
    else:
        detail = ("Unretouched skin in the photograph. Fine irregular pores are distinct beside the nose "
                  "and grow finer across the matte cheeks. A trace of warmth shows through the skin in "
                  "uneven patches. Fine peach fuzz softens the edges of the light.")
    blocks[0].append({"field": "photographic.skin", "text": detail})
    return True


def reconcile_finish(surface, finish, observation):
    """Keep local highlights and restore directly observed fabric contrast."""
    if (_SKIN_CUE.search(surface.cue) and not _SKIN_COVERING.search(surface.cue)
            and (match := _SATIN_COMPLEXION.fullmatch(finish.appearance))):
        appearance = _SMOOTH_SKIN.sub("skin", surface.appearance, count=1)
        highlights = f"{match['highlight']} catch on {match['region']}."
        return surface.model_copy(update={"appearance": appearance}), finish.model_copy(update={"appearance": highlights})

    material = observation.material if observation and observation.kind == "garment" else None
    if (material and _DARK_ABSORPTION.search(surface.appearance) and _DARK_ABSORPTION.search(observation.appearance)
            and material.name.casefold() in surface.appearance.casefold()
            and (match := _ABSORBING_FOLDS.search(material.cue))):
        fabric = material.name.lower().removesuffix(" fabric")
        if fabric and re.search(rf"\b{re.escape(fabric)}\b", observation.appearance, re.I):
            folds = match["detail"].lower().replace(" the ", " its ")
            appearance = f"The {fabric} stays mostly dark, with {folds}."
            observed_shape = surface.model_copy(update={"appearance": observation.appearance})
            return observed_shape, finish.model_copy(update={"cue": material.cue, "appearance": appearance, "sheen": "mixed"})

    return surface, finish


def finish_candidates(surfaces):
    return {
        surface.id: surface for surface in surfaces
        if not _EMISSIVE_DETAIL.search(f"{surface.cue} {surface.appearance}")
        and not _FACE_DETAIL_ID.search(surface.id)
    }


def finish_clues(candidates) -> str:
    index = "\n".join(f"{surface.id}: {surface.cue}" for surface in candidates.values())
    return (
        f"Surface index for this image:\n{index}\n\n"
        "Look for a new local texture or reflection visible in the image. Use the labels to locate "
        'surfaces, never as the response text. Return exactly one object with the key "surfaces".'
    )


def finish_appearance(appearance: str, finish: SurfaceFinish | None) -> str:
    if finish and finish.sheen in {"matte", "satin", "mixed"}:
        # A local gloss cue can qualify an overly broad leading adjective.
        match = _GLOBAL_GLOSS.match(appearance)
        if match:
            return (match.group("article") or "") + appearance[match.end():]
    return appearance


def reconcile_coverage_finish(pair, response: SurfaceResponse | None):
    if not response:
        return pair
    restrained = {finish.id for finish in response.surfaces if finish.sheen in {"matte", "satin"}}
    updates = {}
    for field in ("frame_left", "frame_right"):
        side = getattr(pair, field)
        if side.id in restrained:
            appearance = _COVERAGE_GLOSS.sub(r"\g<opening>", side.appearance, count=1)
            if appearance != side.appearance:
                updates[field] = side.model_copy(update={"appearance": appearance})
    return pair.model_copy(update=updates) if updates else pair


def repeats_surface(finish: SurfaceFinish, existing_appearance: str) -> bool:
    return finish.appearance.rstrip(".!?").casefold() == existing_appearance.rstrip(".!?").casefold()

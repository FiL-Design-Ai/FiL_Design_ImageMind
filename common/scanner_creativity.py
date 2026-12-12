"""Image-only invention policy, independent of prompt length and sampling."""
import random

CREATIVE_LEVELS = ("Auto", "Exact", "Develop", "Reimagine")


def resolve_freedom(level, *, has_image, video=False):
    """Missing in legacy workflows. Video retains its motion policy."""
    if video:
        return None
    if level not in CREATIVE_LEVELS:
        raise ValueError(f"Unknown creative freedom: {level}")
    if level == "Auto":
        return "Exact" if has_image else "Develop"
    return level


def creative_rule(level, has_image):
    if not level:
        return ""
    if level == "Exact":
        return (
            "Describe only the supplied scene and explicitly requested changes. "
            "Use detail for observable shapes and relationships. Leave uncertain causes, "
            "materials and hidden parts unspecified. Keep the subject's expression and pose. "
            "Omit signatures and watermarks unless explicitly requested."
            if has_image else
            "Translate the idea faithfully into visual prose. Include only the stated facts. "
            "Leave the time, style, lighting and surroundings open wherever unspecified. "
            "A short complete answer is appropriate for a sparse idea."
        )
    constraints = (
        "Keep the requested subject, counts, lettering and spatial relationships. "
        "Respect any specified style. Never invent lettering, signatures or labels. "
    )
    if has_image:
        constraints += "Keep distinctive features, pose and contact points from the reference. "
    if level == "Develop":
        return constraints + (
            "Develop the scene with one plausible lighting or atmospheric choice. "
            "Describe its visible effect on existing shapes and surfaces in the scene."
        )
    return constraints + (
        "Design a visually surprising interpretation. Choose one bold visual concept "
        "for the medium, palette or environment where the request leaves room. "
        "Build the picture around it. Open with that concrete visual choice and "
        "show how it affects at least two existing elements. Output a single finished scene."
    )


def writing_brief(level, has_image, seed=-1, *, style_locked=False):
    """Keep the creative choice next to the brief even with long style overlays."""
    if level == "Exact" and not has_image:
        return ("Translate the user's scene into the selected language and format. "
                "Include exactly the supplied visual information. Stop at the last stated detail.")
    if level == "Develop":
        return ("Build one plausible scene. Give its light a particular source, color and "
                "visible path through the setting. Keep the specified shapes and positions. "
                "Leave surfaces unlettered unless the brief or source actually includes text.")
    if level == "Reimagine":
        if style_locked:
            return ("Keep the selected style and medium. Choose a bold interpretation within them "
                    "through strongly directional light or a surprising but coherent color harmony. "
                    "Give the existing forms a distinctive pattern of light and shadow. "
                    "Keep specified colors, shapes, counts and positions. Invent no writing.")
        # Small local readers tend to take the first example. Rotate the
        # suggestions reproducibly without changing the LLM sampling parameters.
        choices = ("layered cut paper", "colored glass", "a limited-ink print",
                   "a hand-built miniature", "translucent watercolor", "a cinematic silhouette",
                   "sculpted ceramic", "a luminous oil painting", "a woven tapestry")
        start = seed % len(choices) if seed >= 0 else random.SystemRandom().randrange(len(choices))
        a, b, c = (choices[start:] + choices[:start])[:3]
        return (f"Choose a striking artistic treatment such as {a}, {b}, "
                f"or {c}, if the medium is open. If a medium is specified, "
                "reinterpret the light and palette within it. Start with the chosen treatment. "
                "Describe its distinctive edges and textures throughout. Keep the exact shapes, "
                "counts and positions in the brief. Invent no writing."
                + (" Cover each feature once and finish on the dominant visual effect." if has_image else ""))
    return ""


def map_presentation(level, scene):
    """A saved map has no creative reader. Vary presentation, never observations."""
    if level not in ("Develop", "Reimagine"):
        return ""
    bold = level == "Reimagine"
    if getattr(scene, "overlaps", ()):
        return ("Strong graphic contrast at each overlapping contour divides the scene into layers of light and dark."
                if bold else "A gentle shift in local contrast where one contour crosses another gives the scene depth.")
    if any(item.material for item in getattr(scene, "elements", ())):
        return ("The surfaces form a graphic pattern of broad highlights and deep shadows with sharply defined edges."
                if bold else "Fine variations in light along the exposed edges bring out the texture of each surface.")
    if level == "Develop":
        return ("Subtle tonal separation draws the subject forward. The finest detail "
                "is concentrated along its contours and softens toward the outer frame.")
    return ("Bold blocks of light and dark carve out the subject's silhouette. "
            "The palette is concentrated in the subject, with muted tones in the surrounding space.")

"""Shared scene and output policy for Optic Scanner."""

from .data import (
    AGENTS,
    DETAIL_LEVELS,
    DIRECTOR_LIFE_INJECTION_INSTRUCTION,
    TAGS_OUTPUT_INSTRUCTION,
    get_detail_info,
    get_focus_template,
    get_model_prompt_max_words,
    is_video_model_type,
    model_uses_flux_json_schema,
    model_uses_ideogram_json_schema,
    resolve_focus_key,
)
from .logic import (
    IMAGE_SPECIALIZATION_CLAUSE,
    TEXT_ONLY_INSTRUCTION,
    build_model_type_guidance,
    build_observed_only_clause,
    build_shot_parameters_block,
    compute_aspect_ratio_info,
)
from .scanner_creativity import creative_rule, resolve_freedom
from .scanner_roles import REFERENCE_POSE_GUIDANCE, role_task


V3_INTENTS = ("auto", "create", "preserve", "edit", "stylize")

_PRODUCT_SCENE_RULE = (
    "Include the visible setting in the opening sentence, including whether the subject is indoors or outdoors "
    "when clear. Keep visible cargo, covers and attached items with the object they belong to. "
    "Describe these scene facts before surface detail or Focus."
)

_SOURCE_RULE = (
    "Preserve identity, count, signature details, head angle, gaze, expression, hand contact, "
    "pose, framing and scene geometry. Keep distinctive objects on their original side of the frame. "
    "Describe contact only when it is visible; describe nearby objects by their relative position. "
    "For unfamiliar details, describe outline, rigidity, position and what remains uncovered. "
    "Distinguish a component from the hardware or fabric that supports it. "
    "Describe unclear lettering by visible marks."
)
_RAW_REALISM_REFERENCE = (
    "Read the source geometry before choosing photographic materials. First establish shot size, viewpoint, "
    "subject silhouette and pose. For a person include the visible hairline "
    "or fringe and the gaze when visible; for an object identify its main outline and how it rests. "
    "Keep the reference's visual direction: the dominant palette, light direction, shadow depth, contrast, "
    "background, crop, and intentional genre details. Use frame-left and frame-right for visible directions. "
    "Locate distinctive parts against the nearest visible landmarks and keep their relative scale and spacing. "
    "For facial hardware, find its center and trace its outline against facial landmarks to both ends. "
    "Describe the main pieces first, then any visible links between them. Call a link continuous only if it can "
    "be followed between the pieces; preserve gaps and exposed skin between pieces where visible. "
    "Keep nearby surface markings distinct from the assembly. Where a detail is visibly inset or identified "
    "as embedded, describe whether its rim sits flush or projects, and how the surrounding surface meets it. "
    "Trace any exposed edge to the point where it disappears beneath the surrounding surface. "
    "When the junction is hidden or unclear, describe only its visible extent. "
    "For overlapping hands, give one concrete description of the nearer hand and one of the farther hand. "
    "Start with the most prominent visible fingertip. Give its direction in the frame and the nearby face or "
    "object landmark. Follow each visible fingertip back to its own hand where the connection is visible. "
    "Then locate the other hand by the parts that remain visible. Use contact and occlusion as the pose description "
    "only where those relations are visible; leave occluded details unspecified. "
    "Separate flat markings that follow an existing surface or crease from pieces with their own visible rim, "
    "thickness or contact shadow; keep implants separate from the ink. Describe a colored band by the surface "
    "it follows, where it starts and ends, and the gaps around it. If the category or substance is uncertain, "
    "preserve the visible outline, color and location without assigning a new structure."
)
_RAW_REALISM_REFERENCE_CHECK = (
    "Before returning the description, verify the most distinctive pieces and the main gesture against the image. "
    "Keep gaze direction separate from head angle. For the main gesture, verify where the foremost visible "
    "contour points and exactly what it crosses or obscures. Describe that geometry directly when contact is hidden. "
    "For each proposed layer or fitting, locate an independent boundary in the image before naming it. When "
    "only a change in color is visible, describe the pattern on the continuous surface. Keep the observed "
    "shape and position even if the material or purpose is uncertain."
)
_RAW_REALISM_OBSERVATION = (
    "Record reference facts for the next pass. Keep the count, shape and location of distinctive parts, "
    "including what touches or overlaps. Record the palette, light direction and where bright areas and shadows fall. "
    "Treat a drawn highlight as a bright area on its specific surface. Name wetness, gloss or polish only when "
    "the material itself supports that reading or the user specifies it. Leave uncertain materials and hidden features unspecified. "
    "This pass records observations only."
)
_RAW_REALISM_PHOTOGRAPHIC_LIGHT = (
    "Keep the source light direction, palette and depth of shadow. Describe how that light behaves on each relevant surface. "
    "On skin, use gradual tonal transitions and small, uneven local reflections. Describe pores and creases at the scale "
    "the framing and focus allow. Describe catchlights, iris color and pupils only when those details are visible. "
    "Keep narrow reflections on exposed metal. Describe a cast shadow only if a raised edge and the surface "
    "immediately beneath it are visible. For flush insets, follow the light across the joint. "
    "Preserve intentional shine on the particular makeup, garment or material that carries it. "
    "A bright area in an illustration alone does not establish wetness or gloss. Preserve the subject's construction and pose."
)
_INTENT_RULES = {
    "create": "Preserve all facts stated in the idea. Develop unspecified details through a coherent visual moment.",
    "preserve": "Keep the source scene and medium. Treat the user request as emphasis unless it explicitly requests a change.",
    "edit": "Describe the resulting scene with only the specific changes the user requests. Keep the other visible facts.",
    "stylize": "Apply the expressly requested medium or visual treatment. Keep scene content, geometry and subject identity.",
}


def resolve_v3_intent(intent: str, has_image: bool, has_request: bool, request: str = "") -> str:
    if intent not in V3_INTENTS:
        raise ValueError(f"Unknown V3 image intent: {intent}")
    if intent == "auto":
        from .scanner_intent import image_intent
        return image_intent(request) if has_image else "create"
    if (intent == "create") == has_image:
        raise ValueError("V3 create requires a text idea. Preserve, edit and stylize require an image.")
    if intent == "edit" and not has_request:
        raise ValueError("V3 edit requires a prompt specifying the change.")
    return intent


def _output_guidance(model_type: str, response_format: str, word_limit: int) -> str:
    if response_format == "tags":
        # Image tags close the content block, immediately before the language rule.
        return TAGS_OUTPUT_INSTRUCTION if is_video_model_type(model_type) else ""
    if model_type == "Prose (DiT)" and response_format == "text":
        return f"Return complete connected prose within {word_limit} words."
    if response_format == "json":
        if model_uses_ideogram_json_schema(model_type):
            return "Follow the Ideogram 4 JSON caption schema. Use concrete language for subjects and spatial composition."
        if model_uses_flux_json_schema(model_type, response_format):
            return "Use visual prose in the FLUX JSON fields for subjects, composition, materials and lighting."
        if model_type == "Prose (DiT)":
            return f"Use compact connected visual prose within the requested JSON fields, up to {word_limit} words."
        guidance = build_model_type_guidance(model_type)
        if guidance:
            return f"Apply these rules inside the requested JSON object.\n{guidance}"
        return "Use concrete visual descriptions inside the requested JSON object."
    if model_type == "MiniMax H3 Image" and response_format == "text":
        return (
            "Write connected prose for MiniMax H3 Image in natural paragraphs without section labels. Open with the medium, "
            "subject and framing, then develop spatial relationships, distinguishing details and material "
            "appearance. Use blank lines to separate distinct parts of the description. Describe the light, color "
            "and depth of field through their effects within the frame. "
            "Quote exact lettering intended to appear in the image. "
            f"Use up to {word_limit} words. Stop once the finished image is fully specified."
        )
    return build_model_type_guidance(model_type) or f"Return a coherent generation prompt within {word_limit} words."


def build_v3_system_prompt(
    *, agent: str, focus: str, intent: str, detail: str, width: int, height: int,
    model_type: str = "Prose (DiT)", response_format: str = "text", source_only: bool = False,
    from_observations: bool = False,
    creative_freedom: str = "Auto",
    video_duration: int = 0, video_aspect: str = "Auto", video_sound: str = "Auto", video_camera: str = "Auto",
) -> str:
    agent_text = AGENTS[agent]
    focus_key = resolve_focus_key(focus)
    h3_prose = model_type == "MiniMax H3 Image" and response_format == "text"
    is_video = is_video_model_type(model_type)
    live_action = agent == "Raw Realism" and not source_only and not is_video
    has_image = intent != "create"
    freedom = resolve_freedom("Exact" if source_only else creative_freedom, has_image=has_image, video=is_video)
    interpret = has_image and freedom in ("Develop", "Reimagine")
    reads_raw_reference = has_image and agent == "Raw Realism" and not is_video and not from_observations
    observing_art = source_only and has_image and agent == "Raw Realism" and not is_video
    if agent == "Raw Realism":
        role = (
            "Describe hard components by visible shape, edges, coverage and attachment. "
            "Record clearly visible material and finish. "
            "Use a photographic medium when the user explicitly asks for it."
        )
        if live_action:
            medium = "a live-action film still" if focus_key == "Cinematic" else "a real photograph"
            role = (
                f"Default to {medium} unless the user specifies another medium. "
                "State the finished photographic medium in the opening, including when the reference is art or anime. "
                "Translate drawn contours and stylized shapes into physically plausible features, hair, makeup, "
                "wardrobe, props or practical effects while preserving the recognizable silhouette and signature features. "
                "Describe a person as physically present at the stated camera distance, with understated skin "
                "texture and natural tonal variation. Preserve the reference's iris color and visible iris pattern, "
                "with distinct pupils and reflected catchlights where visible. Describe each fictional component "
                "as a physically present part of the depicted scene. Keep implanted parts integrated into the body, "
                "and describe accessories according to how they are worn or attached. For an explicitly requested "
                "subdermal implant, locate it against a landmark and describe the skin first: where its texture "
                "continues over the buried contour, which portion of the outline it conceals, and how much of "
                "the component is exposed, if any. Preserve the distinctive shape, scale and connections in "
                "visible relief or exposed material as appropriate. "
                "Anchor the photograph in plausible lighting: name its visible or implied direction, how it falls "
                "across the subject, and how focus separates foreground and background. Use restrained highlight "
                "contrast on skin. Avoid sharpening pores or exaggerating shine to signal realism. "
                "Preserve deliberate makeup, stylized colors and distinctive materials."
            )
    elif agent == "None" and freedom in ("Develop", "Reimagine"):
        role = "Describe the subject and its surroundings in a single visual scene."
    elif agent == "Hardcore 18+" and not is_video:
        role = "Describe visible adult subjects and their pose without inventing intimate activity."
    else:
        role = " ".join(line.split(": ", 1)[1] for line in agent_text.splitlines()
                        if line.startswith(("PURPOSE: ", "FOCUS: ", "CONCRETE: "))
                        and (is_video or not (line.startswith("CONCRETE: ") and '"' in line)))
    detail_info = get_detail_info(detail)
    max_words = detail_info["words"][1]
    if not source_only:
        max_words = min(max_words, get_model_prompt_max_words(model_type) or max_words)
    raw_ultra_reference = agent == "Raw Realism" and has_image and not is_video and detail_info == DETAIL_LEVELS["ultra"]
    evidence = "the source description and explicit user details" if from_observations else "the image"
    plain_prose = model_type == "Prose (DiT)" and response_format == "text"
    preserve_video_aspect = is_video and str(video_aspect or "Auto").strip().lower() != "auto"
    canvas_guidance = compute_aspect_ratio_info(width, height)["guidance"]
    if has_image and not is_video and canvas_guidance:
        # Keep the size and orientation, discard layout suggestions derived
        # solely from aspect ratio (e.g. full-length framing for a close-up).
        size = (f"The output canvas is {width}x{height}" if agent == "Raw Realism"
                else canvas_guidance.partition(").")[0] + ")")
        canvas_guidance = (
            f"{size}. Take the shot distance, crop and subject scale "
            "from the reference or explicit user instructions. Describe where the frame cuts the subject."
        )
    # Tags describe the shot qualities and motion without a timeline header.
    shot_profile = "Video" if is_video and response_format == "tags" else model_type
    shot_parameters = build_shot_parameters_block(
        shot_profile, video_duration, video_aspect, video_sound, video_camera,
    )
    task = _INTENT_RULES[intent]
    source = _SOURCE_RULE if has_image else TEXT_ONLY_INSTRUCTION
    if live_action and intent == "preserve":
        task = ("Keep the source scene and apply the agent's photographic treatment. "
                "Treat the user request as emphasis unless it explicitly requests a change.")
    if interpret and intent == "preserve":
        task = "Keep the reference's subject and spatial structure while interpreting its presentation."
    if not has_image and freedom in ("Exact", "Reimagine"):
        task = "Preserve all facts stated in the idea."
        source = "NO IMAGE IS ATTACHED. Realize the supplied idea directly."
    parts = [
        ("Record the source scene in plain prose for the next pass. Apply explicit user instructions before preset cues."
         if source_only else
         "Write a generation prompt showing the final scene. Apply explicit user instructions before preset cues."),
        task,
        source,
        REFERENCE_POSE_GUIDANCE if has_image and not from_observations else "",
        _RAW_REALISM_REFERENCE if reads_raw_reference else "",
        _RAW_REALISM_OBSERVATION if observing_art else "",
        (
            "The source description and explicit user details are the only scene evidence in this pass. "
            "Carry forward their shape, count, placement, contact and overlap. "
            "For a precise pose, repeat the established direction and overlap in the same words. "
            "Use one direction per action and preserve which body part performs it. "
            "For a partly covered feature, describe the coverage and leave its hidden shape or expression unspecified."
        ) if from_observations else "",
        f"Agent ({agent}): {role}",
        role_task(agent, has_image=has_image) if not is_video else "",
        (
            "The generator will receive only your prompt. Write a standalone description of the finished photograph, "
            "with the photographic medium and the scene's distinctive look in the opening. Lead with specific "
            "geometry and materials. State visible features in affirmative sentences. Keep every sentence visual "
            "and omit image references, editing commands, commentary and background story."
        ) if live_action and has_image else "",
        _PRODUCT_SCENE_RULE if has_image and agent in ("Products", "Transport") else "",
        get_focus_template(focus_key, has_image=has_image) if not observing_art else "",
        _RAW_REALISM_PHOTOGRAPHIC_LIGHT if live_action else "",
        IMAGE_SPECIALIZATION_CLAUSE if not is_video and not plain_prose else "",
        "Integrate shared details once. Lead with the subject, distinctive features and meaningful action or stillness. "
        "Use existing or expressly requested visual effects and camera settings.",
        DIRECTOR_LIFE_INJECTION_INSTRUCTION
        if not has_image and not source_only and not plain_prose and freedom in (None, "Develop") else "",
        canvas_guidance if not preserve_video_aspect else "",
        (
            f"Return a plain prose description within {max_words} words."
            + (f" The next stage prepares it for {model_type}." if build_model_type_guidance(model_type) else "")
        ) if source_only else _output_guidance(model_type, response_format, max_words),
        build_observed_only_clause(model_type, has_image) if not from_observations and not plain_prose
        and not observing_art and not interpret else "",
        (
            "Examine small, visible features that affect the image. Locate them on the subject and "
            "describe how they relate: edges and joins, contact and overlap, surface texture, and where "
            "light, shadow or focus changes across those surfaces. Use only cues relevant to this scene. "
            f"Aim for at least {detail_info['words'][0]} words when the scene supports that much distinct visual detail. "
            "Keep each detail distinct and omit unsupported specifics."
        ) if h3_prose and not source_only and detail_info == DETAIL_LEVELS["ultra"] else "",
        (
            "For Ultra, cover the distinct visible traits supported by the available evidence. Include face shape, "
            "nose bridge and tip, iris color and pattern, pupils, eyelids, eyebrow shape and density, cheek "
            "and lip contours, hairline, cut, parting and the direction of the hair. Use this as a list of "
            "features to check, including only those supported by the evidence. Describe expression through observable "
            "asymmetry, tension, gaze and the position of the mouth corners where visible. On exposed skin, "
            "locate visible pores, freckles, fine lines or makeup where the source supports them. If only "
            "the broader tone or finish is readable, describe at that scale. Retain individual costume "
            "details, material transitions and points of contact."
        ) if raw_ultra_reference else "",
        (
            "For a portrait, give the visible facial features, hair, expression and skin their own prose "
            "paragraph before describing hardware and costume. Before returning the prompt, recheck the face "
            f"paragraph against {evidence}. Add any missing visible features, especially the nose shape, brows and "
            "skin texture. Remove unsupported anatomical details. When a hand covers the mouth, omit the hidden "
            "lip contour and mouth-corner position; convey expression through the visible eyes and brows."
        ) if raw_ultra_reference and not source_only and response_format == "text" else "",
        (
            "Write in this order without headings: one photographic shot and its framing; the subject's pose, "
            "silhouette and recognizable construction; then materials, light, and visible focus falloff. Link "
            "each realism cue to the surface or junction where it is visible. Recheck the subject's silhouette "
            f"and strongest contact against {evidence}. Finish on a concrete visual detail and output only the prompt."
        ) if live_action and has_image and response_format == "text" else "",
        _RAW_REALISM_REFERENCE_CHECK if reads_raw_reference else "",
        shot_parameters,
        "Preserve the requested medium and the remaining source facts that fit the user's instructions."
        if has_image and not source_only and not live_action else "",
        creative_rule(freedom, has_image) if not source_only or not has_image else "",
        ("Describe the finished image in the requested language. Translate instructions into visible facts. "
         "Name only the final value of each changed property. Keep specified counts and directions attached "
         "to their objects. Copy intended visible lettering exactly in its original alphabet, placing "
         "sentence punctuation outside the quotes. Never print the user's instructions as lettering.")
        if not source_only and not is_video else "",
        TAGS_OUTPUT_INSTRUCTION if not source_only and not is_video and response_format == "tags" else "",
    ]
    return "\n\n".join(part for part in parts if part)

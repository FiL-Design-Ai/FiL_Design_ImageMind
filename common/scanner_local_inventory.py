"""Build the shared inventory from a connected local Comfy vision CLIP."""

import hashlib
import json
import re

from pydantic import model_validator

from .scanner_clip import can_generate_text, has_image_tokens, reset_clip_generation_runtime, resize_clip_frame
from .scanner_evidence_map import (
    PORTRAIT_READ,
    SKIN_HARDWARE_READ,
    SKIN_HARDWARE_TRACE,
    PortraitRead,
    SkinHardware,
    SkinHardwareRead,
    assemble,
    evidence_map,
    has_rigid_body_part,
    inventory_instructions,
    normalize_eye_states,
    observation_schema,
    reconcile_skin_read,
)
from .scanner_positions import (
    select_elements,
    accepted_pair,
    agreed_side,
    part_queries,
    part_text,
    position_text,
    Bounds,
    Extent,
)
from .scanner_scene_map import _unique_keys, unpack_model_json
from .scanner_scene_map_profiles import LocalSource, PhotographicTreatment, StoredSceneMap
from .scanner_photo_inventory import SINGLE_PHYSICAL, photographic_fields, question_for, requests_for
from .scanner_backdrop import upper_color
from .scanner_hand_observation import HAND_QUESTION, HAND_REQUEST, uncertain_hand, reconcile_hand
from .scanner_part_relations import read_crossings
from .scanner_hand_pose import measured_pose, single_hand_hint
from .scanner_forearm_links import read_forearm_links
from .scanner_hand_contours import contour_pose
from .scanner_roles import role_task
from .scanner_pose_expression import (
    BODY_READ, EXPRESSION_READ, OBSERVATION_QUERY, BodyView, ExpressionView,
    agreed_stance, expression_candidate, preserve_expression, stance_crop,
)
from .scanner_under_hand import UNDER_HAND, UNDER_HAND_QUERY, UnderHandView, face_crossed_by_hand, preserve_under_hand
from .scanner_viewpoint import VIEWPOINT_QUERY, VIEWPOINT_READ, check_viewpoint


class LocalPortraitRead(PortraitRead):
    @model_validator(mode="before")
    @classmethod
    def expand_eye_shorthand(cls, payload):
        return normalize_eye_states(payload)


def visible_eyes(portrait):
    return bool(portrait and any(
        eye and eye.state in ("open", "narrow", "closed") for eye in (portrait.left_eye, portrait.right_eye)
    ))


def unframed_eyes(portrait):
    return bool(portrait and all(
        eye and eye.state == "hidden" for eye in (portrait.left_eye, portrait.right_eye)
    ))


def box_value(value):
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def boxes_by_id(answer, requests):
    try:
        data = json.loads(unpack_model_json(answer), object_pairs_hook=_unique_keys)
    except ValueError:
        return {}
    if isinstance(data, dict):
        entries = data.items()
    elif isinstance(data, list):
        entries = (
            (entry.get("id", entry.get("label")), entry.get("bbox_2d")) for entry in data if isinstance(entry, dict)
        )
    else:
        return {}
    aliases = {}
    for key, description in requests.items():
        for name in (key, description):
            aliases.setdefault(name.strip().casefold(), set()).add(key)
    out = {}
    for name, value in entries:
        ids = aliases.get(name.strip().casefold()) if isinstance(name, str) else None
        if not ids or len(ids) != 1:
            continue
        key = next(iter(ids))
        out[key] = None if key in out else value
    return out


def parse_inventory(raw, agent="None"):
    # A material without its visible cue cannot establish what an object is made of.
    # Keep the independently supplied appearance and retain the original response in metadata.
    payload = json.loads(unpack_model_json(raw), object_pairs_hook=_unique_keys)
    omitted = []
    if isinstance(payload, dict):
        normalize_eye_states(payload.get("portrait"))
    if isinstance(payload, dict) and isinstance(payload.get("elements"), list):
        for item in payload["elements"]:
            if not isinstance(item, dict):
                continue
            material = item.get("material")
            candidates = material if isinstance(material, list) else [material] if material is not None else []
            valid = [
                entry
                for entry in candidates
                if isinstance(entry, dict)
                and all(isinstance(entry.get(k), str) and entry[k].strip() for k in ("name", "cue"))
            ]
            if len(valid) != len(candidates):
                omitted.append(item.get("id"))
            item["material"] = valid[0] if valid else None
            if len(valid) > 1:
                item["additional_materials"] = valid[1:]
    return observation_schema(agent).model_validate(payload), omitted


def read_local_inventory(clip, image, image_sha, seed, agent="None", focus="None", *, model_name=None, max_side=1024):
    if not can_generate_text(clip):
        raise ValueError("Scene Map: connect a local vision language model that generates text.")
    frame = resize_clip_frame(image, max_side)

    def generate(view, system, user, limit, *, do_sample=True):
        tokens = clip.tokenize(user, image=view, images=[view], min_length=1, thinking=False, system_prompt=system)
        if not has_image_tokens(tokens):
            raise ValueError("Scene Map: the connected CLIP did not accept image tokens.")
        ids = clip.generate(
            tokens,
            max_length=limit,
            do_sample=do_sample,
            temperature=0.2,
            top_p=0.95,
            top_k=50,
            seed=None if seed < 0 else seed,
            mtp=False,
        )
        return clip.decode(ids).strip()

    hand_hint = single_hand_hint(image)
    instructions = (
        inventory_instructions(agent, focus, hand_hint=hand_hint)
        + "\nFor this local mode, use the crop field for viewpoint and shot scale only. The program checks visible bounds independently. Give each element a short descriptive noun-based ID. Describe the visible shape of ambiguous marks without assigning a mechanism."
    )
    if task := role_task(agent, has_image=True):
        instructions += "\nWithin the existing JSON fields: " + task
    raw = generate(frame, instructions, "Inventory this image, using the specified JSON structure.", 2400)
    observed, omitted_materials = parse_inventory(raw, agent)
    scene = evidence_map(observed, width=image.shape[2], height=image.shape[1])
    labels = select_elements(scene)
    positions = {}
    directions = {}
    reads = {}
    backdrop = upper_color(frame[0, :, :, :3].detach().clamp(0, 1).mul(255).round().byte().cpu().numpy())
    if backdrop:
        scene.background_color = backdrop["observation"]
        reads["measured_background"] = backdrop
    if omitted_materials:
        reads["unsubstantiated_materials"] = omitted_materials

    def read_specialist(instruction, schema, key, *, question="Return the specific visible observations as JSON.",
                        limit=350, view=None, do_sample=True):
        reset_clip_generation_runtime()
        answer = generate(frame if view is None else view, instruction, question, limit, do_sample=do_sample)
        reads[key] = answer
        try:
            return schema.model_validate_json(unpack_model_json(answer))
        except ValueError:
            return None

    if agent == "Raw Realism" and not has_rigid_body_part(scene):
        scene.skin_hardware = None
        reads["skin_hardware_decision"] = {"method": "no_visible_candidate"}
    elif agent == "Raw Realism":
        trace = read_specialist(SKIN_HARDWARE_TRACE, SkinHardware, "skin_hardware_trace")
        question = "Return the specific visible observations as JSON."
        if trace and any(trace.model_dump().values()):
            question = (
                "Check this provisional contour trace against the picture before naming the relation. "
                "Correct it where the visible contact contradicts it.\n" + trace.model_dump_json()
            )
        audit = read_specialist(SKIN_HARDWARE_READ, SkinHardwareRead, "skin_hardware", question=question, limit=480)
        if trace is not None or audit is not None:
            contact, relation, method = reconcile_skin_read(trace, audit)
            scene.skin_hardware = contact
            reads["skin_hardware_decision"] = {
                "relation": relation,
                "cue": contact.edge if contact and method != "audited" else audit.cue if audit else None,
                "audit_relation": audit.relation if audit else None,
                "method": method,
            }
    portrait = scene.portrait
    if agent == "Portrait" or portrait or any(item.kind == "person" for item in scene.elements):
        audited = read_specialist(PORTRAIT_READ, LocalPortraitRead, "portrait", limit=420)
        if audited and any(audited.model_dump().values()):
            disagrees = (visible_eyes(portrait) and unframed_eyes(audited)) or (
                unframed_eyes(portrait) and visible_eyes(audited)
            )
            if not disagrees:
                supported = {key: value for key, value in audited.model_dump().items() if value is not None}
                scene.portrait = PortraitRead.model_validate((portrait.model_dump() if portrait else {}) | supported)
    if scene.portrait:
        pupil_visible = any(eye and eye.pupil_visible for eye in (scene.portrait.left_eye, scene.portrait.right_eye))
        if not pupil_visible:
            scene.portrait.gaze = None
        elif agent in ("Portrait", "Raw Realism"):
            def read_viewpoint(reflected):
                view = frame.flip((2,)) if reflected else frame
                reset_clip_generation_runtime()
                answer = generate(view, VIEWPOINT_READ, VIEWPOINT_QUERY, 280, do_sample=False)
                reads["viewpoint_mirror" if reflected else "viewpoint_original"] = answer
                return answer

            try:
                scene.viewpoint = check_viewpoint(read_viewpoint)
            except ValueError:
                pass

    def locate(requests, prefix=""):
        system = "Find the named items in this single image. For each supplied ID give the tight axis-aligned bounds of the complete visible item. Coordinates [left,top,right,bottom] on a 0 to 1000 scale in each axis. The origin is the top-left of the image. Use null where a named item is ambiguous or absent. Return one JSON object keyed by the supplied IDs."
        boxes = []
        for name, view in (("original", frame), ("reflected", frame.flip((2,)))):
            reset_clip_generation_runtime()
            answer = generate(view, system, json.dumps(requests), 650)
            reads[prefix + name] = answer
            boxes.append(boxes_by_id(answer, requests))
        return boxes

    if labels:
        boxes = locate(labels)
        for item in scene.elements:
            if item.id not in labels:
                continue
            a, m = (box_value(b.get(item.id)) for b in boxes)
            if accepted_pair(a, m):
                positions[item.id] = Extent(observation=item.appearance, box=a, mirrored_box=m)
        owners = part_queries(labels, positions)
        if owners:
            parts = {
                "handle": "the complete visible loop handle of the drinking vessel, including the opening",
                "windshield": "the single front windshield over the driver at the front end of the vehicle, excluding the side windows",
            }
            located = locate(
                {part: parts[part] + "; named owner: " + labels[key] for part, key in owners.items()}, "part_"
            )
            for part, key in owners.items():
                a, m = (box_value(view.get(part)) for view in located)
                if accepted_pair(a, m):
                    bounds = Bounds(box=a, mirrored_box=m)
                    if part_text(positions[key], part, bounds):
                        positions[key].parts[part] = bounds
                elif side := agreed_side(positions[key], part, a, m):
                    directions[key] = side
    portrait_crop = None
    people = [item for item in scene.elements if item.kind == "person"]
    if len(people) == 1:
        person = people[0]
        bounds = positions.get(person.id)
        if bounds and visible_eyes(scene.portrait) and min(bounds.box[1], bounds.mirrored_box[1]) >= 45:
            portrait_crop = "The whole head fits inside the frame, with space above it."
        elif unframed_eyes(portrait) and unframed_eyes(scene.portrait) and (
            re.search(r"\b(?:lower face|lower half of the face)\b", scene.crop or "", re.I)
            or (
                bounds and max(bounds.box[1], bounds.mirrored_box[1]) <= 20
                and re.search(r"\b(?:chin|jawline)\b", person.appearance, re.I)
            )
        ):
            portrait_crop = "Only the lower face enters from the top of the frame."
    if portrait_crop:
        scene.crop = portrait_crop

    src = LocalSource(
        image_sha256=image_sha,
        vision_image_sha256=hashlib.sha256(frame.contiguous().cpu().numpy().tobytes()).hexdigest(),
        model=model_name or type(clip.cond_stage_model).__name__,
        transport="comfy-clip",
    )
    records = {}
    for key, label in requests_for(scene).items():
        if key == "crop" and portrait_crop:
            continue
        reset_clip_generation_runtime()
        answer = generate(frame, SINGLE_PHYSICAL, question_for(key, label), 430)
        reads[f"photographic_{key}"] = answer
        try:
            parsed = json.loads(unpack_model_json(answer), object_pairs_hook=_unique_keys)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            records[key] = parsed
    hand = uncertain_hand(scene, records)
    if hand is not None:
        answers = []
        for tag, view in (("direct", frame), ("mirror", frame.flip((2,)))):
            reset_clip_generation_runtime()
            response = generate(view, HAND_QUESTION, HAND_REQUEST, 350)
            reads["finger_pattern_" + tag] = response
            try:
                answers.append(json.loads(unpack_model_json(response), object_pairs_hook=_unique_keys))
            except ValueError:
                answers.append(None)
        decision = reconcile_hand(hand, answers, records, positions)
        if decision:
            reads["finger_pattern_decision"] = decision
    def read_relation(view, system, query, limit):
        reset_clip_generation_runtime()
        return generate(view, system, query, limit)

    reads["part_relations"] = read_crossings(scene, frame, read_relation)
    measured = measured_pose(scene, image)
    if measured:
        reads["two_hand_pose"] = {"previous": scene.pose, "measurements": measured[1]}
        scene.pose = measured[0]
        records.pop("pose", None)
    elif scene.pose and any(item.kind == "gesture" for item in scene.elements):
        links = read_forearm_links(frame, read_relation)
        reads["forearm_links"] = links
        agreement = links["consensus"]
        if agreement and agreement["front"] and len(agreement["tips"]) == 2:
            scene.pose = links["consensus_pose"]
            records.pop("pose", None)
    if not measured:
        traced_pose, contour_evidence = contour_pose(scene, image)
        if contour_evidence:
            reads["hand_contours"] = contour_evidence
        if traced_pose:
            # Wrist directions alone do not establish contact or depth. Keep the suggestion in the read evidence.
            reads["hand_contours"]["suggested_pose"] = traced_pose
    if agent in ("Raw Realism", "Portrait") and face_crossed_by_hand(scene):
        def consult_under_hand(view, key):
            reset_clip_generation_runtime()
            answer = generate(view, UNDER_HAND, UNDER_HAND_QUERY, 255, do_sample=False)
            reads[key] = answer
            return UnderHandView.model_validate_json(unpack_model_json(answer))

        try:
            direct = consult_under_hand(frame, "under_hand_direct")
            if direct.sees_black_cloth() or direct.lids == "narrow":
                mirror = consult_under_hand(frame.flip((2,)), "under_hand_mirror")
                reads["under_hand_agreement"] = preserve_under_hand(scene, direct, mirror)
        except ValueError:
            pass
    if agent == "Raw Realism":
        def consult_pair(view, instruction, schema, key):
            return [
                read_specialist(instruction, schema, f"{key}_{side}", question=OBSERVATION_QUERY,
                                limit=200, view=pixels, do_sample=False)
                for side, pixels in (("direct", view), ("mirror", view.flip((2,))))
            ]

        if (body := stance_crop(scene, frame, positions)) is not None:
            body_reads = consult_pair(body, BODY_READ, BodyView, "stance")
            if all(body_reads) and (confirmed_pose := agreed_stance(*body_reads)):
                reads["stance_preserved"] = confirmed_pose
                scene.pose = confirmed_pose
                records.pop("pose", None)
        if expression_candidate(scene):
            expression_reads = consult_pair(frame, EXPRESSION_READ, ExpressionView, "expression")
            if all(expression_reads):
                reads["expression_preserved"] = preserve_expression(scene, *expression_reads)
    treatments = photographic_fields(scene, records, positions)
    if directions:
        _, blocks = assemble(scene, "Raw Realism")
        anchors = {f["field"]: f["text"] for block in blocks for f in block}
        for key, side in directions.items():
            field = f"elements.{key}.appearance"
            note = "Both views locate this part on the same side of its owner."
            entry = treatments.get(field)
            if len(entry.rendering if entry else anchors[field]) + len(side) + 1 > 1800:
                continue
            if entry is None:
                if len(treatments) >= 32:
                    continue
                entry = PhotographicTreatment(observation=anchors[field], rendering=anchors[field], basis=note)
                treatments[field] = entry
            elif len(entry.basis) + len(note) < 1798:
                entry.basis += " " + note
            entry.rendering += " " + side
            entry.requires[f"positions.{key}"] = position_text(positions[key])
    return StoredSceneMap(scene=scene, source=src, positions=positions, photographic_treatments=treatments), raw, reads

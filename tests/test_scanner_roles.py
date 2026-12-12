import json
from unittest.mock import Mock

import pytest
import torch

from FiL_Design_ImageMind.common import scanner_local_inventory as inventory
from FiL_Design_ImageMind.common.data import AGENTS, get_visible_agent_keys, resolve_agent_key
from FiL_Design_ImageMind.common.scanner_evidence_map import ROLE_KINDS, evidence_map, inventory_instructions
from FiL_Design_ImageMind.common.scanner_photo_inventory import photographic_fields
from FiL_Design_ImageMind.common.scanner_pose_expression import BodyView, ExpressionView, agreed_stance, preserve_expression
from FiL_Design_ImageMind.common.scanner_scene_map_profiles import LocalSource, PhotographicTreatment, StoredSceneMap, compile_stored_map
from FiL_Design_ImageMind.common.scanner_under_hand import UnderHandView, preserve_under_hand
from FiL_Design_ImageMind.common.scanner_viewpoint import VIEWPOINT_READ, check_viewpoint
from FiL_Design_ImageMind.common.scanner_roles import REFERENCE_POSE_GUIDANCE, reference_check, reference_notes, role_task
from FiL_Design_ImageMind.nodes.node_scanner import FiLOpticScanner
from executor_harness import as_the_executor_calls_it


def test_visible_roles_have_distinct_tasks_and_neutral_fallback():
    for has_image in (True, False):
        assert role_task("None", has_image=has_image) == ""
        assert role_task("Unknown", has_image=has_image) == ""
        tasks = set()
        for visible in get_visible_agent_keys():
            key = resolve_agent_key(visible)
            task = role_task(visible, has_image=has_image)
            assert task == role_task(key, has_image=has_image)
            if key != "None":
                assert ("visible evidence" if has_image else "user's brief") in task
            tasks.add(task)
        assert len(tasks) == len(AGENTS)


@pytest.mark.parametrize("agent", ROLE_KINDS)
def test_reference_observation_is_shared_across_agents(agent):
    instructions = inventory_instructions(agent, hand_hint="The thumb points almost straight up.")
    assert REFERENCE_POSE_GUIDANCE in instructions
    assert 'Add "portrait"' in instructions
    assert "The thumb points almost straight up." in instructions
    assert "FOCUS OVERLAY" not in instructions


def test_reference_notes_omit_plain_eye_reads_and_nonexistent_hardware():
    portrait = '{"left_eye":{"state":"open","color":"blue"},"right_eye":{"state":"open"}}'
    assert reference_notes("Portrait", portrait) == ""
    assert reference_notes("Raw Realism", "NONE.") == ""
    assert reference_notes("Raw Realism", '{"answer":"NONE"}') == ""
    assert reference_notes("Raw Realism", '{"boundary":null}') == ""


@pytest.mark.parametrize(("agent", "system_rule", "final_check"), [
    ("Portrait", "Locate visible pupils relative to the whites and corners of their own eyes.",
     "An eye outside the view has no described lid, iris or gaze."),
    ("Raw Realism", "which surface overlaps the other?",
     "preserve the edges that partly hide a mechanism"),
])
def test_scanner_sends_role_checks_with_a_reference(
    stub_scanner_generate, agent, system_rule, final_check,
):
    generate = Mock(return_value="Soft side light outlines the head and shoulders.")
    stub_scanner_generate(generate)
    execute = as_the_executor_calls_it(FiLOpticScanner)
    options = dict(
        config={"provider": "ollama", "model": "qwen3-vl"},
        agent=agent, prompt_mode="Hybrid", model_type="MiniMax H3 Image", language="en",
    )
    execute(image=torch.zeros(1, 16, 16, 3), **options)
    captured = generate.call_args.kwargs
    assert system_rule in captured["system_prompt"]
    assert REFERENCE_POSE_GUIDANCE in captured["system_prompt"]
    assert final_check in captured["user_prompt"]
    assert reference_check(agent) in captured["user_prompt"]

    execute(prompt="A person in soft light.", **options)
    captured = generate.call_args.kwargs
    assert system_rule not in captured["system_prompt"]
    assert REFERENCE_POSE_GUIDANCE not in captured["system_prompt"]
    assert final_check not in captured["user_prompt"]


def test_local_read_uses_specialist_only_during_inventory(monkeypatch):
    raw = json.dumps({
        "subject": "a blue blouse", "crop": None, "composition": "Centered.",
        "source_medium": None, "medium_evidence": None, "pose": None,
        "elements": [{"id": "blouse", "kind": "garment", "material": None,
                      "appearance": "A fold runs from the button to the hem."}],
        "overlaps": [], "lighting": None,
    })
    monkeypatch.setattr(inventory, "reset_clip_generation_runtime", lambda: None)
    monkeypatch.setattr(inventory, "single_hand_hint", lambda image: "The thumb points almost straight up.")
    frame = torch.zeros(1, 16, 16, 3)

    def read(**kwargs):
        clip = Mock()
        clip.tokenize.return_value = {"type": "image"}
        clip.decode.side_effect = lambda _: raw if clip.generate.call_count == 1 else "{}"
        saved, _, _ = inventory.read_local_inventory(clip, frame, "0" * 64, 123, **kwargs)
        return saved, [call.kwargs["system_prompt"] for call in clip.tokenize.call_args_list]

    original, control = read()
    saved, specialized = read(agent="Fashion")
    assert specialized[0].startswith(control[0])
    assert role_task("Fashion", has_image=True) in specialized[0]
    assert control[1:] == specialized[1:]
    assert saved.model_dump() == original.model_dump()

    focused, moment = read(focus="Emotion & Motion")
    assert "Count the extended fingers" in moment[0]
    assert "connected sentences" in moment[0]
    assert "The thumb points almost straight up." in moment[0]
    assert "The thumb points almost straight up." in control[0]
    assert "FOCUS OVERLAY" not in control[0]
    assert moment[1:] == control[1:]
    assert focused.model_dump() == original.model_dump()


@pytest.mark.parametrize(("detail", "runs_junction_read"), [
    ({"id": "chin_cord", "kind": "other", "appearance": "A black cord rests on the jaw."}, False),
    ({"id": "face_paint", "kind": "graphic", "appearance": "Paint gives the effect of a rigid mask."}, False),
    ({"id": "jaw_plate", "kind": "other", "appearance": "A rigid plate covers part of the jaw."}, True),
])
def test_local_raw_realism_requires_visible_rigid_part_and_keeps_cropped_eyes(
    monkeypatch, detail, runs_junction_read,
):
    raw = json.dumps({
        "subject": "A person", "crop": "The lower face fills the upper edge.", "composition": "A close view.",
        "source_medium": "Photograph", "medium_evidence": None, "pose": None, "overlaps": [],
        "lighting": None, "skin_hardware": {"edge": "A wire disappears beneath the skin."},
        "portrait": {"left_eye": "hidden", "right_eye": "hidden"},
        "elements": [
            {"id": "chin", "kind": "person", "appearance": "The chin enters from above.", "material": None},
            {**detail, "material": None},
        ],
    })
    portrait = json.dumps({
        "head": "The nose points toward frame-left.", "gaze": None,
        "left_eye": "hidden", "right_eye": {"state": "hidden"},
    })
    monkeypatch.setattr(inventory, "reset_clip_generation_runtime", lambda: None)
    monkeypatch.setattr(inventory, "single_hand_hint", lambda image: "")
    clip = Mock()
    clip.tokenize.return_value = {"type": "image"}

    def decode(_):
        instruction = clip.tokenize.call_args.kwargs["system_prompt"]
        if clip.generate.call_count == 1:
            return raw
        if instruction == inventory.PORTRAIT_READ:
            return portrait
        return "{}"

    clip.decode.side_effect = decode
    saved, _, reads = inventory.read_local_inventory(
        clip, torch.zeros(1, 16, 16, 3), "0" * 64, 123, agent="Raw Realism",
    )
    assert ("skin_hardware_trace" in reads) == runs_junction_read
    assert ("skin_hardware" in reads) == runs_junction_read
    if not runs_junction_read:
        assert saved.scene.skin_hardware is None
    assert saved.scene.subject == "a person"
    assert "only the lower face" in saved.scene.crop.lower()
    assert "photographic_crop" not in reads
    assert saved.scene.portrait.left_eye.state == saved.scene.portrait.right_eye.state == "hidden"
    assert saved.scene.portrait.gaze is None


@pytest.mark.parametrize("medium", ["Digital photograph", "digital image", None])
def test_local_photo_rewrite_keeps_key_appearance_and_action(medium):
    observed, _ = inventory.parse_inventory(json.dumps({
        "subject": "a seated performer", "crop": None, "composition": "A black mirror is in front.",
        "source_medium": medium, "medium_evidence": None, "overlaps": [], "lighting": None,
        "pose": "The performer leans forward, holding a brush at the lower lip.",
        "elements": [{
            "id": "person", "kind": "person", "material": None,
            "appearance": "The person wears black, red and white face paint.",
        }],
    }))
    treatments = photographic_fields(evidence_map(observed, 100, 100), {
        "pose": {"visible": "A brush in the hand", "depicted": "The person holds a brush."},
        "composition": {"visible": "A mirror", "depicted": "A mirror stands on a table."},
        "lighting": {"visible": "Glitter on the lipstick.", "depicted": "The performer wears black face paint."},
        "object_person": {
            "visible": "Paint on the nose", "depicted": "The person has a painted face.",
            "response": "The paint has a slight sheen along the bridge of the nose.",
        },
    })
    assert set(treatments) == {"elements.person.appearance"}
    treatment = treatments["elements.person.appearance"]
    assert treatment.additive
    assert "black, red and white face paint" in treatment.observation
    assert treatment.rendering == "The paint has a slight sheen along the bridge of the nose."


def test_old_local_map_keeps_articulated_pose_after_an_unconfirmed_conversion():
    observed, _ = inventory.parse_inventory(json.dumps({
        "subject": "a person", "crop": None, "composition": "Centered close portrait.",
        "source_medium": "digital image", "medium_evidence": None, "overlaps": [],
        "lighting": "Soft light falls across the hand.",
        "pose": "The thumb points up. The index and middle fingers extend to frame-right.",
        "elements": [{"id": "hand", "kind": "gesture", "appearance": "An ungloved hand.", "material": None}],
    }))
    source = LocalSource(image_sha256="0" * 64, vision_image_sha256="0" * 64, model="local", transport="comfy-clip")
    scene = evidence_map(observed, 640, 960)
    saved = StoredSceneMap(scene=scene, source=source, photographic_treatments={
        "pose": PhotographicTreatment(observation=scene.pose, rendering="The hand covers the mouth.", basis="Visible hand."),
        "lighting": PhotographicTreatment(observation=scene.lighting, rendering="A black hood frames the face.", basis="Visible hood."),
    })
    result, _, applied = compile_stored_map(saved, "Raw Realism")
    assert scene.pose in result and scene.lighting in result
    assert applied == []


@pytest.mark.parametrize("agent", ["None", "Portrait", "Raw Realism"])
def test_named_finger_pose_replaces_only_the_conflicting_generalization(agent):
    pose = "The index and middle fingers point toward frame-right. The ring and little fingers curl inward."
    appearance = "The hand crosses the face. The fingers are extended and the thumb is raised. The nails are glossy."
    raw = json.dumps({
        "subject": "a person", "crop": None, "composition": "Centered close portrait.",
        "source_medium": "photograph", "medium_evidence": None, "overlaps": [], "lighting": None, "pose": pose,
        "elements": [{"id": "hand", "kind": "gesture", "appearance": appearance, "material": None}],
    })
    observed, _ = inventory.parse_inventory(raw)
    saved = StoredSceneMap(scene=evidence_map(observed, 640, 960))

    result, blocks, _ = compile_stored_map(saved, agent)
    hand = next(fragment for block in blocks for fragment in block if fragment["field"] == "elements.hand.appearance")
    assert hand["text"] == "The hand crosses the face. The thumb is raised. The nails are glossy."
    assert pose in result and saved.scene.elements[0].appearance == appearance

    for other_pose in ("The hand crosses the face.", "The other hand rests below. " + pose):
        saved.scene.pose = other_pose
        assert appearance in compile_stored_map(saved, agent)[0]
    saved.scene.pose = pose
    saved.scene.elements[0].appearance = "The fingers are extended toward the cheek. The nails are glossy."
    assert saved.scene.elements[0].appearance in compile_stored_map(saved, agent)[0]


def test_under_hand_refinement_keeps_eye_visibility_and_requires_agreement():
    observed, _ = inventory.parse_inventory(json.dumps({
        "subject": "a person", "crop": None, "composition": "Centered close portrait.",
        "source_medium": "digital image", "medium_evidence": None, "overlaps": [], "lighting": None,
        "pose": "The hand covers the mouth and nose.",
        "portrait": {"left_eye": "open", "right_eye": "open", "gaze": "The eyes look up."},
        "elements": [{"id": "hand", "kind": "gesture", "appearance": "An ungloved hand.", "material": None}],
    }))
    scene = evidence_map(observed, 640, 960)
    direct = UnderHandView(lower_cover="black_cloth", coverage="mouth_and_chin", lower_cue="Black fabric under the fingers.",
                           lids="narrow", gaze="lens", eye_cue="Both pupils are centered.")
    mismatch = direct.model_copy(update={"lower_cover": "skin", "lids": "open"})
    assert preserve_under_hand(scene, direct, mismatch) == []
    assert preserve_under_hand(scene, direct, direct) == ["face_cloth_under_hand", "narrow_lids", "lens_gaze"]
    assert scene.pose == observed.pose and "mouth and chin" in scene.elements[-1].appearance
    assert scene.portrait.left_eye.state == scene.portrait.right_eye.state == "narrow"
    assert scene.portrait.gaze == "The eyes look toward the camera."
    both_closed = evidence_map(observed, 640, 960)
    both_closed.portrait.left_eye.state = both_closed.portrait.right_eye.state = "closed"
    assert preserve_under_hand(both_closed, direct, direct) == ["face_cloth_under_hand"]
    assert both_closed.portrait.left_eye.state == "closed"


def test_stance_requires_mirrored_joint_directions():
    direct = BodyView(torso="profile", support="one_foot", raised_leg="frame_left", leg_height="horizontal",
                      high_arm="frame_right", other_arm="frame_left")
    mirror = direct.model_copy(update={"raised_leg": "frame_right", "high_arm": "frame_left", "other_arm": "frame_right"})
    assert agreed_stance(direct, direct) is None
    assert agreed_stance(direct, mirror.model_copy(update={"torso": "front"})) is None
    assert agreed_stance(direct, mirror) == (
        "The subject balances on one foot, seen from the side. The lifted leg extends nearly horizontally toward "
        "frame-left. One arm extends up toward frame-right. The other arm reaches out toward frame-left."
    )


def test_expression_requires_visible_eyes_and_matching_reads():
    observed, _ = inventory.parse_inventory(json.dumps({
        "subject": "a person", "crop": None, "composition": "A close portrait.",
        "source_medium": "photograph", "medium_evidence": None, "pose": "The person laughs while leaning forward.",
        "portrait": {"left_eye": "open", "right_eye": "open", "gaze": "The eyes look up."},
        "elements": [{"id": "person", "kind": "person", "appearance": "Short dark hair.", "material": None}],
        "overlaps": [], "lighting": None,
    }))
    scene = evidence_map(observed, 640, 960)
    smile = ExpressionView(cheeks="raised", lids="narrow", mouth="open_smile", gaze="lens")
    assert not preserve_expression(scene, smile, smile.model_copy(update={"mouth": "neutral"}))
    assert preserve_expression(scene, smile, smile)
    assert scene.portrait.left_eye.state == scene.portrait.right_eye.state == "narrow"
    assert scene.portrait.gaze == "The eyes look toward the camera."
    text, _, _ = compile_stored_map(StoredSceneMap(scene=scene), "Raw Realism")
    assert "The cheeks lift into the lower eyelids" in text
    scene.portrait.left_eye.state = "covered"
    assert not preserve_expression(scene, smile, smile)


@pytest.mark.parametrize(("reflected_angle", "confirmed"), [
    ("from below", "from below"),
    ("from above", None),
    ("approximately at eye level", None),
])
def test_local_camera_viewpoint_requires_agreement_without_rewriting_chin(
    monkeypatch, reflected_angle, confirmed,
):
    observed = json.dumps({
        "subject": "a performer", "crop": "Close-up.", "composition": "The figure fills the frame.",
        "source_medium": "Photograph", "medium_evidence": None, "pose": None, "overlaps": [], "lighting": None,
        "portrait": {"head": "The chin lifts.", "left_eye": "open", "right_eye": "open"},
        "elements": [{"id": "person", "kind": "person", "appearance": "The performer faces forward.", "material": None}],
    })
    monkeypatch.setattr(inventory, "reset_clip_generation_runtime", lambda: None)
    monkeypatch.setattr(inventory, "single_hand_hint", lambda image: "")
    clip = Mock()
    clip.tokenize.return_value = {"type": "image"}
    frame = torch.zeros(1, 16, 16, 3)
    frame[:, :, :5] = 1
    reads = []

    def decode(_):
        context = clip.tokenize.call_args.kwargs
        if clip.generate.call_count == 1:
            return observed
        if context["system_prompt"] == VIEWPOINT_READ:
            reads.append(context["image"])
            angle = "from below" if len(reads) == 1 else reflected_angle
            evidence = (
                {"cue_face_angle": "The underside of the nose is visible.", "cue_chin_tilt": "The chin lifts."}
                if len(reads) == 1 else
                {"visible_cue": "The lower edge of the nose is visible.", "chin_tilt_cue": "The jaw angles up."}
            )
            return json.dumps({"face_angle": angle, "chin_tilt": "upward", **evidence})
        return "{}"

    clip.decode.side_effect = decode
    saved, _, _ = inventory.read_local_inventory(clip, frame, "0" * 64, 123, agent="Raw Realism")
    assert len(reads) == 2 and torch.equal(reads[1], reads[0].flip((2,)))
    assert saved.scene.viewpoint == confirmed
    prompt, fields, _ = compile_stored_map(saved, "Raw Realism")
    assert "The chin lifts." in prompt
    assert any(part["field"] == "portrait.viewpoint" for part in fields[0]) == bool(confirmed)


def test_level_camera_with_raised_chin_stops_after_first_view():
    reply = Mock(return_value='```json\n{"face_angle":"approximately at eye level","chin_tilt":"upward","cue":"The nostrils are visible."}\n```')
    assert check_viewpoint(reply) is None
    reply.assert_called_once_with(False)

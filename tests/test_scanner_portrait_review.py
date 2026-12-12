from types import SimpleNamespace

import pytest

from FiL_Design_ImageMind.common.scanner_portrait_review import (
    DepthRead, SpatialRead, portrait_coverage, reconcile_spatial, roll_sentence,
)


@pytest.mark.parametrize("photo", [True, False])
def test_portrait_checks_both_compilers_and_actual_emission(photo):
    fields = {
        "frame+subject": "A portrait in water.", "composition": "A horizontal line across the chest.",
        "pose": "The torso leans. A hand rests on the chest.", "portrait.gaze": "Forward.",
    }
    if photo:
        fields.update({"portrait.head": "Straight.", "portrait.left_eye": "The eye is open.",
                       "portrait.right_eye": "The eye is open."})
    else:
        fields.update({"portrait.head_tilt": "Raised.", "portrait.eye_visibility": "Both eyes are open."})
    blocks = [[{"field": k, "text": v} for k, v in fields.items()]]
    read = SpatialRead(eye_centers=[260, 310, 320, 660], head="Chin raised.",
                       left_lid="half-lidded", right_lid="half-lidded", gaze="Looking down.",
                       gesture="Fingers touch the neck.", overlap="Water covers two fingers.",
                       immersion="Ripples surround the face.")
    saved = SimpleNamespace(scene_review=SimpleNamespace(spatial=read), scene=SimpleNamespace(width=600, height=900))
    reconcile_spatial(read, blocks, 600, 900, set(), lambda _: False)
    text = " ".join(part["text"] for part in blocks[0])
    assert "chest" not in text and "torso leans" in text and "half-lidded" in text
    assert blocks[0][1]["text"] == read.immersion
    coverage = portrait_coverage(saved, blocks, text)
    assert coverage.pop("surface") == "uncertain"
    assert set(coverage.values()) == {"present"}
    assert portrait_coverage(saved, blocks, text.replace(read.gesture, ""))["gesture"] == "omitted"


def test_uncertain_landmarks_preserve_valid_siblings():
    read = SpatialRead(eye_centers=[1100, 220, 690, 224], gaze="uncertain", left_lid="closed")
    assert read.eye_centers is None and read.gaze is None and read.left_lid == "closed"
    assert roll_sentence([530, 130, 210, 90], 600, 900) is None
    assert "viewer's right" in roll_sentence([330, 220, 270, 600], 600, 900)


def test_spatial_magnitude_contact_and_expression():
    blocks = [[{"field": "frame+subject", "text": "A portrait."},
               {"field": "portrait.expression", "text": "Calm."}]]
    read = SpatialRead(eye_centers=[280, 200, 320, 600], hand_path=[840, 250, 550, 420],
                       contact="Two pads rest below the jaw.", expression="One brow lifts.",
                       gesture="The hand rests against the neck.")
    reconcile_spatial(read, blocks, 600, 900, set(), lambda _: False)
    fields = {p["field"]: p["text"] for p in blocks[0]}
    assert "slight 9-degree" in fields["portrait.roll"]
    assert fields["portrait.contact"] == read.contact and fields["portrait.expression"] == read.expression
    assert "up toward the right" in fields["portrait.hand_path"]


def test_raw_painting_fallback_preserves_props_and_expression():
    from FiL_Design_ImageMind.common.scanner_scene_map_profiles import depict_painted_scene, is_synthetic_medium

    assert is_synthetic_medium("tempera on cardboard")
    assert not is_synthetic_medium("photograph")
    blocks = [[{"field": "frame+subject", "text": "A vertical photograph of a painting of a person laughing."},
               {"field": "photographic.frame+subject", "text": "Visible brushstrokes."},
               {"field": "background", "text": "A painting of a forest hangs behind."}]]
    depict_painted_scene(blocks)
    assert blocks[0][0]["text"] == "A vertical live-action photograph of a person laughing."
    assert len(blocks[0]) == 2 and "painting" in blocks[0][1]["text"]


def test_contact_below_lips_requires_neck_context():
    from FiL_Design_ImageMind.common.scanner_portrait_review import localize_contact

    read = SpatialRead(hand_path=[900, 120, 540, 500], contact="Finger rests below the lip.")
    lips = [350, 400, 420, 600]
    assert localize_contact(read, lips).contact is None
    read.overlap = "The neck and hand are submerged."
    assert "neck" in localize_contact(read, lips).contact
    assert localize_contact(read, [500, 400, 530, 600]).contact == read.contact


def test_depth_read_preserves_camera_relation_and_matches_only_indexed_edges():
    fields = {"frame+subject": "A person in water.", "portrait.expression": "The lips are parted.",
              "portrait.gaze": "Gaze left, away from the camera.",
              "overlap.person.robe": "The person covers the robe."}
    read = SpatialRead(left_lid="open", right_lid="open", gaze="Slightly down to the left.",
                       immersion="The body is submerged.", expression="Relaxed lips are slightly parted.",
                       overlap="Robe in front.", depth=DepthRead(surface="Ripples veil the hands.",
                       pairs={"overlap.person.robe": "The robe covers the hands.", "frame+subject": "Other."}))
    blocks = [[{"field": k, "text": v} for k, v in fields.items()]]
    reconcile_spatial(read, blocks, 600, 900, set(), lambda _: False)
    output = {p["field"]: p["text"] for p in blocks[0]}
    assert output["frame+subject"] == fields["frame+subject"]
    assert "past the camera" in output["portrait.gaze"]
    assert "visible opening" in output["portrait.expression"]
    assert output["overlap.person.robe"] == "The robe covers the hands."
    assert output["portrait.surface"] == "Ripples veil the hands."


def test_exact_framing_requires_corroborated_full_immersion():
    from FiL_Design_ImageMind.common.scanner_portrait_review import emphasize_observed_moment

    first = {"field": "frame+subject", "text": "A person in water."}
    depth = {"field": "portrait.surface", "text": "Ripples and highlights veil the face."}
    extent = {"field": "review.detail_0", "text": "Water fills the whole frame."}
    state = {"field": "portrait.immersion", "text": "Partially submerged."}
    rows = [[first, depth, extent, state]]
    emphasize_observed_moment(rows)
    assert rows[0][1] == depth
    state["text"] = "Completely submerged."
    emphasize_observed_moment(rows)
    assert "both sides of the head" in rows[0][1]["text"]
    assert depth in rows[0]


def test_exact_expression_keeps_original_jaw_and_camera_direction():
    from FiL_Design_ImageMind.common.scanner_portrait_review import emphasize_observed_moment

    fields = {"frame+subject": "A portrait.", "pose": "His brow is furrowed.",
              "portrait.gaze": "Eyes to the right.",
              "portrait.expression": "The brows are furrowed, the lips are pressed together and the jaw is set."}
    blocks = [[{"field": k, "text": v} for k, v in fields.items()]]
    emphasize_observed_moment(blocks)
    assert "inner brows" in blocks[0][1]["text"] and "jaw is set" in blocks[0][1]["text"]
    assert blocks[0][2]["text"] == fields["portrait.gaze"]


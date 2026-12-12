from hashlib import sha256
import json
from types import SimpleNamespace

import numpy as np
import pytest
import requests
import torch

from FiL_Design_ImageMind.common.models import ModelAnswer
from FiL_Design_ImageMind.common.scanner_photo_inventory import FaceLight, apply_face_light, light_response, photographic_fields
from FiL_Design_ImageMind.common.scanner_positions import Extent
from FiL_Design_ImageMind.common.scanner_scene_map_profiles import PhotographicTreatment, StoredSceneMap, compile_stored_map
from FiL_Design_ImageMind.common.scanner_scene_review import Landmarks, mouth_corner, portrait_findings, reconcile_review_emission
from FiL_Design_ImageMind.common import scanner_scene_runtime
from FiL_Design_ImageMind.common.base import InferenceError
from FiL_Design_ImageMind.common.scanner_backdrop import blue_field_reaches_lower_edge, dark_blue_green_margins
from FiL_Design_ImageMind.common.scanner_arm_ownership import (
    ArmJointView, LowerFingersView, agree_hand_connections,
)
from FiL_Design_ImageMind.common.scanner_evidence_map import Element, EvidenceMap, Eye, Material
from FiL_Design_ImageMind.common.scanner_eye_rim import EyeRimView, agree_eye_rim, eye_rim_candidate
from FiL_Design_ImageMind.common.scanner_face_expression import (
    FACE_EXPRESSION, SINGLE_EYE_EXPRESSION_READ, SINGLE_EYE_FACE_LIGHT_READ,
    EyeStreakView, FaceExpression, agree_eye_streak,
    has_closed_eye_streak_cue, visible_expression,
)
from FiL_Design_ImageMind.common.scanner_garment_grip import (
    GRIP_POSITION, GarmentGrip, GripContourView, GripView, agree_garment_grip, agree_grip_contour, has_garment_grip,
)
from FiL_Design_ImageMind.common.scanner_grasp import GraspView, agree_grasp, apply_grasp
from FiL_Design_ImageMind.common.scanner_gesture_trace import (
    GESTURE_TRACE, FingertipView, GestureTrace, agree_fingertip_contact, agree_gesture, describe_gesture,
)
from FiL_Design_ImageMind.common.scanner_luminous_grid import LuminousGrid, read_luminous_grid
from FiL_Design_ImageMind.common.scanner_ornaments import retain_ear_details, retain_headgear_ornament
from FiL_Design_ImageMind.common.scanner_photo_layout import (
    PHOTO_LAYOUT, EyeFocusCue, PhotoCue, PhotoLayout, confirmed_eye_focus, preserve_split_light, preserve_subject_focus, reconcile_layout,
)
from FiL_Design_ImageMind.common.scanner_practical_construction import (
    PAIRED_COVERAGE, PRACTICAL_CONSTRUCTION, PairedCoverage, PracticalConstruction, practical_clues,
)
from FiL_Design_ImageMind.common.scanner_physical_reconstruction import (
    FACE_SKIN, FACE_SURFACE_DETAIL, PHYSICAL_RECONSTRUCTION,
    FaceSurfaceDetail, HairFramingRead, PhysicalFace, PhysicalReading, PhysicalReconstruction, PhysicalSurface, VisibleFaceSkin,
    compile_physical, confirmed_hair_framing, observation_sha, preserve_covered_neckline, preserve_frame_cues, preserve_surface_finish,
    preserved_expression, reconcile_face_detail, reconcile_worn_face_paint,
)
from FiL_Design_ImageMind.common.scanner_evidence_map import SkinHardware, SkinHardwareRead, evidence_map, reconcile_skin_read
from FiL_Design_ImageMind.common.scanner_local_inventory import parse_inventory
from FiL_Design_ImageMind.common.scanner_pose_expression import FRAME_STANCE_READ
from FiL_Design_ImageMind.common.scanner_portrait_review import SpatialRead, portrait_coverage
from FiL_Design_ImageMind.common.scanner_portrait_moment import GripAngle, PortraitMoment, apply_portrait_moment, reconcile_red_mark_side
from FiL_Design_ImageMind.common.scanner_reference_layout import (
    COMPACT_REFERENCE_READ, GRIPPED_LAYER_READ, LOCAL_LIGHT_READ, REFERENCE_LAYOUT_READ, SINGLE_EYE_COMPOSITION_READ,
    SINGLE_EYE_ANGLE_READ, SINGLE_EYE_CROP_READ, SINGLE_EYE_SHOULDER_READ,
    CompactReference, LightEdge, ReferenceLayout, SingleEyeAngle,
    StoredCompactReference, StoredReferenceLayout, compact_reference_fragments, measure_light_edges, reference_fragments,
)
from FiL_Design_ImageMind.common.scanner_scene_map import SavedSceneMap, SceneMap, compile_scene_map, parse_scene_json
from FiL_Design_ImageMind.common.scanner_sleeve_contact import SLEEVE_CONTACT, SleeveContactView, agree_sleeve_contact
from FiL_Design_ImageMind.common.scanner_surface_response import (
    SURFACE_RESPONSE, SurfaceFinish, SurfaceResponse, reconcile_coverage_finish, reconcile_finish,
)
from FiL_Design_ImageMind.common.scanner_viewpoint import VIEWPOINT_READ
from FiL_Design_ImageMind.nodes import node_scanner
from FiL_Design_ImageMind.nodes.node_scanner import FiLOpticScanner

OPTIONS = dict(
    prompt_mode="Scene Map", agent="Raw Realism", agent_focus="None",
    model_type="MiniMax H3 Image", response_format="text", language="en", detail_level="normal",
)
CONFIG = {"provider": "google", "model": "gemini-3.5-flash-lite"}
SCENE = {
    "schema_version": 1,
    "framing": "tight vertical",
    "subject": "a person with blue bangs",
    "pose": "One finger angles toward frame-right.",
    "occlusions": "The nearer hand partly covers the mouth.",
    "details": [
        {"id": "finger_bands", "observed": "Dark blue bands cross the fingers."},
        {
            "id": "implant",
            "observed": "A stepped metal link joins two angled cheek plates.",
            "skin_boundary": "The exposed metal sits flush with the surrounding skin.",
        },
    ],
    "lighting": "Cool frontal light falls across both hands.",
}


@pytest.mark.parametrize("response", [
    "A rose tattoo on the woman's shoulder catches the light.",
    "The woman's shoulder tattoo catches the light.",
])
def test_scene_map_keeps_extent_with_the_observed_owner(response):
    person = Element(id="woman", kind="person", appearance="A woman with straight blue hair.", material=None)
    garment = Element(id="jacket", kind="garment", appearance="A dark jacket with a high collar.", material=None)
    scene = EvidenceMap(
        schema_version=3, width=576, height=1024, subject="a woman in profile", crop=None,
        composition="The woman stands on the right.", source_medium="digital illustration", medium_evidence=None,
        pose=None, elements=[person, garment], overlaps=[], lighting=None,
    )
    observations = {
        "object_woman": {"visible": "A mark on her shoulder.", "depicted": response},
        "object_jacket": {"visible": "Creases at the collar.", "depicted": "A dark jacket with collar creases."},
    }
    treatments = photographic_fields(scene, observations)
    assert set(treatments) == {"elements.jacket.appearance"}

    # Saved maps can contain the older misplaced replacement. Do not trust its field key.
    treatments["elements.woman.appearance"] = PhotographicTreatment(
        observation=person.appearance, rendering=response, basis="A mark on her shoulder.",
    )
    treatments["elements.jacket.appearance"] = PhotographicTreatment(
        observation=garment.appearance, rendering="A stripe reflects light.", basis="A visible stripe.",
        additive=True,
    )
    saved = StoredSceneMap(
        scene=scene, photographic_treatments=treatments,
        positions={
            item.id: Extent(observation=item.appearance, box=[200, 200, 1000, 1000], mirrored_box=[0, 200, 800, 1000])
            for item in scene.elements
        },
    )
    text, blocks, applied = compile_stored_map(saved, "Raw Realism")
    assert response not in text
    fields = [part["field"] for block in blocks for part in block]
    jacket_at = fields.index("elements.jacket.appearance")
    assert fields[jacket_at + 1:jacket_at + 3] == ["positions.jacket", "photographic.elements.jacket.appearance"]
    woman_at = fields.index("elements.woman.appearance")
    assert fields[woman_at + 1] == "positions.woman"
    assert applied == ["elements.jacket.appearance"]


def test_portrait_skin_is_local_and_keeps_gesture_and_expression():
    from FiL_Design_ImageMind.common.scanner_surface_response import resolve_portrait_skin

    parts = {
        "frame+subject": "A photograph of a woman.", "crop": "Tight close-up.",
        "portrait.nose": "The nose is smooth and skin-toned, with a small decal.",
        "portrait.eye_visibility": "Both eyes are closed.",
        "pose": "The hand pulls up a sleeve.", "occlusions": "The sleeve hides the lips.",
        "elements.chrome.surface": "Smooth, polished metal.",
    }

    def compile_parts(**override):
        return [[{"field": k, "text": v} for k, v in (parts | override).items()]]

    blocks = compile_parts()
    assert resolve_portrait_skin(blocks)
    assert not resolve_portrait_skin(blocks)
    result = {p["field"]: p["text"] for p in blocks[0]}
    assert "pores" in result.pop("photographic.skin")
    assert "small decal" in result.pop("portrait.nose")
    assert result == {k: v for k, v in parts.items() if k != "portrait.nose"}
    colored = compile_parts(lighting="Red and cyan lights fall across the cheeks.")
    assert resolve_portrait_skin(colored)
    assert "softly shaded" in colored[0][-1]["text"]
    underlit = compile_parts(**{
        "portrait.nose": "Soft shading lines suggest a natural facial contour.",
        "elements.skin.appearance": "Natural skin tone along the collarbone.",
        "elements.skin.surface": "The skin exhibits a smooth, matte finish.",
        "lighting": "A cyan glow originates from the torso, while the upper face remains in soft, natural ambient shadow.",
    })
    assert resolve_portrait_skin(underlit)
    fragments = {part["field"]: part["text"] for part in underlit[0]}
    assert "reflected ambient light" in fragments["lighting"]
    assert "cyan glow originates from the torso" in fragments["lighting"]
    assert "pores beside the nose" in fragments["photographic.skin"]
    assert "smooth" not in fragments["elements.skin.surface"]
    assert fragments["pose"] == parts["pose"]
    underlit[0] = [part for part in underlit[0] if not part["field"].startswith(("elements.skin", "photographic.skin"))]
    assert not resolve_portrait_skin(underlit)
    for key, value in [("portrait.nose", "Skin-toned resin."), ("portrait.nose", "Hidden."),
                       ("crop", "A distant figure."), ("frame+subject", "A masked woman.")]:
        assert not resolve_portrait_skin(compile_parts(**{key: value}))


def test_review_pitch_is_independent_of_gaze():
    read = Landmarks(chin="raised", pitch_cue="Both nostrils and underside of jaw visible.", mark_x=[100, 550])
    assert read.mark_x is None
    parts = [[{"field": k, "text": s} for k, s in (
        ("frame+subject", "A portrait."), ("portrait.head_tilt", "Neutral."),
        ("portrait.gaze", "Looking down."),
    )]]
    findings = portrait_findings(read, parts, 400, 600)
    assert len(findings) == 1 and findings[0].target == 1
    assert "lifted high" in findings[0].text
    parts[0][1]["text"] = "Bowed."
    assert portrait_findings(read, parts, 400, 600) == []


def test_forearm_slope_requires_local_lines_and_reverses_in_mirror():
    import numpy as np
    from FiL_Design_ImageMind.common.scanner_scene_review import crossing_slope

    cv2 = pytest.importorskip("cv2")
    rgb = np.zeros((600, 400, 3), dtype=np.uint8)
    arm = [500, 0, 500, 1000]
    assert crossing_slope(rgb, arm) is None
    for offset in (0, 15, 30):
        cv2.line(rgb, (60, 356 + offset), (340, 244 + offset), (255, 255, 255), 3)
    assert crossing_slope(rgb, arm) < -.3
    assert crossing_slope(rgb[:, ::-1], arm) > .3
    assert crossing_slope(rgb, [100, 0, 100, 1000]) is None


def test_grid_review_preserves_grip_and_requires_continuous_blue(monkeypatch):
    import numpy as np
    from FiL_Design_ImageMind.common import scanner_scene_review as review

    rgb = np.full((960, 640, 3), (5, 50, 188), dtype=np.uint8)
    rgb[:, ::24] = (80, 255, 255)
    monkeypatch.setattr(review, "review_pixels", lambda encoded: rgb)
    blocks = [[{"field": k, "text": v} for k, v in (
        ("frame+subject", "A woman."), ("pose", "She grips the hem, exposing the torso."),
        ("elements.fabric.appearance", "A projection or light-emitting mesh display mapped over the torso skin."),
        ("lighting", "Ambient light on the face, with cyan light below the chin."),
    )]]
    marks = Landmarks(pattern="Blue grid across the torso.")
    edits = {f.target: f.text for f in portrait_findings(marks, blocks, 640, 960)}
    assert "tiny squares" in edits[-1] and "grips the hem" in edits[1]
    assert "opaque cobalt surface" in edits[2]
    assert 3 not in edits
    with_soft_face = marks.model_copy(update={"face_spill": "faint"})
    assert any(f.target == 3 and "natural skin tones" in f.text
               for f in portrait_findings(with_soft_face, blocks, 640, 960))
    with_colored_face = marks.model_copy(update={"face_spill": "strong"})
    assert not any(f.target == 3 for f in portrait_findings(with_colored_face, blocks, 640, 960))
    rgb[:] = (220, 160, 125)
    rgb[:, ::24] = (80, 255, 255)
    assert [f.target for f in portrait_findings(marks, blocks, 640, 960)] == [-1]


def test_review_replay_and_invalidation():
    saved = StoredSceneMap(scene=SceneMap.model_validate(SCENE))
    finding = dict(kind="omission", target=-1, cue="Bright curl", text="One curl rests on the brow.")

    def review(*items):
        return scanner_scene_runtime.review_inventory(
            saved, "Raw Realism", "None", lambda **kw: json.dumps({"findings": items}), {},
        )

    checked = review(finding)
    assert checked.scene_review.status == "checked"
    out = FiLOpticScanner.execute(scene_map=checked.model_dump_json(), **OPTIONS).result
    assert out[2]["scene_review_status"] == "checked" and not out[2]["vision_read"]
    assert out[0].count(finding["text"]) == 1
    assert finding["text"] not in compile_stored_map(checked, "Portrait")[0]
    changed = checked.model_copy(deep=True)
    changed.scene.subject = "a different person"
    out = FiLOpticScanner.execute(scene_map=changed.model_dump_json(), **OPTIONS).result
    assert out[2]["scene_review_status"] == "stale" and finding["text"] not in out[0]
    for invalid in (finding, finding | {"target": 99}, finding | {"kind": "contradiction", "target": 0},
                    finding | {"text": "A digital illustration."}):
        rejected = review(finding, invalid)
        assert rejected.scene_review.status == "invalid"
        assert compile_stored_map(rejected, "Raw Realism")[0] == compile_stored_map(saved, "Raw Realism")[0]


def test_exact_material_light_review_replays_without_changing_pose_or_confirmed_hardware():
    scene = EvidenceMap(
        schema_version=3, width=640, height=960, subject="a woman", crop="Waist-up.",
        composition="The figure stands at frame-left.", source_medium="Digital illustration",
        medium_evidence="Outlined shapes.", pose="Her fingers pinch the collar.", lighting="Dim amber edge light.",
        overlaps=[], elements=[Element(id="emblem", kind="other", appearance="Two gold arcs.", material=None)],
    )
    reading = PhysicalReading(
        subject="a woman", framing="Waist-up.", action="Her fingers pinch the collar.",
        surfaces=[
            PhysicalSurface(id="emblem", cue="Two thin gold arcs on her neck",
                            appearance="Painted gold arcs on her neck."),
            PhysicalSurface(id="clasp", cue="A hard hinged edge",
                            appearance="A hinged chrome clasp holds the collar."),
        ],
        lighting="A strong amber light floods the whole face.",
    )
    reconstruction = PhysicalReconstruction(
        observation_sha256=scanner_scene_runtime.observation_sha(scene), reading=reading,
        photo_layout=PhotoLayout(placements=[{
            "id": "emblem", "cue": "The arcs end below the ear.",
            "appearance": "The arcs follow the side of her neck and end below the ear.",
        }]),
        surface_response=SurfaceResponse(surfaces=[SurfaceFinish(
            id="emblem", cue="A strong gold color", appearance="A layer of wet paint pools at the lower end.",
            sheen="glossy",
        )]),
    )
    saved = StoredSceneMap(scene=scene, physical_reconstruction=reconstruction)
    options = OPTIONS | {"creative_freedom": "Exact"}
    legacy, _, _ = FiLOpticScanner.execute(scene_map=saved.model_dump_json(), **options).result
    assert "Two thin gold arcs" in legacy and "end below the ear" in legacy
    assert "inlaid" not in legacy and "wet paint" not in legacy

    saved = scanner_scene_runtime.review_inventory(
        saved, "Raw Realism", "None", lambda **_: '{"findings":[]}', {},
    )
    grounded = {
        "elements.emblem.appearance": "Two thin gold arcs trace her neck.",
        "lighting": "Amber catches the chrome edge and fades before reaching the softly shaded face.",
    }

    def review(**kwargs):
        assert kwargs["system_prompt"] == scanner_scene_runtime.MATERIAL_LIGHT_REVIEW
        draft = json.loads(kwargs["user_prompt"])
        targets = draft["editable_claims"]
        assert "pose" not in targets and "Her fingers pinch the collar." in draft["fixed_context"]
        assert targets["elements.emblem.appearance"]["visual_only"]
        return json.dumps({"edits": {
            field: {"cue": "A narrow highlight at the edge.", "text": text}
            for field, text in (grounded | {"pose": "She reaches with her other hand.",
                                            "elements.clasp.appearance": ""}).items()
        }})

    scanner_scene_runtime.read_material_light(saved, "Raw Realism", "None", review, {})
    prompt, _, compiled = FiLOpticScanner.execute(scene_map=saved.model_dump_json(), **options).result
    assert "material_light" in compiled["applied_photographic_treatments"]
    assert "Her fingers pinch the collar." in prompt
    assert "hinged chrome clasp" in prompt and "end below the ear" in prompt
    assert grounded["lighting"] in prompt and "floods" not in prompt
    assert grounded["elements.emblem.appearance"] in prompt
    assert "inlaid" not in prompt and "wet paint" not in prompt

    reconstruction.reading.surfaces[0].cue = "Fine texture on the bare neck."
    reconstruction.reading.surfaces[0].appearance = "Painted or cosmetic arcs on the skin of her neck."
    blocks = [[{"field": "elements.emblem.appearance",
                "text": "Two thin gold arcs trace her neck. They are flat pigment on the skin."}]]
    scanner_scene_runtime.resolve_material_alternatives(saved, blocks)
    assert blocks[0][0]["text"] == "Two thin gold arcs trace her neck."

    saved.scene.lighting = "The key light is cool."
    stale, _, _ = FiLOpticScanner.execute(scene_map=saved.model_dump_json(), **options).result
    assert grounded["lighting"] not in stale


@pytest.mark.parametrize(("field", "text"), [
    ("pose", "She reaches with her other hand."),
    ("lighting", "A projection or light-emitting sheet."),
])
def test_material_light_review_rejects_noneditable_or_ambiguous_replacements(field, text):
    blocks = [[{"field": "frame+subject", "text": "A photograph."}, {"field": field, "text": "Observed."}]]
    read = scanner_scene_runtime.ReviewRead.model_validate({"findings": [
        {"kind": "contradiction", "target": 1, "cue": "A visible edge.", "text": text},
    ]})
    with pytest.raises(ValueError, match="Invalid material or lighting correction"):
        scanner_scene_runtime.validate_material_light(read.findings, blocks, lambda _: False)


def test_review_requires_localized_nail_and_visible_mouth():
    lips = [300, 400, 360, 600]
    assert mouth_corner(lips, [335, 595, 375, 650]) == "right"
    assert mouth_corner(lips, [335, 350, 375, 405]) == "left"
    for nail in (None, [330, 475, 380, 515], [391, 596, 451, 623], [330, 610, 380, 590]):
        assert mouth_corner(lips, nail) is None
    parts = [[{"field": key, "text": line} for key, line in (
        ("frame+subject", "A photograph."), ("portrait.lip_posture", "Parted lips."),
        ("portrait.mouth", "The mouth is not visible."), ("pose", "Index finger against lips."),
        ("occlusions", "The finger covers the lips."),
    )]]
    read = Landmarks(lips=lips, nail=[330, 595, 370, 640], hand="One index finger.")
    edits = portrait_findings(read, parts, 500, 700)
    assert [(f.target, f.text) for f in edits] == [(1, "")]
    parts[0][2]["text"] = "The mouth is partially visible."
    edits = portrait_findings(read, parts, 500, 700)
    assert [f.target for f in edits] == [3, 4]
    assert all("frame-right" in f.text for f in edits)


def test_review_restores_mark_without_inventing_an_eye_side_or_gaze():
    blocks = [[{"field": k, "text": s} for k, s in (
        ("frame+subject", "A person."), ("portrait.eye_visibility", "Closed."),
        ("portrait.gaze", "Looking left."), ("elements.paint.appearance", "A blue streak."),
        ("elements.paint.placement", "It starts on the neck."),
    )]]
    read = Landmarks(mark="A blue streak extends from the eye to the neck.", mark_x=500)
    findings = portrait_findings(read, blocks, 500, 700)
    assert {f.target for f in findings} == {1, 2, 4, -1}
    assert next(f for f in findings if f.target == -1).text == read.mark
    assert next(f for f in findings if f.target == 2).text == ""
    read.mark = "A gold streak from the eye to the neck."
    assert {f.target for f in portrait_findings(read, blocks, 500, 700)} == {1, 2}


def test_cloud_workflow_skips_local_vision_and_reads_each_image(monkeypatch):
    def generate(**options):
        assert options["provider"] == "google"
        inventory = {
            "subject": "a vase", "crop": None, "composition": "Centered.",
            "source_medium": "photograph", "medium_evidence": None, "pose": None,
            "elements": [{"id": "vase", "kind": "other", "appearance": "Blue glaze.", "material": None}],
            "overlaps": [], "lighting": None,
        }
        return ModelAnswer(json.dumps(inventory), CONFIG["model"])

    monkeypatch.setattr(node_scanner._model_client, "generate", generate)
    monkeypatch.setattr(scanner_scene_runtime, "single_hand_hint", lambda image: pytest.fail("Local hand detector"))
    images = [torch.zeros(1, 24, 24, 3), torch.ones(1, 24, 24, 3)]
    sources = [FiLOpticScanner.execute(
        config=CONFIG, image=frame, scene_map="read:v3:cloud", **OPTIONS,
    ).result[2]["scene_map"]["source"] for frame in images]
    assert all(src["transport"] == "google-generate-content" for src in sources)
    assert sources[0]["image_sha256"] != sources[1]["image_sha256"]


def test_exact_cloud_text_reads_compact_reference_in_the_first_request(monkeypatch):
    calls = []

    def generate(**options):
        calls.append(options)
        assert COMPACT_REFERENCE_READ in options["system_prompt"]
        inventory = {
            "subject": "a vase", "crop": None, "composition": "Centered.",
            "source_medium": "digital illustration", "medium_evidence": "Flat patches of color.", "pose": None,
            "elements": [{"id": "vase", "kind": "other", "appearance": "Blue glaze.", "material": None}],
            "overlaps": [], "lighting": None,
            "compact_reference": {
                "observations": {
                    "subject": "a blue vase", "viewpoint": "from table height",
                    "framing": "The vase sits at the center of the frame",
                    "features": [
                        {"appearance": "a thin white band", "placement": "around the base"},
                        {"appearance": "three red dots", "placement": "below the rim"},
                    ],
                    "markings": [{"appearance": "a small gold emblem", "placement": "on the left side"}],
                    "edge_details": [{"appearance": "a silver spoon", "placement": "at the bottom edge"}],
                    "setting": "The table is bare around it",
                    "ambient_light": "Cool light fills the room",
                    "light_accents": [
                        {"appearance": "a narrow warm reflection", "placement": "on the left side of the rim"},
                    ],
                },
                "edges": [{"first": {"name": "rim", "x": 300, "y": 300},
                           "second": {"name": "base", "x": 700, "y": 500},
                           "lit_side": "above", "edge": "hard"}],
            },
        }
        return ModelAnswer(json.dumps(inventory), CONFIG["model"])

    monkeypatch.setattr(node_scanner._model_client, "generate", generate)
    text, _, metadata = FiLOpticScanner.execute(
        config=CONFIG, image=torch.zeros(1, 24, 24, 3), scene_map="read:v3:cloud",
        creative_freedom="Exact", **OPTIONS,
    ).result
    assert len(calls) == 1
    assert len(calls[0]["images"]) == 3
    assert metadata["applied_photographic_treatments"] == ["compact_reference"]
    assert text == ("A live-action photograph of a blue vase from table height. The vase sits at the center of the frame. "
                    "The crop also shows a silver spoon at the bottom edge. "
                    "Visible details include a thin white band around the base and three red dots below the rim. "
                    "The visible markings are a small gold emblem on the left side. "
                    "The table is bare around it. Cool light fills the room. "
                    "Local light includes a narrow warm reflection on the left side of the rim.")
    replay = FiLOpticScanner.execute(scene_map=json.dumps(metadata["scene_map"]), creative_freedom="Exact", **OPTIONS)
    assert replay.result[0] == text
    assert len(calls) == 1


def test_compact_hardware_reads_and_reviews_the_final_draft(stub_scanner_generate):
    inventory = {
        "subject": "a cyborg woman", "crop": "close-up", "composition": "Centered portrait.",
        "source_medium": "digital illustration", "medium_evidence": "Flat colors.",
        "pose": "The subject faces forward.", "lighting": "Neon catches the jaw.", "overlaps": [],
        "elements": [{"id": "jaw", "kind": "other", "appearance": "A metal jaw sits along the cheeks."}],
        "portrait": {"left_eye": {"state": "open"}, "right_eye": {"state": "open"}},
        "skin_hardware": {"edge": "Skin borders the metal along the cheeks."},
        "compact_reference": {"observations": {
            "subject": "a cyborg woman", "framing": "A centered close-up", "orientation": "She faces forward",
            "moment": "The subject has a wide, aggressive expression with her mouth open, revealing metal teeth.",
            "features": [{"appearance": "a straight fringe", "placement": "above the eyebrows"}],
            "optical_overlays": [{"appearance": "short violet bands", "placement": "across both eyes"}],
            "light_accents": [{"appearance": "pink light", "placement": "on the cheek nearest the jaw"}],
            "ambient_light": "Intense, multicolored neon creates high-contrast reflections across the face.",
        }},
    }
    reviewed = []

    def generate(**options):
        system = options["system_prompt"]
        if system == SINGLE_EYE_CROP_READ:
            return ModelAnswer('{"crop":null}', CONFIG["model"])
        if system == LOCAL_LIGHT_READ:
            return ModelAnswer('{}', CONFIG["model"])
        if system == scanner_scene_runtime.COMPACT_FACE_DETAIL_READ:
            return ModelAnswer(json.dumps({
                "hairline": "A straight fringe rests above both eyebrows.",
                "eyes": "Each eye shows a violet ring.",
                "mouth": "A tongue is visible below the long upper fangs.",
                "expression": "The brows remain relaxed.",
            }), CONFIG["model"])
        if system.startswith(scanner_scene_runtime.MATERIAL_LIGHT_REVIEW):
            draft = json.loads(options["user_prompt"])
            reviewed.append(draft)
            assert "photographic.surface_response" in draft["editable_claims"]
            assert "lighting.accents" in draft["editable_claims"]
            assert "reference.optics" not in draft["editable_claims"]
            assert "A centered close-up." in draft["fixed_context"]
            assert any("violet bands across both eyes" in part for part in draft["fixed_context"])
            return ModelAnswer(json.dumps({"edits": {
                "lighting": {"cue": "Pink reaches just the near cheek.", "text": "The face stays softly shaded."},
                "photographic.surface_response": {
                    "cue": "Fine skin sits beside a hard metal highlight.",
                    "text": "A thin pink reflection follows the metal edge beside the skin.",
                },
                "lighting.accents": {
                    "cue": "Violet bands cross the eyes.", "text": "Glitch bands illuminate the entire face.",
                },
            }}), CONFIG["model"])
        assert COMPACT_REFERENCE_READ in system
        return ModelAnswer(json.dumps(inventory), CONFIG["model"])

    stub_scanner_generate(generate)
    options = OPTIONS | {"creative_freedom": "Exact"}
    text, _, metadata = FiLOpticScanner.execute(
        config=CONFIG, image=torch.zeros(1, 24, 24, 3), scene_map="read:v3:cloud", **options,
    ).result
    assert len(reviewed) == 1
    assert metadata["applied_photographic_treatments"] == ["compact_reference", "material_light"]
    assert "aggressive" not in text and "mouth open, revealing metal teeth" in text
    assert "straight fringe above the eyebrows" in text
    assert "short violet bands across both eyes" in text
    assert "A straight fringe rests above both eyebrows." in text
    assert "A tongue is visible below the long upper fangs." in text
    assert "Glitch bands illuminate" not in text and "pink light on the cheek nearest the jaw" in text
    assert "The face stays softly shaded." in text
    assert "A thin pink reflection follows the metal edge beside the skin." in text

    saved = metadata["scene_map"]
    replay = FiLOpticScanner.execute(scene_map=json.dumps(saved), **options).result
    assert replay[0] == text and len(reviewed) == 1
    saved["compact_reference"]["reading"]["observations"]["framing"] = "A wider crop"
    stale = FiLOpticScanner.execute(scene_map=json.dumps(saved), **options).result
    assert "A wider crop." in stale[0] and "The face stays softly shaded." not in stale[0]
    assert stale[2]["applied_photographic_treatments"] == ["compact_reference"]


def test_vehicle_direction_is_compiled_from_visible_face_positions():
    reference = CompactReference.model_validate({"observations": {
        "subject": "a delivery van", "framing": "The van fills the middle of the frame",
        "orientation": "The van faces left", "features": [], "ambient_light": "Soft morning light fills the street",
        "vehicle_faces": {
            "subject": "the delivery van", "front": {"name": "windshield and headlights", "x": 720, "y": 475},
            "flank": {"name": "side door", "x": 440, "y": 500},
        },
    }})
    block, = compact_reference_fragments(reference, 900, 600)
    assert {part["field"]: part["text"] for part in block}["reference.orientation"] == (
        "The front of the delivery van faces the camera on frame-right, with its visible flank extending to frame-left."
    )


@pytest.mark.parametrize(("edge", "eyelid", "state", "light_mode"), [
    ("right", "narrowed", "narrowed in a squint", "none"),
    ("right", "narrowed", "narrowed in a squint", "detail"),
    ("left", "open", "open", "none"),
])
def test_exact_cloud_text_preserves_single_eye_at_frame_edge(stub_scanner_generate, edge, eyelid, state, light_mode):
    crop = {"edge": edge, "landmarks": ["nose", "mouth"], "eyelid": eyelid}
    layout = {
        "face_box": [490, 45, 1000, 545],
        "eye": {"x": 680, "y": 163 if edge == "right" else 600},
        "nose": {"x": 915, "y": 280},
        "mouth": {"x": 890, "y": 385},
        "view": "The chin is raised slightly",
        "headroom": "The forehead and a sweep of hair remain above the brow",
        "setting": "A pale wall is visible to the left of the hair",
        "hair": "Hair fills the left half and partly covers the shoulder",
        "shoulder": "The near shoulder reaches the lower left corner",
        "layout": "A provider summary of the same observations.",
    }
    checks = []

    def generate(**options):
        if options["system_prompt"] == SINGLE_EYE_CROP_READ:
            checks.append(len(options["images"]))
            return ModelAnswer(json.dumps({"crop": crop}), CONFIG["model"])
        if options["system_prompt"] == SINGLE_EYE_COMPOSITION_READ:
            checks.append(len(options["images"]))
            return ModelAnswer(json.dumps(layout), CONFIG["model"])
        if options["system_prompt"] == SINGLE_EYE_SHOULDER_READ:
            checks.append(len(options["images"]))
            return ModelAnswer('{"shoulder":"Hair crosses the bare shoulder at the lower left edge"}', CONFIG["model"])
        if options["system_prompt"] == SINGLE_EYE_ANGLE_READ:
            checks.append(len(options["images"]))
            return ModelAnswer('{"turn":"slight_right","pitch":"below","cue":"The underside of the nose is visible"}', CONFIG["model"])
        if options["system_prompt"] == SINGLE_EYE_EXPRESSION_READ:
            checks.append(len(options["images"]))
            expression = {
                "lid": "half_lidded",
                "iris": "dark brown",
                "gaze": "The visible pupil looks toward the lens",
                "eye_makeup": "Black eyeliner ends in a long upward wing",
                "lip_line": "The visible mouth corner curls upward",
                "mouth": "The upper teeth show, with the jaw only slightly open",
                "lip_finish": "Opaque dark lipstick has a satin finish",
            } if edge == "right" else None
            return ModelAnswer(json.dumps(expression), CONFIG["model"])
        if options["system_prompt"] == SINGLE_EYE_FACE_LIGHT_READ:
            checks.append(len(options["images"]))
            light = {
                "lit_area": "Soft blue light covers the visible cheek and nose",
                "shadow_area": "A muted violet shadow sits under the jaw",
                "transition": "The light fades gradually into the shade below the cheek",
            } if light_mode != "none" else {}
            return ModelAnswer(json.dumps(light), CONFIG["model"])
        assert COMPACT_REFERENCE_READ in options["system_prompt"]
        return ModelAnswer(json.dumps({
            "subject": "a smiling person", "crop": "close-up", "composition": "A centered portrait.",
            "source_medium": None, "medium_evidence": None, "pose": "Smiling.", "lighting": None,
            "elements": [{"id": "person", "kind": "person", "appearance": "Smiling.", "material": None}],
            "overlaps": [], "portrait": {"left_eye": {"state": "open"}, "right_eye": {"state": "open"}},
            "compact_reference": {
                "eye_centers": [300, 240, 450, 700],
                "higher_eye": "frame-left",
                "observations": {
                    "subject": "a smiling person",
                    "viewpoint": "at eye level",
                    "framing": "The whole face is centered in the frame",
                    "orientation": "The head is tilted to the right",
                    "moment": "The subject is smiling broadly. One hand rests on the collar.",
                    "features": [
                        {"appearance": "glossy lipstick", "placement": "on the lips"},
                        {"appearance": "a silver ring", "placement": "on one finger"},
                    ],
                    "ambient_light": "The background remains in soft daylight",
                    "light_accents": [{"appearance": "a white reflection", "placement": "on the collar"}],
                },
            },
        }), CONFIG["model"])

    stub_scanner_generate(generate)
    text, _, metadata = FiLOpticScanner.execute(
        config=CONFIG, image=torch.zeros(1, 24, 24, 3), scene_map="read:v3:cloud",
        creative_freedom="Exact", **OPTIONS,
    ).result
    assert f"The face is cropped by the {edge} edge of the frame, which cuts through the nose and mouth." in text
    expected_lid = "half-lidded" if edge == "right" else state
    assert f"Only one eye is visible, and it is {expected_lid}." in text
    assert "centered" not in text and "line between the eyes" not in text
    assert "One hand rests on the collar." in text
    assert ("The subject is smiling broadly." in text) == (edge == "left")
    assert ("glossy lipstick" in text) == (edge == "left")
    assert "a silver ring on one finger" in text
    if edge == "right":
        assert "Black eyeliner ends in a long upward wing." in text
        assert "The visible iris is dark brown." in text
        assert "The visible pupil looks toward the lens." in text
        assert "The visible mouth corner hooks sharply up into the cheek." in text
        if light_mode == "detail":
            assert ("The background remains in soft daylight. Local light includes a white reflection on the collar. "
                    "Soft blue light covers the visible cheek and nose. "
                    "A muted violet shadow sits under the jaw. "
                    "The light fades gradually into the shade below the cheek.") in text
        else:
            assert "A muted violet shadow sits under the jaw." not in text
        assert "The background remains in soft daylight." in text
        assert "with the jaw only slightly open." in text
        assert "Opaque dark lipstick has a satin finish." in text
        assert "The space above the eye takes up about one-sixth of the frame." in text
        assert "The eye sits about two-thirds of the way across from the left edge." in text
        assert "The smile sits about one-third of the way down the frame." in text
        assert "The forehead and a sweep of hair remain above the brow." in text
        assert "A pale wall is visible to the left of the hair." in text
        assert text.startswith("A live-action head-and-shoulders portrait of a smiling person.")
        assert "The visible face fills roughly the upper right quarter of the picture." in text
        assert "From the chin near mid-height, the picture continues down the neck to the visible shoulder." in text
        assert text.index("The camera sees a nearly frontal view") < text.index("Only one eye is visible")
        assert "Hair crosses the bare shoulder at the lower left edge." in text
        assert "The face is seen slightly from below." in text
        assert "tilted to the right" not in text and "at eye level" not in text
    else:
        assert "at eye level" in text
        assert "The chin is raised slightly." not in text
    replay = FiLOpticScanner.execute(scene_map=json.dumps(metadata["scene_map"]), creative_freedom="Exact", **OPTIONS)
    assert replay.result[0] == text
    fallback = dict(metadata["scene_map"])
    fallback.pop("compact_reference")
    fallback_text = FiLOpticScanner.execute(
        scene_map=json.dumps(fallback), creative_freedom="Exact", **OPTIONS,
    ).result[0]
    assert f"The face is cropped by the {edge} edge of the frame" in fallback_text
    assert f"Only one eye is visible, and it is {expected_lid}." in fallback_text
    assert checks == ([4, 1, 2, 2, 2, 2] if edge == "right" else [4, 1, 2, 2])


def test_single_eye_angle_ignores_turn_inferred_from_the_crop():
    angle = SingleEyeAngle(turn="profile_right", cue="The crop hides the other eye.")
    assert angle.description() is None


@pytest.mark.parametrize("confirmed", [True, False])
def test_contrasting_light_is_emitted_only_when_the_crop_confirms_it(monkeypatch, confirmed):
    calls = []

    def generate(**options):
        calls.append(options)
        if options["system_prompt"] == LOCAL_LIGHT_READ:
            accent = {"appearance": "a narrow warm reflection", "placement": "on the left rim"} if confirmed else None
            return ModelAnswer(json.dumps({"accent": accent}), CONFIG["model"])
        return ModelAnswer(json.dumps({
            "subject": "a blue vase", "crop": None, "composition": "Centered.", "pose": None,
            "source_medium": None, "medium_evidence": None, "overlaps": [], "lighting": None,
            "elements": [{"id": "vase", "kind": "other", "appearance": "A blue vase", "material": None}],
            "compact_reference": {"observations": {
                "subject": "a blue vase", "framing": "The vase is centered", "features": [],
                "ambient_light": "Cool blue light fills the frame",
            }},
        }), CONFIG["model"])

    monkeypatch.setattr(node_scanner._model_client, "generate", generate)
    image = torch.zeros(1, 100, 100, 3)
    image[:, :, :, 2] = .75
    image[:, 15:25, :10] = torch.tensor([.8, .45, .2])
    text, _, _ = FiLOpticScanner.execute(
        config=CONFIG, image=image, scene_map="read:v3:cloud", creative_freedom="Exact", **OPTIONS,
    ).result
    assert [len(call["images"]) for call in calls] == [3, 2]
    assert calls[0]["images"][0] == calls[1]["images"][0]
    assert "warm patch" in calls[1]["user_prompt"]
    assert ("a narrow warm reflection on the left rim" in text) == confirmed


def test_garment_contact_read_keeps_grip_layer_and_skin_light_separate(monkeypatch):
    calls = []
    observations = {"subject": "a performer", "framing": "A waist-up view", "features": [],
                    "ambient_light": "Dim room light falls across the face", "orientation": "Her gaze meets the camera"}

    def generate(**options):
        calls.append(options)
        if options["system_prompt"] == GRIP_POSITION:
            return ModelAnswer('{"grip":[290,450],"collarbone":[380,400]}', CONFIG["model"])
        if GRIPPED_LAYER_READ in options["system_prompt"]:
            return ModelAnswer(json.dumps({
                "observations": observations,
                "contact_and_overlap": "Bright lines project across the coat and hand",
                "gripped_layer": {
                    "hand_contact": "At frame-right the thumb and fingers pinch the coat hem",
                    "layer_boundary": "The opaque coat covers the blue grid and its luminous lines end at the hem",
                    "hand_light": "The shaded knuckles stay skin-toned, with faint blue bounce on the fingertips",
                },
            }), CONFIG["model"])
        return ModelAnswer(json.dumps({
            "subject": "a performer", "crop": None, "composition": "Centered.",
            "source_medium": None, "medium_evidence": None,
            "pose": "The hand pulls the coat hem aside", "overlaps": [],
            "lighting": "A small light glows near the coat hem",
            "portrait": {"head": "The head tilts down", "left_eye": "closed", "right_eye": "closed"},
            "elements": [{"id": "coat", "kind": "garment", "appearance": "An opaque coat", "material": None}],
            "compact_reference": {"observations": observations},
        }), CONFIG["model"])

    monkeypatch.setattr(node_scanner._model_client, "generate", generate)
    image = torch.zeros(1, 960, 640, 3)
    image[0, :, 3::24, 1:] = 1
    text, _, metadata = FiLOpticScanner.execute(
        config=CONFIG, image=image, scene_map="read:v3:cloud",
        creative_freedom="Exact", **OPTIONS,
    ).result
    assert [len(call["images"]) for call in calls] == [3, 3, 2]
    assert all(call["images"][0] == calls[0]["images"][0] for call in calls)
    assert calls[0]["images"][1] != calls[1]["images"][1]
    assert "The thumb and fingers pinch the coat hem" in text
    assert "At frame-right the thumb" not in text
    assert "its luminous lines end at the hem" in text
    assert "beside the collarbone on the left side of the image" in text
    assert "A closely spaced cyan lattice of small, individually visible squares" in text
    assert "faint blue bounce on the fingertips" in text
    assert "Bright lines project across" not in text
    assert "The head tilts down. Both eyes are closed." in text
    assert "Her gaze meets the camera" not in text
    reading = metadata["scene_map"]["compact_reference"]["reading"]["gripped_layer"]
    assert reading["grip_position"]["grip"] == [290, 450]
    assert reading["grid_pitch_per_mille"] == 38


@pytest.mark.parametrize(("higher_eye", "expected_roll"), [
    ("frame-right", "The line between the eyes rises diagonally toward frame-right."),
    ("frame-left", "The line between the eyes rises diagonally toward frame-left."),
    ("level", None),
    (["left", "right"], None),
])
def test_compact_reference_carries_roll_and_contact_into_h3_prompt(higher_eye, expected_roll):
    scene = EvidenceMap(
        schema_version=3, width=500, height=1000, subject="a woman",
        crop=None, composition="The woman fills the frame.", pose=None,
        elements=[Element(id="woman", kind="person", appearance="A woman holds the hem.", material=None)],
        overlaps=[], lighting=None, source_medium=None, medium_evidence=None,
    )
    saved = StoredSceneMap(scene=scene, compact_reference=StoredCompactReference(
        observation_sha256=observation_sha(scene),
        reading=CompactReference(
            photograph="A live-action photograph of a woman from chest height",
            higher_eye=higher_eye,
            contact_and_overlap={"boundary": "At frame-left her fingers hold the hem, which partly covers a blue patch"},
            details="Her gaze meets the lens",
            lighting="Light falls across the fabric",
        ),
    ))
    text, _, metadata = FiLOpticScanner.execute(
        **OPTIONS, creative_freedom="Exact", scene_map=saved.model_dump_json(),
    ).result
    assert metadata["applied_photographic_treatments"] == ["compact_reference"]
    assert "the hem, which partly covers a blue patch. Her gaze meets the lens." in text
    if expected_roll:
        assert expected_roll in text
    else:
        assert "rises diagonally" not in text


@pytest.mark.parametrize(("initial", "mirrored_points", "confirmed"), [
    ("frame-left", [400, 300, 600, 800], "frame-right"),
    ("frame-left", [600, 300, 400, 800], None),
    ("level", [400, 300, 600, 800], "frame-right"),
])
def test_compact_portrait_checks_the_eye_line_when_initial_read_disagrees(monkeypatch, initial, mirrored_points, confirmed):
    observed_images = []
    inventory = {
        "subject": "a woman", "crop": None, "composition": "A close portrait.",
        "source_medium": None, "medium_evidence": None, "pose": None,
        "elements": [{"id": "woman", "kind": "person", "appearance": "Both eyelids are visible.", "material": None}],
        "overlaps": [], "lighting": None,
        "portrait": {"left_eye": {"state": "open"}, "right_eye": {"state": "open"}},
        "compact_reference": {
            "photograph": "A live-action photograph of a woman",
            "details": "Her gaze meets the lens", "lighting": "Soft light crosses the face",
            "higher_eye": initial,
        },
    }

    def generate(**options):
        observed_images.append(options["images"][0])
        if COMPACT_REFERENCE_READ in options["system_prompt"]:
            return ModelAnswer(json.dumps(inventory), CONFIG["model"])
        points = [600, 200, 400, 700] if len(observed_images) == 2 else mirrored_points
        return ModelAnswer(json.dumps({"spatial": {"eye_centers": points}}), CONFIG["model"])

    image = torch.zeros(1, 24, 24, 3)
    image[:, :, :12] = 1
    monkeypatch.setattr(node_scanner._model_client, "generate", generate)
    text, _, metadata = FiLOpticScanner.execute(
        config=CONFIG, image=image, scene_map="read:v3:cloud", creative_freedom="Exact", **OPTIONS,
    ).result
    assert len(observed_images) == 3
    assert observed_images[0] == observed_images[1] != observed_images[2]
    assert metadata["scene_map"]["compact_reference"]["reading"].get("higher_eye") == confirmed
    assert ("rises diagonally toward frame-right" in text) == bool(confirmed)
    assert "rises diagonally toward frame-left" not in text


def test_structured_portrait_keeps_landmark_coordinates_when_both_eyes_are_visible(monkeypatch):
    calls = []

    def generate(**options):
        calls.append(options)
        if options["system_prompt"] == SINGLE_EYE_CROP_READ:
            return ModelAnswer('{"crop":null}', CONFIG["model"])
        assert COMPACT_REFERENCE_READ in options["system_prompt"]
        return ModelAnswer(json.dumps({
            "subject": "a woman", "crop": None, "composition": "A close portrait.",
            "source_medium": None, "medium_evidence": None, "pose": None, "overlaps": [],
            "elements": [{"id": "woman", "kind": "person", "appearance": "Both eyes are visible", "material": None}],
            "lighting": None, "portrait": {"left_eye": {"state": "open"}, "right_eye": {"state": "open"}},
            "compact_reference": {
                "eye_centers": [550, 250, 400, 750], "higher_eye": "level",
                "observations": {"subject": "a woman", "framing": "Her face fills the frame", "features": [],
                                 "ambient_light": "Soft light crosses the face"},
            },
        }), CONFIG["model"])

    monkeypatch.setattr(node_scanner._model_client, "generate", generate)
    text, _, metadata = FiLOpticScanner.execute(
        config=CONFIG, image=torch.zeros(1, 24, 24, 3), scene_map="read:v3:cloud",
        creative_freedom="Exact", **OPTIONS,
    ).result
    assert len(calls) == 2
    assert "places the eye on the viewer's right higher than the one on the left" in text
    assert metadata["applied_photographic_treatments"] == ["compact_reference"]


@pytest.mark.parametrize("agrees", [True, False])
def test_gemini_raw_realism_resolves_stance_sides_in_image_coordinates(monkeypatch, agrees):
    observed = {
        "subject": "a dancer", "crop": "Full-length view.", "composition": "The figure is centered.",
        "source_medium": "photograph", "medium_evidence": None,
        "pose": "One leg is raised toward frame-right. One arm is raised toward frame-left.",
        "elements": [{"id": "dancer", "kind": "person", "appearance": "She wears a matte skirt.", "material": None}],
        "overlaps": [], "lighting": "Cool light falls on the stage.",
    }
    direct = {
        "torso": "back", "support": "one_foot", "shoulders": [410, 340], "hips": [405, 500],
        "supporting_toe": [390, 870], "lifted_toe": [230, 470], "higher_hand": [530, 130], "other_hand": [310, 350],
    }
    mirror = {key: [1000 - val[0], val[1]] if isinstance(val, list) else val for key, val in direct.items()}
    if not agrees:
        mirror["lifted_toe"] = [450, 470]
    reads = []

    def generate(**options):
        if options["system_prompt"] != FRAME_STANCE_READ:
            return ModelAnswer(json.dumps(observed), CONFIG["model"])
        reads.append(options["images"][0])
        answer = direct if len(reads) == 1 else mirror
        return ModelAnswer(json.dumps([answer]), CONFIG["model"])

    frame = torch.zeros((1, 24, 24, 3))
    frame[:, :, :6, 0] = 1
    monkeypatch.setattr(node_scanner._model_client, "generate", generate)
    monkeypatch.setattr(scanner_scene_runtime, "single_hand_hint", lambda image: "")
    text, _, metadata = FiLOpticScanner.execute(config=CONFIG, image=frame, scene_map="read:pose", **OPTIONS).result
    assert len(reads) == 2 and reads[0] != reads[1]
    assert metadata["scene_map"]["source"]["transport"] == "google-generate-content"
    if agrees:
        assert "The lifted leg extends toward frame-left." in text
        assert "One arm reaches diagonally upward toward frame-right." in text
        assert "The other arm reaches outward toward frame-left." in text
        assert observed["pose"] not in text
    else:
        assert observed["pose"] in text


def test_saved_map_uses_linked_target_size_without_changing_observations(monkeypatch):
    def no_vision(**kwargs):
        pytest.fail("Changing the target size should only recompile the saved map")

    monkeypatch.setattr(node_scanner._model_client, "generate", no_vision)
    scene = SceneMap.model_validate(SCENE)
    source = SavedSceneMap(scene=scene).model_dump_json()
    options = OPTIONS | {"scene_map": source}
    original, _, original_meta = FiLOpticScanner.execute(**options).result
    wide, _, wide_meta = FiLOpticScanner.execute(**options, width=3136, height=1344).result
    tall, _, tall_meta = FiLOpticScanner.execute(**options, width=1344, height=3136).result
    assert "ultrawide horizontal 21:9 frame" in wide
    assert "vertical 9:21 frame" in tall
    assert "vertical" not in wide.split("\n\n")[0]
    assert scene.pose in wide and scene.pose in tall
    assert wide_meta["scene_map"] == tall_meta["scene_map"] == original_meta["scene_map"]
    assert wide_meta["target_size"] == {"width": 3136, "height": 1344}
    assert "target_size" not in original_meta
    assert FiLOpticScanner.execute(**options, width=3136).result[0] == original
    assert FiLOpticScanner.fingerprint_inputs(**options, width=3136, height=1344) != (
        FiLOpticScanner.fingerprint_inputs(**options, width=1344, height=3136)
    )


def test_exact_text_from_reference_layout_locks_anchors_until_inventory_is_edited():
    scene = EvidenceMap(
        schema_version=3, width=1000, height=1000, subject="a woman in profile",
        crop="A close portrait.", composition="The woman is at frame-left.",
        pose=None, elements=[Element(id="woman", kind="person", appearance="A woman facing left.", material=None)],
        overlaps=[], lighting="Even light fills the frame.",
        source_medium="digital illustration", medium_evidence="Flat color fills.",
    )
    layout = ReferenceLayout.model_validate({
        "framing": "Eye-level portrait from the shoulders up.",
        "subjects": [{"id": "woman", "name": "the woman", "box": [400, 120, 1000, 1000],
                      "geometry": "She gazes past the left edge with one visible eye.",
                      "appearance": "The ear shows through swept-back black hair.",
                      "axis": {"first": {"name": "the visible ear", "x": 750, "y": 430},
                               "second": {"name": "the tip of her nose", "x": 480, "y": 480}}}],
        "setting": "The street lights fall out of focus behind her.",
        "ambient": "Cool blue shade remains under the chin.",
        "edges": [{"first": {"name": "the visible ear", "x": 740, "y": 452},
                   "second": {"name": "the corner of the mouth", "x": 520, "y": 580},
                   "lit_side": "above", "edge": "hard"}],
    })
    saved = StoredSceneMap(scene=scene, reference_layout=StoredReferenceLayout(
        observation_sha256=observation_sha(scene), layout=layout,
    ))
    text, _, meta = FiLOpticScanner.execute(**OPTIONS, creative_freedom="Exact", scene_map=saved.model_dump_json()).result
    assert "reference_layout" in meta["applied_photographic_treatments"]
    assert "The woman is at frame-right" in text
    assert "The tip of her nose sits to the left of the visible ear" in text
    assert "rises diagonally from the corner of the mouth on the left toward the visible ear on the right" in text
    assert "with the brighter area above it" in text
    assert "The woman is at frame-left" not in text
    assert "Even light fills the frame" not in text
    assert meta["text_sha256"] == sha256(text.encode()).hexdigest()

    saved.compact_reference = StoredCompactReference(
        observation_sha256=observation_sha(scene),
        reading=CompactReference(
            photograph="An eye-level shoulder-up photograph of a woman in left profile",
            details="Her visible eye looks off frame. Swept-back black hair exposes her ear",
            lighting="Cool blue shade under her chin and soft street lights behind her",
            edges=layout.edges,
        ),
    )
    compact, _, compact_meta = FiLOpticScanner.execute(**OPTIONS, creative_freedom="Exact",
                                                      scene_map=saved.model_dump_json()).result
    assert compact.startswith("An eye-level shoulder-up photograph of a woman in left profile.")
    assert "Swept-back black hair exposes her ear." in compact
    assert "Cool blue shade under her chin and soft street lights behind her." in compact
    assert "rises diagonally from the corner of the mouth" in compact
    assert "sits to the left" not in compact
    assert "\n" not in compact
    assert compact_meta["applied_photographic_treatments"] == ["compact_reference"]
    assert compact_meta["text_sha256"] == sha256(compact.encode()).hexdigest()

    saved.scene.composition = "The woman is in the center."
    edited, _, edited_meta = FiLOpticScanner.execute(**OPTIONS, creative_freedom="Exact",
                                                    scene_map=saved.model_dump_json()).result
    assert "reference_layout" not in edited_meta["applied_photographic_treatments"]
    assert "compact_reference" not in edited_meta["applied_photographic_treatments"]
    assert "The woman is in the center" in edited
    assert "rises diagonally" not in edited


def test_reference_light_slope_is_corrected_by_a_continuous_local_boundary():
    edge = LightEdge.model_validate({
        "first": {"name": "the nearer edge", "x": 260, "y": 380},
        "second": {"name": "the farther edge", "x": 710, "y": 470},
        "lit_side": "above", "edge": "hard",
    })
    layout = ReferenceLayout.model_validate({
        "framing": "A close frontal view.", "setting": "A blurred street.",
        "ambient": "Cool shadows.", "edges": [edge],
        "subjects": [{"id": "face", "name": "the face", "box": [110, 130, 860, 900],
                      "geometry": "The gaze is steady.", "appearance": "Soft highlights on natural skin."}],
    })
    x, y = np.meshgrid(np.arange(400) / 400, np.arange(300) / 300)
    rgb = np.repeat(np.where(y > .57 - .3 * x, 170, 50)[..., None], 3, axis=-1).astype(np.uint8)
    measure_light_edges(layout, np.full_like(rgb, 100))
    assert not edge.measured
    measure_light_edges(layout, rgb)
    assert edge.measured and abs(edge.first.y - 492) < 16 and abs(edge.second.y - 357) < 16
    assert edge.lit_side == "below"
    layout.edges.append(LightEdge.model_validate({
        "first": {"name": "an alternative reading", "x": 680, "y": 365},
        "second": {"name": "the other end", "x": 715, "y": 460},
        "lit_side": "above", "edge": "hard",
    }))
    lighting = reference_fragments(layout, 400, 300)[-1]
    assert "rises diagonally from left to right" in lighting[-1]["text"]
    assert "brighter area below it" in lighting[-1]["text"]
    assert len(lighting) == 2

    # A horizontal edge with brightness to its left cannot describe one side of that line.
    horizontal = LightEdge.model_validate({
        "first": {"name": "the nose bridge", "x": 470, "y": 450},
        "second": {"name": "the cheekbone", "x": 650, "y": 450},
        "lit_side": "left", "edge": "hard",
    })
    layout.edges = [horizontal]
    assert reference_fragments(layout, 736, 1314)[-1] == [{"field": "lighting", "text": "Cool shadows."}]
    horizontal.lit_side = "above"
    assert "runs nearly horizontally" in reference_fragments(layout, 736, 1314)[-1][-1]["text"]


def test_saved_map_assembles_without_vision_and_preserves_the_full_tail(monkeypatch):
    def no_vision(**kwargs):
        pytest.fail("Saved map called vision")

    monkeypatch.setattr(node_scanner._model_client, "generate", no_vision)
    scene = SceneMap.model_validate({
        **SCENE,
        "details": [
            *SCENE["details"],
            *[{"id": f"detail_{i}", "observed": f"Visible mark {i} shades the surface along the lower edge."}
              for i in range(26)],
        ],
    })
    saved = SavedSceneMap(scene=scene)
    original = saved.model_dump_json()
    text, _, meta = FiLOpticScanner.execute(scene_map=original, **OPTIONS).result
    reloaded = json.dumps(json.loads(original), indent=2, sort_keys=True)
    first_paragraph, details, last_paragraph = text.split("\n\n")
    assert len(text.split()) > 200
    assert last_paragraph == SCENE["lighting"]
    assert meta["text_sha256"] == sha256(text.encode()).hexdigest()
    assert FiLOpticScanner.execute(scene_map=reloaded, **OPTIONS).result[0] == text
    scene.details[0].surface = "The dark color follows the continuous skin and its creases."
    changed = saved.model_dump_json()
    corrected = FiLOpticScanner.execute(scene_map=changed, **OPTIONS).result[0]
    assert corrected == "\n\n".join([
        first_paragraph,
        details.replace(
            "Dark blue bands cross the fingers.",
            "Dark blue bands cross the fingers. The dark color follows the continuous skin and its creases.",
        ),
        last_paragraph,
    ])
    assert FiLOpticScanner.fingerprint_inputs(scene_map=original, **OPTIONS) != FiLOpticScanner.fingerprint_inputs(
        scene_map=changed, **OPTIONS,
    )


@pytest.mark.parametrize(("extra_element_name", "focus"), [
    (False, "None"), (True, "None"), (False, "Emotion & Motion"),
])
@pytest.mark.parametrize("with_photographic", [False, True])
def test_read_binds_saved_map_to_image_and_replays_without_vision(monkeypatch, extra_element_name, focus, with_photographic):
    frame = torch.zeros((1, 16, 16, 3))
    calls = []
    options = OPTIONS | {"agent_focus": focus}
    observed = {
        "subject": SCENE["subject"],
        "crop": SCENE["framing"],
        "composition": "Close to the center of the frame.",
        "source_medium": None,
        "medium_evidence": None,
        "pose": SCENE["pose"],
        "elements": [{
            "id": "implant", "kind": "hardware", "appearance": SCENE["details"][1]["observed"], "material": None,
        }],
        "overlaps": [
            {"front": "implant", "behind": "missing", "boundary": "A sleeve covers the far rim."},
            {"front": "implant", "behind": "implant", "boundary": None,
             "parts": {"front": "near plate", "behind": "rear plate"}},
        ],
        "lighting": SCENE["lighting"],
        "skin_hardware": {
            "relation": "skin_recess",
            "cue": "The exposed skin folds inward and partly covers the metal rim",
            "edge": "Two edges of skin run down the neck",
            "overlay": "The skin edges overlap the metal rim",
            "recess": "Two tubes flank the metal inside the channel",
            "attachments": "A red button sits on the lowest metal block",
        },
    }
    if extra_element_name:
        observed["elements"][0]["name"] = "Decorative label from Gemini"
    photographic_sentence = "Cool reflections trace the machined edge of the implant."
    if with_photographic:
        observed["subject"] = f'A close-up illustration of {SCENE["subject"]}'
        observed["source_medium"] = "Digital illustration"
        observed["photographic"] = {
            "capture": {"cue": "A fabric cuff meets the hard metal.", "rendering": "A practical metal appliance catches the light."},
            "surfaces": [
                {"id": "implant", "cue": "The rim has a cool highlight.", "rendering": photographic_sentence},
                {"id": "missing", "cue": "Unlinked highlight.", "rendering": "A new silver part sits by the rim."},
            ],
        }

    def read(**kwargs):
        calls.append(kwargs)
        if kwargs["system_prompt"] == scanner_scene_runtime.MATERIAL_LIGHT_REVIEW:
            return ModelAnswer('{"edits":{}}', CONFIG["model"])
        if len(calls) == 2:
            raise InferenceError("No second observation")
        return ModelAnswer(json.dumps(observed), CONFIG["model"])

    monkeypatch.setattr(node_scanner._model_client, "generate", read)
    hand_hint = "The index finger points toward frame-right."
    monkeypatch.setattr(scanner_scene_runtime, "single_hand_hint", lambda image: hand_hint)
    output = FiLOpticScanner.execute(config=CONFIG, image=frame, scene_map="read:1", **options)
    metadata = output.result[2]
    assert metadata["vision_read"]
    expected_calls = 5 if with_photographic else 3
    assert calls[-1]["images"] == calls[0]["images"][:1]
    assert metadata["scene_review_status"] in {"invalid", "unavailable"}
    assert len(calls) == expected_calls
    assert calls[0]["response_format"] == "json"
    assert calls[0]["single_attempt"]
    assert calls[0]["transport_retries"] == 2 and calls[0]["retry_rate_limits"] is False
    assert 'Add "skin_hardware"' in calls[0]["system_prompt"]
    assert 'Add a top-level "photographic"' in calls[0]["system_prompt"]
    assert "Count the extended fingers" in calls[0]["system_prompt"]
    assert hand_hint in calls[0]["system_prompt"]
    assert ("FOCUS OVERLAY" in calls[0]["system_prompt"]) == (focus == "Emotion & Motion")
    assert metadata["scene_map"]["scene"]["schema_version"] == 3
    assert calls[0]["images"][0]
    assert metadata["scene_map"]["source"]["transport"] == "google-generate-content"
    assert metadata["scene_map"]["scene"]["elements"] == [{
        "id": "implant", "kind": "hardware", "appearance": SCENE["details"][1]["observed"], "material": None,
    }]
    assert json.loads(metadata["vision_raw"]) == observed
    assert metadata["scene_map"]["scene"]["overlaps"] == observed["overlaps"][1:]
    saved = json.dumps(metadata["scene_map"])
    text = output.result[0]
    if with_photographic:
        assert metadata["applied_photographic_treatments"] == ["frame+subject", "elements.implant.appearance"]
        assert len(metadata["scene_map"]["photographic_treatments"]) == 2
        assert text.startswith(f'A square live-action photograph of {SCENE["subject"]}.')
        assert f'{SCENE["details"][1]["observed"]} {photographic_sentence}' in text
        baseline = {k: v for k, v in metadata["scene_map"].items() if k != "photographic_treatments"}
        baseline_text = FiLOpticScanner.execute(scene_map=json.dumps(baseline), **options).result[0]
        assert baseline_text == (
            text.replace("live-action photograph of ", "photograph of a close-up illustration of ", 1)
            .replace("A practical metal appliance catches the light. ", "")
            .replace(" " + photographic_sentence, "")
        )
        plain = FiLOpticScanner.execute(scene_map=saved, **(options | {"agent": "None"})).result[0]
        assert photographic_sentence not in plain
        baseline["scene"]["elements"][0]["appearance"] = "Two matte brass plates meet at a seam."
        baseline["photographic_treatments"] = metadata["scene_map"]["photographic_treatments"]
        edited = FiLOpticScanner.execute(scene_map=json.dumps(baseline), **options).result[0]
        assert photographic_sentence not in edited
        baseline["photographic_treatments"]["frame+subject"]["rendering"] = "A clean digital artwork with sharp textures."
        conflicting_photo = FiLOpticScanner.execute(scene_map=json.dumps(baseline), **options).result[0]
        assert conflicting_photo.startswith(f'A square live-action photograph of {SCENE["subject"]}.')
        assert "digital artwork" not in conflicting_photo
    saved_contact = metadata["scene_map"]["scene"]["skin_hardware"]
    assert set(saved_contact) == {"edge", "overlay", "recess", "attachments"}
    offsets = [text.index(sentence) for sentence in saved_contact.values()]
    assert offsets == sorted(offsets)
    assert FiLOpticScanner.execute(scene_map=saved, image=frame, **options).result[0] == output.result[0]
    assert len(calls) == expected_calls
    if extra_element_name:
        invalid_saved = json.loads(saved)
        invalid_saved["scene"]["elements"][0]["name"] = "Decorative label from Gemini"
        with pytest.raises(ValueError, match=r"elements\.0\.name"):
            FiLOpticScanner.execute(scene_map=json.dumps(invalid_saved), image=frame, **options)
    with pytest.raises(ValueError, match="belongs to another image"):
        FiLOpticScanner.execute(scene_map=saved, image=torch.ones_like(frame), **options)


@pytest.mark.parametrize(("review_succeeds", "crop_fails", "eyes_readable"), [
    (True, False, False), (False, False, False), (True, True, False), (True, False, True),
])
def test_gemini_raw_realism_compiles_physical_reconstruction_without_losing_scene(
    monkeypatch, review_succeeds, crop_fails, eyes_readable,
):
    eye = {"state": "open", "iris": "blue"} if eyes_readable else {"state": "closed"}
    observed = {
        "subject": "a person in dark makeup", "crop": "Tight close-up.", "composition": "Centered.",
        "source_medium": "Digital illustration", "medium_evidence": "Solid color fills and clean ink outlines.",
        "pose": "One finger rests against the lips.", "overlaps": [], "lighting": "Soft frontal light.",
        "elements": [
            {"id": "makeup", "kind": "other", "appearance": "The makeup has matte cracks.", "material": None},
            {"id": "black_hair", "kind": "other", "appearance": "Black bangs rest across the forehead.", "material": None},
        ],
        "portrait": {"left_eye": eye, "right_eye": eye},
        "face_box": [200, 150, 800, 550],
        "skin_hardware": {"edge": "An appliance meets the skin at the nose bridge."},
        "photographic": {"capture": {"cue": "Outlined face.", "rendering": "A detailed digital portrait."}},
    }
    calls = []

    def read(**kwargs):
        calls.append(kwargs)
        system_prompt = kwargs["system_prompt"]
        if system_prompt == SINGLE_EYE_CROP_READ:
            return ModelAnswer('{"crop":null}', CONFIG["model"])
        if kwargs["single_attempt"]:
            return ModelAnswer(json.dumps(observed), CONFIG["model"])
        if system_prompt == scanner_scene_runtime.MATERIAL_LIGHT_REVIEW:
            return ModelAnswer('{"edits":{}}', CONFIG["model"])
        if system_prompt == scanner_scene_runtime.PORTRAIT_REVIEW:
            if not review_succeeds:
                raise InferenceError("Unavailable")
            return ModelAnswer("{}", CONFIG["model"])
        if kwargs["system_prompt"] == VIEWPOINT_READ:
            return ModelAnswer(json.dumps({
                "face_angle": "from above", "chin_tilt": "downward",
                "cue": "The top of the nose and the forehead are visible.",
            }), CONFIG["model"])
        if kwargs["system_prompt"] == SLEEVE_CONTACT:
            return ModelAnswer('{"wrist_cover":"bare"}', CONFIG["model"])
        if kwargs["system_prompt"] == PAIRED_COVERAGE:
            return ModelAnswer('{"pair":null}', CONFIG["model"])
        if kwargs["system_prompt"] == PRACTICAL_CONSTRUCTION:
            if crop_fails:
                raise InferenceError("Unavailable")
            return ModelAnswer(json.dumps({"subject": None, "boundaries": [
                {"id": "cap", "cue": "The cloth crosses the forehead.",
                 "appearance": "The cap covers the hairline, with a narrow strip of bare forehead below."},
                {"id": "invented", "cue": "The cloth crosses the shoulder.",
                 "appearance": "A second cape covers the shoulder."},
            ]}), CONFIG["model"])
        if kwargs["system_prompt"] == SURFACE_RESPONSE:
            if crop_fails:
                raise InferenceError("Unavailable")
            return ModelAnswer(json.dumps({"surfaces": [
                {"id": "cap", "cue": "Soft streaks on the raised cloth.",
                 "appearance": "The cloth brim catches one soft highlight.", "sheen": "matte"},
                {"id": "makeup", "cue": "The same wording returned by Gemini.",
                 "appearance": "Matte powder settles into cheek creases", "sheen": "matte"},
                {"id": "invented", "cue": "Thin lines of light.",
                 "appearance": "The hidden object has a polished finish.", "sheen": "mirror"},
            ]}), CONFIG["model"])
        if kwargs["system_prompt"] == FACE_EXPRESSION:
            return ModelAnswer(json.dumps({
                "left_lid": "half_lidded", "right_lid": "half_lidded", "iris_color": "blue",
                "gaze": "lens", "lips": "slightly_parted",
            }), CONFIG["model"])
        if kwargs["system_prompt"] == PHOTO_LAYOUT:
            return ModelAnswer(json.dumps({
                "lighting": "Side light fades across the cheeks.",
                "background": {"cue": "Soft grey shapes behind the head.", "appearance": "A grey wall falls out of focus."},
                "placements": [
                    {"id": "makeup", "cue": "A pomade edge below the brow.", "appearance": "Powder is concentrated at frame-right."},
                    {"id": "cap", "cue": "A cloth rim.", "appearance": "The cap extends toward frame-right."},
                    {"id": "invented", "cue": "A vague outline.", "appearance": "There is an extra object."},
                ],
            }), CONFIG["model"])
        if kwargs["system_prompt"] == GESTURE_TRACE:
            if crop_fails:
                return ModelAnswer("null", CONFIG["model"])
            mirrored = kwargs["images"] != calls[0]["images"][:1]
            return ModelAnswer(json.dumps({
                "part": "index_fingertip", "relation": "touch",
                "segment": [[810, 700], [625, 540]] if mirrored else [[190, 700], [375, 540]],
                "landmark": "right_mouth_corner" if mirrored else "left_mouth_corner",
                "hand_side": "right" if mirrored else "left", "other_fingers": "curled_below",
            }), CONFIG["model"])
        if system_prompt == FACE_SKIN:
            return ModelAnswer(json.dumps({
                "visible_skin": None if crop_fails else {
                    "areas": ["forehead"], "cue": "Bare forehead under the cap rim.",
                    "appearance": "The exposed forehead has fine tonal variation.",
                },
            }), CONFIG["model"])
        if system_prompt == FACE_SURFACE_DETAIL:
            if crop_fails:
                raise InferenceError("Unavailable")
            return ModelAnswer(json.dumps({
                "eye_rims": "Burgundy paint traces the eye rims below the hair.",
                "jawline": "An extra observation from the provider.",
                "nose": "The black appliance covers the bridge and tip of the nose.",
                "mouth": "The lips are dark and matte.",
                "action": "An invalid crop-based change to the full-frame pose.",
            }), CONFIG["model"])
        if system_prompt == REFERENCE_LAYOUT_READ:
            return ModelAnswer('{}', CONFIG["model"])
        if system_prompt != PHYSICAL_RECONSTRUCTION:
            pytest.fail(f"Unexpected Gemini pass: {system_prompt.splitlines()[0]}")
        if not review_succeeds:
            raise InferenceError("Unavailable")
        return ModelAnswer(json.dumps({
            "subject": "a performer with dark stage makeup",
            "framing": "The face is centered in a tight close-up.",
            "face": {
                "turn": "The head points slightly toward frame-left.", "tilt": "The chin is lowered.",
            },
            "action": "A finger enters from frame-left.",
            "overlap": "The fingertip covers the corner of the lips.",
            "surfaces": [{
                "id": "makeup", "cue": "Cracks run across the cheeks.",
                "appearance": "Matte powder settles into cheek creases.",
            }, {
                "id": "forehead", "cue": "Bare skin across the exposed forehead.",
                "appearance": "Pale, flawless skin with faint freckles.",
            }, {
                "id": "cap", "cue": "The curved fabric brim.", "appearance": "A navy cap has a folded rim.",
            }],
            "lighting": "Soft light fades from the cheek into the background.",
        }), CONFIG["model"])

    monkeypatch.setattr(node_scanner._model_client, "generate", read)
    image = torch.zeros((1, 400, 240, 3))
    image[:, :, :90, :] = .15
    prompt, _, meta = FiLOpticScanner.execute(
        config=CONFIG, image=image, scene_map="read:1", **OPTIONS,
    ).result
    expected_stages = ["inventory", SINGLE_EYE_CROP_READ, PHYSICAL_RECONSTRUCTION]
    if review_succeeds:
        expected_stages.extend([FACE_SURFACE_DETAIL, FACE_SKIN, GESTURE_TRACE])
        if not crop_fails:
            expected_stages.append(GESTURE_TRACE)
        expected_stages.append(PHOTO_LAYOUT)
        if eyes_readable:
            expected_stages.append(FACE_EXPRESSION)
        expected_stages.extend([SURFACE_RESPONSE, PRACTICAL_CONSTRUCTION])
        if not crop_fails:
            expected_stages.append(PAIRED_COVERAGE)
        if eyes_readable:
            expected_stages.extend([VIEWPOINT_READ, VIEWPOINT_READ])
        if not crop_fails:
            expected_stages.append(SLEEVE_CONTACT)
    expected_stages.extend([scanner_scene_runtime.PORTRAIT_REVIEW, scanner_scene_runtime.MATERIAL_LIGHT_REVIEW,
                            REFERENCE_LAYOUT_READ])
    assert ["inventory", *(call["system_prompt"] for call in calls[1:])] == expected_stages

    def stage_requests(system_prompt):
        return [call for call in calls if call["system_prompt"] == system_prompt]

    full_frame = calls[0]["images"][:1]
    assert stage_requests(scanner_scene_runtime.PORTRAIT_REVIEW)[0]["images"] == full_frame
    assert stage_requests(scanner_scene_runtime.MATERIAL_LIGHT_REVIEW)[0]["images"] == full_frame
    reconstruction_call, = stage_requests(PHYSICAL_RECONSTRUCTION)
    assert reconstruction_call["images"] == full_frame
    if review_succeeds:
        detail_call, = stage_requests(FACE_SURFACE_DETAIL)
        assert len(detail_call["images"]) == 1
        assert detail_call["images"] != full_frame
        gestures = stage_requests(GESTURE_TRACE)
        assert gestures[0]["images"] == full_frame
        if not crop_fails:
            assert gestures[1]["images"] != full_frame
            sleeve_call, = stage_requests(SLEEVE_CONTACT)
            assert sleeve_call["images"] == full_frame
        layout_call, = stage_requests(PHOTO_LAYOUT)
        assert layout_call["images"] == full_frame
        assert [item["id"] for item in json.loads(layout_call["user_prompt"])["surfaces"]] == ["cap"]
        if eyes_readable:
            viewpoint, mirrored_viewpoint = stage_requests(VIEWPOINT_READ)
            assert viewpoint["images"] == full_frame
            assert mirrored_viewpoint["images"] != full_frame
            expression_call, = stage_requests(FACE_EXPRESSION)
            assert expression_call["images"][:1] == detail_call["images"]
            assert len(expression_call["images"]) == 2 and expression_call["images"][0] != expression_call["images"][1]
        construction_call, = stage_requests(PRACTICAL_CONSTRUCTION)
        assert construction_call["images"] == full_frame
        if not crop_fails:
            coverage_call, = stage_requests(PAIRED_COVERAGE)
            assert "cap: frame-right" in coverage_call["user_prompt"]
    assert json.loads(reconstruction_call["user_prompt"])["visible_outlines"] == [
        "The makeup has matte cracks.", "Black bangs rest across the forehead."
    ]
    expected_subject = "a performer with dark stage makeup" if review_succeeds else "a person in dark makeup"
    assert prompt.startswith(f"A vertical live-action photograph of {expected_subject}.")
    assert "digital portrait" not in prompt
    assert ("Matte powder settles into cheek creases." in prompt) == review_succeeds
    assert ("fine pores and slight natural variation in tone" in prompt) == review_succeeds
    assert ("The exposed forehead has fine tonal variation." in prompt) == (review_succeeds and not crop_fails)
    assert meta["scene_map"]["scene"]["pose"] == observed["pose"]
    assert json.loads(meta["vision_raw"]) == observed
    saved = meta["scene_map"]
    assert bool(saved.get("physical_reconstruction")) == review_succeeds
    assert FiLOpticScanner.execute(scene_map=json.dumps(saved), **OPTIONS).result[0] == prompt
    if review_succeeds:
        assert bool(saved["physical_reconstruction"].get("detail_view_sha256")) != crop_fails
        assert "One finger rests against the lips." not in prompt
        assert "The chin is lowered." in prompt
        if eyes_readable:
            assert saved["scene"]["viewpoint"] == "from above"
            assert "The face is seen from a slightly high viewpoint." in prompt
            assert "Both eyes are half-lidded. The visible irises are blue." in prompt
            assert "The eyes look toward the camera." in prompt
            assert "The lips are slightly parted." in prompt
        else:
            assert "The eyelid at frame-left is closed." in prompt
            assert "The eyelid at frame-right is closed." in prompt
        assert "Black bangs rest across the forehead." in prompt
        assert ("Burgundy paint traces the eye rims below the hair." in prompt) != crop_fails
        assert ("The black appliance covers the bridge and tip of the nose." in prompt) != crop_fails
        assert ("The lips are dark and matte." in prompt) != crop_fails
        assert "A finger enters from frame-left." in prompt
        assert ("The fingertip touches the frame-left corner of the mouth." in prompt) != crop_fails
        assert ("The fingertip covers the corner of the lips." in prompt) == crop_fails
        assert "Side light fades across the cheeks. A grey wall falls out of focus." in prompt
        assert "Soft light fades from the cheek into the background." not in prompt
        assert "The cap extends toward frame-right." in prompt
        assert ("The cloth brim catches one soft highlight." in prompt) != crop_fails
        assert "The hidden object has a polished finish." not in prompt
        assert prompt.count("Matte powder settles into cheek creases.") == 1
        assert ("The cap covers the hairline" in prompt) != crop_fails
        assert "A second cape covers the shoulder." not in prompt
        assert "Powder is concentrated at frame-right." not in prompt
        assert "There is an extra object." not in prompt
        assert saved["physical_reconstruction"]["photo_layout"]["background"]["cue"] == "Soft grey shapes behind the head."
        assert "An invalid crop-based change" not in prompt
        assert "An extra observation from the provider." not in prompt
        assert meta["applied_photographic_treatments"] == ["physical_reconstruction"]
        plain = FiLOpticScanner.execute(scene_map=json.dumps(saved), **(OPTIONS | {"agent": "None"})).result[0]
        assert "Matte powder settles into cheek creases." not in plain
        saved["scene"]["pose"] = "One finger rests beneath the chin."
        edited = FiLOpticScanner.execute(scene_map=json.dumps(saved), **OPTIONS).result[0]
        assert "One finger rests beneath the chin." in edited
        assert "Matte powder settles into cheek creases." not in edited


@pytest.mark.parametrize("agree_on_angle", [True, False])
def test_fingertip_posture_uses_both_views_even_when_endpoints_are_reversed(agree_on_angle):
    direct = GestureTrace(
        part="index_fingertip", relation="touch", landmark="lower_lip",
        segment=[[730, 520], [790, 660]], hand_side="right",
    )
    mirrored = GestureTrace(
        part="index_fingertip", relation="touch", landmark="lower_lip",
        segment=[[240, 508], [206, 560]] if agree_on_angle else [[235, 537], [135, 570]], hand_side="left",
    )
    trace = agree_gesture(direct, mirrored, frame_size=(736, 1308))
    assert trace is not None
    assert ("holds one index finger nearly vertical" in describe_gesture(trace, 736, 1308)) == agree_on_angle
    assert "nearly_vertical" not in agree_gesture(direct, mirrored).model_dump()


def test_hair_framing_requires_a_matching_crop_and_replaces_the_old_hair_contour():
    elements = [Element(id="dark_hair", kind="other", appearance="Dark shoulder-length hair with bangs.", material=None)]
    scene = EvidenceMap(
        schema_version=3, width=736, height=1308, subject="a woman", crop=None, composition="Central.",
        source_medium=None, medium_evidence=None, pose=None, elements=elements, overlaps=[], lighting=None,
    )
    reading = PhysicalReading(
        subject="a woman", framing="A close-up.", lighting="Side light.",
        surfaces=[PhysicalSurface(id="hair", cue="Dark strands.", appearance="Dark shoulder-length hair.")],
    )
    whole = HairFramingRead(
        id="dark_hair", fringe="at_brows",
        appearance="Dark hair ends near the jaw. An uneven fringe falls to the eyebrows.",
    )
    assert confirmed_hair_framing(whole, FaceSurfaceDetail(fringe="over_brows"), scene) is None
    assert confirmed_hair_framing(whole, FaceSurfaceDetail(nose="Bare skin.", fringe="unknown"), scene) is None
    assert confirmed_hair_framing(whole.model_copy(update={"id": "hat"}), FaceSurfaceDetail(fringe="at_brows"), scene) is None
    covered = whole.model_copy(update={"appearance": "An uneven fringe reaches the brows and hides both eyes."})
    assert confirmed_hair_framing(covered, FaceSurfaceDetail(fringe="at_brows"), scene) is None
    hair_without_fringe = elements[0].model_copy(update={"appearance": "Dark shoulder-length hair."})
    assert confirmed_hair_framing(whole, FaceSurfaceDetail(fringe="at_brows"), scene.model_copy(
        update={"elements": [hair_without_fringe]},
    )) is None
    framing = confirmed_hair_framing(whole, FaceSurfaceDetail(fringe="at_brows"), scene)
    prompt, _ = compile_physical(reading, width=736, height=1308, visible_hair=elements[0].appearance, hair_framing=framing)
    assert prompt.count(whole.appearance) == 1
    assert "shoulder-length" not in prompt


def test_expression_does_not_invent_gaze_for_shut_or_opaque_eyes():
    expression = FaceExpression(left_lid="open", right_lid="open", iris_color="amber", gaze="lens", lips="slightly_parted")
    constrained = visible_expression(expression, {"left": Eye(state="closed"), "right": Eye(state="covered")}, mouth_covered=True)
    assert constrained.left_lid == "closed" and constrained.right_lid == "opaque"
    assert constrained.gaze is None and constrained.iris_color is None and constrained.lips is None


def test_eye_focus_requires_agreement_and_keeps_other_subject_focus():
    prior = PhotoCue(cue="The lower hand is soft.", appearance="The shallow depth of field softens the lower hand.")
    whole = EyeFocusCue(sharper_eye="right", cue="Individual lashes are clear on the right and visibly softer on the left.")
    assert confirmed_eye_focus(whole, "left", prior) == prior
    assert confirmed_eye_focus(whole, None, prior) == prior
    assert confirmed_eye_focus(whole.model_copy(update={"cue": "Brighter makeup."}), "right", prior) == prior
    focus = confirmed_eye_focus(whole, "right", prior)
    assert focus is not None
    assert focus.appearance == ("The shallow depth of field softens the lower hand. The iris and lashes at frame-right "
                                "are sharply resolved while the eye at frame-left is slightly out of focus.")
    assert confirmed_eye_focus(whole, "right", focus) == focus
    assert "eye_focus" not in PhotoLayout(eye_focus=whole, subject_focus=focus).model_dump()
    assert "sharper_eye" not in FaceExpression(sharper_eye="right").model_dump()


def test_nose_preserves_continuous_white_paint_without_inventing_a_hard_mask():
    scene = EvidenceMap(
        schema_version=3, width=768, height=1376, subject="a performer", crop=None, composition="Centered.",
        source_medium=None, medium_evidence=None, pose=None, overlaps=[], lighting=None,
        elements=[Element(id="white_makeup", kind="other", appearance="Opaque white makeup covers the face.", material=Material(
            name="cosmetic paint on skin", cue="Matte white surface with subtle skin texture showing through.",
        ))],
    )
    reading = PhysicalReading(subject="a performer", framing="A close-up.", lighting="Soft light.", surfaces=[
        PhysicalSurface(id="white_makeup", cue="The continuous white coating covers the skin of the forehead, nose, and cheeks.",
                        appearance="The face is painted white."),
    ])
    crop = FaceSurfaceDetail(nose="A matte white porcelain or hard mask texture covers the bridge and tip, with defined nostrils.")
    repaired = reconcile_face_detail(crop, reading, scene)
    assert repaired.nose and "white face paint continues across the nose bridge and tip" in repaired.nose
    nearby = scene.model_copy(update={"skin_hardware": SkinHardware(edge="An appliance covers the nose bridge.")})
    assert reconcile_face_detail(crop, reading, nearby) == crop
    assert reconcile_face_detail(crop, reading, None) == crop
    assert reconcile_face_detail(crop.model_copy(update={"nose": "A visible ceramic nose cap overlaps the cheeks."}),
                                 reading, scene).nose == "A visible ceramic nose cap overlaps the cheeks."


def test_expression_bind_head_tilt_and_gaze_to_different_parts_of_the_face():
    reading = PhysicalReading(
        subject="a performer", framing="A tight close-up.",
        face=PhysicalFace(turn="Forward.", tilt="Slight upward tilt.", gaze="Looking upward.",
                          eye_visibility="Both eyes are wide open with blue irises."),
        surfaces=[PhysicalSurface(id="hair", cue="Dark strands.", appearance="Dark strands frame the face.")],
        lighting="Soft side light.",
    )
    expression = FaceExpression(left_lid="half_lidded", right_lid="narrowed", gaze="lens", lips="slightly_parted")
    prompt, _ = compile_physical(reading, width=640, height=960, face_expression=expression,
                                 eyes={"left": Eye(state="open", iris="blue"), "right": Eye(state="open", iris="hazel")})
    assert "The head faces forward. The chin is lifted slightly. The eyes look toward the camera." in prompt
    assert "The frame-left eye is half-lidded. The frame-right eye is narrowed." in prompt
    assert "The frame-left iris is blue. The frame-right iris is hazel." in prompt
    assert "The lips are slightly parted." in prompt
    assert "Looking upward" not in prompt and "wide open" not in prompt


def test_surface_finish_keeps_local_skin_highlights_and_grounded_fabric_shadows():
    skin = PhysicalSurface(id="cheek", cue="Bare skin around the nose and cheeks", appearance="Smooth skin with subtle freckles.")
    reflected = SurfaceFinish(
        id="cheek", cue="Gentle reflections on the skin.",
        appearance="The skin exhibits a smooth, satin-like complexion with soft reflections on the nose and cheekbones.",
        sheen="satin",
    )
    updated, finish = reconcile_finish(skin, reflected, None)
    assert updated.appearance == "skin with subtle freckles."
    assert finish.appearance == "soft reflections catch on the nose and cheekbones."
    paint = skin.model_copy(update={"cue": "White makeup covers the skin."})
    assert reconcile_finish(paint, reflected, None) == (paint, reflected)

    fabric = PhysicalSurface(id="hat", cue="A folded brim.", appearance="Dark velvet fabric drapes near the face.")
    observed = Element(id="hat", kind="garment", appearance="The dark velvet hat has a high brim.", material=Material(
        name="velvet fabric", cue="Soft, light-absorbing texture with subtle highlights along the folds.",
    ))
    fabric_light = SurfaceFinish(id="hat", cue="Folded brim.", appearance="Velvet catches a broad soft highlight.", sheen="satin")
    updated, finish = reconcile_finish(fabric, fabric_light, observed)
    assert updated.appearance == observed.appearance
    assert finish.appearance == "The velvet stays mostly dark, with subtle highlights along its folds."
    assert finish.cue == observed.material.cue and finish.sheen == "mixed"
    assert reconcile_finish(fabric, fabric_light, None) == (fabric, fabric_light)


def test_makeup_preserves_layered_wear_without_changing_visible_parts():
    reading = PhysicalReading(subject="a performer in theatrical makeup", framing="A close-up.", lighting="Side light.", surfaces=[
        PhysicalSurface(id="skin", cue="Textured facial skin around the cheeks.",
                        appearance="Pale matte skin with faint freckles and isolated smudges."),
        PhysicalSurface(id="makeup", cue="Blue streaks run below the eyes.",
                        appearance="Blue face paint. Fine cracks show in the chalky white base."),
        PhysicalSurface(id="glove", cue="A red glove.", appearance="Red plates cover the lower fingers."),
    ])
    source = Element(id="paint", kind="graphic", appearance="Blue pigment on white makeup.", material=Material(
        name="matte pigment", cue="Blue pigment over cracked white paint.",
    ))
    response = SurfaceResponse(surfaces=[
        SurfaceFinish(id="skin", cue="Pale chalky tones.", appearance="Matte skin catches diffuse light.", sheen="matte"),
        SurfaceFinish(id="makeup", cue="Cracks in the white coating.", appearance="Dense blue pigment follows the contours.",
                      sheen="matte", paint_cracks=["nose", "cheeks"]),
        SurfaceFinish(id="glove", cue="Light catches the rings.", appearance="Metal rings reflect narrow highlights.", sheen="mixed"),
    ])
    updated, finishes = reconcile_worn_face_paint(reading, response, [source])
    assert updated.surfaces[0].appearance == "Faint freckles and isolated smudges remain visible in the matte white face paint."
    assert "fine, irregular cracks across the cheeks and around the nose" in updated.surfaces[1].appearance
    assert "blue streaks lie directly over the cracked white paint" in updated.surfaces[1].appearance
    assert updated.surfaces[2] == reading.surfaces[2]
    assert finishes.surfaces == [response.surfaces[2]]
    assert reconcile_worn_face_paint(reading, response, []) == (reading, response)
    uncertain = source.model_copy(update={"material": Material(name="matte pigment", cue="Possibly cracked white paint.")})
    assert reconcile_worn_face_paint(reading, response, [uncertain]) == (reading, response)
    assert "paint_cracks" not in response.surfaces[1].model_dump()


def test_surface_response_qualifies_gloss_but_preserves_mirror_and_emissive_surfaces():
    reading = PhysicalReading(
        subject="a performer in armor", framing="Close-up", lighting="Side light",
        surfaces=[
            PhysicalSurface(id="armor", cue="Cracked white plating",
                            appearance="A glossy enamel plate has cracks and gaps"),
            PhysicalSurface(id="arms", cue="Hard blue reflections", appearance="Mirror-finish chrome forearms"),
            PhysicalSurface(id="grid", cue="Glowing cyan lines", appearance="Cyan lines glow beneath the top"),
        ],
    )
    finish = SurfaceResponse.model_validate({"surfaces": [
        {"id": "armor", "cue": "Bright edges and dark gaps",
         "appearance": "The enamel catches broad light above the dark gaps.", "sheen": "mixed"},
        {"id": "arms", "cue": "Blue bands end at the joints",
         "appearance": "Blue reflections break at the chrome joints.", "sheen": "mirror"},
        {"id": "grid", "cue": "Bright lines", "appearance": "The grid is on exposed skin.", "sheen": "matte"},
    ]})
    baseline, _ = compile_physical(reading, width=640, height=960)
    prompt, _ = compile_physical(reading, width=640, height=960, surface_response=finish)
    assert "A glossy enamel plate has cracks and gaps." in baseline
    assert "Enamel plate has cracks and gaps. The enamel catches broad light above the dark gaps." in prompt
    assert "Mirror-finish chrome forearms. Blue reflections break at the chrome joints." in prompt
    assert "Cyan lines glow beneath the top." in prompt
    assert "exposed skin" not in prompt


def test_confirmed_grasp_uses_two_views_and_replaces_stale_contact():
    full = parse_scene_json(
        '[{"point":[610,100],"target":"hair","motion":"lifts",'
        '"cue":"Hair strands continue between the curled fingertips.","revealed":"the upper rim of the opening"}]',
        GraspView, allow_singleton_array=True,
    )
    detail = GraspView(target="hair", motion="lifts", cue="Fine hair strands run out of the pinch.",
                       revealed="the nearby rim")
    grasp = agree_grasp(full, detail)
    assert grasp
    assert agree_grasp(full, detail.model_copy(update={"target": "fabric"})) is None
    assert agree_grasp(full, detail.model_copy(update={"cue": "The object looks smooth."})) is None
    assert agree_grasp(full, detail.model_copy(update={"revealed": None})).revealed is None
    anchored = agree_grasp(full, detail.model_copy(update={"point": [395, 109]}), anchor=[610, 100])
    assert anchored == grasp
    assert agree_grasp(full, detail.model_copy(update={"point": [995, 950]}), anchor=[610, 100]) is None
    blocks = [[
        {"field": "frame+subject", "text": "A live-action photograph of a woman."},
        {"field": "pose", "text": "Her shoulder rounds forward. The hand rests on her neck."},
        {"field": "portrait.overlap", "text": "The fingers cover the upper edge of the implant."},
        {"field": "elements.implant.placement",
         "text": "The metal parts extend down the center. The hand obscures the upper assembly."},
    ]]
    assert apply_grasp(blocks, grasp)
    parts = {part["field"]: part["text"] for part in blocks[0]}
    assert parts["pose"] == "Her shoulder rounds forward."
    assert parts["elements.implant.placement"] == "The metal parts extend down the center."
    assert "portrait.overlap" not in parts
    assert parts["pose.confirmed_grasp"] == (
        "The curled fingertips near the top of the frame lift a gathered lock of hair. "
        "The held layer leaves the upper rim of the opening visible."
    )
    review = SimpleNamespace(confirmed_grasp=grasp, spatial=SpatialRead(
        gesture="The hand rests on her neck.", overlap="The fingers cover the upper edge.",
    ))
    saved = SimpleNamespace(scene_review=review, scene=SimpleNamespace(width=640, height=960))
    coverage = portrait_coverage(saved, blocks, " ".join(parts.values()))
    assert coverage["gesture"] == coverage["overlap"] == "present"
    fabric = grasp.model_copy(update={"target": "fabric", "motion": "pulls"})
    fabric_pose = {"field": "pose", "text": "The bent arm enters at frame-left and the hand pulls the neckline aside."}
    known = [[fabric_pose, {"field": "portrait.hand_path", "text": "The fingers extend to the right."}]]
    assert not apply_grasp(known, fabric)
    assert known[0][0] == fabric_pose and len(known[0]) == 2


def test_review_does_not_make_an_existing_surface_mark_a_light_source_without_support():
    blocks = [[
        {"field": "elements.skin.appearance", "text": "Fine gold-colored seams cross the skin."},
        {"field": "review.detail_0", "text": "Glowing orange hexagonal seams cross her shoulder."},
        {"field": "review.detail_1", "text": "Luminous blue stripes follow the jacket."},
        {"field": "lighting", "text": "The amber bulbs glow in the recess."},
        {"field": "elements.plate.appearance", "text": "Bright red streaks lie across the cheek."},
        {"field": "review.detail_2", "text": "The glowing red streaks converge at the nose."},
        {"field": "photographic.light_response", "text": "The red streaks themselves emit a faint red light."},
    ]]
    reconcile_review_emission(blocks)
    assert blocks[0][1]["text"] == "Orange hexagonal seams cross her shoulder."
    assert blocks[0][2]["text"] == "Luminous blue stripes follow the jacket."
    assert blocks[0][5]["text"] == "The glowing red streaks converge at the nose."


def test_portrait_moment_keeps_the_grip_mark_and_local_light_in_the_same_exposure():
    moment = PortraitMoment.model_validate({
        "mark": {"side": "right", "color": "red", "tone": "deep", "ends_at": "neck", "sheen": "slight"},
        "grip": {"frame_side": "left", "thumb_and_curled_fingers": True, "taut_edge": True, "deep_folds": True},
        "light": {"accent": "A lattice on the torso lights the inner folds of the shirt.", "dim_face": True},
        "body_upright": True,
    })
    blocks = [[
        {"field": "frame+subject", "text": "A photograph of a woman."},
        {"field": "crop", "text": "A close-up portrait shot, cropped at the shoulders, captured from slightly above."},
        {"field": "portrait.eye_visibility", "text": "Both eyes are closed."},
        {"field": "pose.body_posture", "text": "The shoulder tilts forward as the hand pulls at the neckline."},
        {"field": "portrait.head_turn", "text": "Straight."},
        {"field": "portrait.head_tilt", "text": "Downward."},
        {"field": "occlusions", "text": "The shirt obscures the upper edge of the luminous lattice."},
        {"field": "portrait.gesture", "text": "The fingers rest on the shirt."},
        {"field": "photographic.light_response", "text": "The face is bathed in blue light."},
    ], [
        {"field": "elements.trails.appearance", "text": "Thin branching crimson markings begin at the neck."},
        {"field": "elements.earring.appearance", "text": "A polished silver earring."},
        {"field": "elements.light.appearance", "text": "A luminous lattice wraps an opaque surface beneath the shirt."},
    ], [{"field": "lighting", "text": "Blue light fills the face and nearby shirt."}]]
    assert apply_portrait_moment(blocks, moment, None, stylized=True, incompatible=lambda text: False,
                                 composition="The subject is centered above the lit garment.")
    fields = {part["field"]: part["text"] for block in blocks for part in block}
    assert "frame-right eyelid" in fields["portrait.mark_path"]
    assert "begin at the neck" not in fields["elements.trails.appearance"]
    assert fields["portrait.eye_visibility"] == "Both eyes are closed."
    assert "frame-left" in fields["pose"] and "curled fingers pinch" in fields["pose"]
    assert "luminous lattice" in fields["occlusions"] and "only below the lifted edge" in fields["occlusions"]
    assert fields["crop"].startswith("A centered close-up portrait,")
    assert "Her torso stays upright" in fields["pose.body_posture"] and "her head bowed forward" in fields["pose.body_posture"]
    assert "pulls" not in fields["pose.body_posture"] and "portrait.head_tilt" not in fields
    assert "portrait.gesture" not in fields and "photographic.light_response" not in fields
    assert "dim ambient light" in fields["lighting"] and "The torso lattice illuminates the underside" in fields["lighting"]
    assert fields["elements.earring.appearance"] == "A polished silver earring."
    invalid = PortraitMoment.model_validate({"mark": [], "grip": {"frame_side": "right"}})
    assert invalid.mark is None and invalid.grip.frame_side == "right"
    crop = torch.full((200, 200, 3), 180, dtype=torch.uint8).numpy()
    crop[:] = (205, 170, 140)
    bright = moment.model_copy(update={"mark": moment.mark.model_copy(update={"tone": "bright"})})
    assert reconcile_red_mark_side(bright, crop) == bright
    crop[80:140, 50:54] = (145, 32, 30)
    anchored = reconcile_red_mark_side(bright, crop)
    assert anchored.mark.side == "left" and anchored.mark.tone == "deep"
    assert anchored.mark.ends_at == moment.mark.ends_at
    skin = VisibleFaceSkin(areas=["nose", "cheeks"], cue="Exposed skin around the glasses.",
                           appearance="Fine pores catch soft light along the left cheek.")
    detailed = [[{"field": "photographic.skin", "text": skin.appearance}]]
    assert not apply_portrait_moment(detailed, None, skin, stylized=True, incompatible=lambda text: False)
    assert detailed[0][0]["text"] == skin.appearance


def test_portrait_grip_keeps_the_contact_landmark_and_shadow_falloff():
    moment = PortraitMoment.model_validate({
        "grip": {"frame_side": "left", "thumb_and_curled_fingers": True, "taut_edge": True,
                 "thumb_pressing_into_fold": True, "folds_descend_across_chest": True},
        "light": {"accent": "A luminous panel lights the inner folds of the shirt.", "dim_face": True,
                  "face_shadow": ["upper_face", "side_of_nose"], "face_highlight": ["nose_bridge"],
                  "faint_cool_hand_bounce": True},
    })
    blocks = [[
        {"field": "frame+subject", "text": "A photograph of a woman."},
        {"field": "pose", "text": "The hand pulls the neckline aside."},
        {"field": "portrait.contact", "text": "The fingers press against the cloth near the collarbone."},
    ], [{"field": "lighting", "text": "The luminous panel lights the edge of the shirt."}]]
    assert apply_portrait_moment(blocks, moment, None, stylized=True, incompatible=lambda text: False)
    fields = {part["field"]: part["text"] for block in blocks for part in block}
    assert "close to the collarbone" in fields["pose"]
    assert "bent thumb presses into the same fold" in fields["pose"]
    assert "diagonally down across the upper chest" in fields["pose"]
    assert "shadow falls across the eyelids and along one side of the nose" in fields["lighting"]
    assert "highlight" in fields["lighting"] and "underside of the gripping fingers" in fields["lighting"]
    assert "portrait.contact" not in fields

    angle = GripAngle(frame_side="right", near_collarbone=True, forearm_rises_inward=True, back_of_hand_visible=True)
    assert angle.corroborate(moment.grip) == moment.grip
    traced = angle.model_copy(update={"frame_side": "left"}).corroborate(moment.grip)
    blocks = [[{"field": "pose", "text": "The hand pulls the neckline aside."}]]
    assert apply_portrait_moment(blocks, moment.model_copy(update={"grip": traced}), None,
                                 stylized=True, incompatible=lambda text: False)
    assert "forearm rises diagonally inward from the lower left" in blocks[0][0]["text"]
    assert "back of the hand faces the camera" in blocks[0][0]["text"]


def test_practical_construction_receives_observed_depth_and_keeps_surface_ids():
    reading = PhysicalReading(
        subject="a woman", framing="Close view.", lighting="Soft side light.",
        action="Her fingers lift a loose fold.",
        surfaces=[PhysicalSurface(
            id="fitting", cue="A hard edge.", appearance="A narrow metal fitting is visible.",
        )],
    )
    trace = SkinHardware(
        edge="The surrounding rim bends inward.",
        recess="Several dark links are visible below the rim.",
    )
    request = practical_clues(reading, {"fitting": reading.surfaces[0]}, [], trace)
    assert "The surrounding rim bends inward." in request
    assert "Several dark links are visible below the rim." in request
    assert "Her fingers lift a loose fold." in request
    assert "Use only these IDs: fitting." in request
    assert "Observed junction" not in practical_clues(reading, {"fitting": reading.surfaces[0]}, [])


def test_practical_construction_keeps_coverage_together_with_existing_gesture():
    reading = PhysicalReading(
        subject="a robotic performer", framing="Close-up", lighting="Side light",
        face=PhysicalFace(turn="The chin tips down.", gaze="The eyes look toward the camera."),
        action="The gloved index finger points vertically beside the mouth.",
        overlap="The index finger of the gloved hand reaches the lower lip.",
        surfaces=[PhysicalSurface(
            id="hand_covering", cue="Red plating ends at the rings",
            appearance="Worn red hand armor with brass rings",
        )],
    )
    construction = PracticalConstruction.model_validate({
        "subject": {"cue": "Bare skin above a lower face appliance.",
                    "appearance": "a performer wearing a gunmetal face appliance"},
        "boundaries": [{"id": "hand_covering", "cue": "The upper index finger is pale above the rings.",
                        "appearance": "Dark red hand armor ends at the base of the painted index finger.",
                        "raised_index": "exposed"}],
    })
    baseline, _ = compile_physical(reading, width=640, height=960)
    prompt, _ = compile_physical(reading, width=640, height=960, practical_construction=construction)
    assert "gloved index finger" in baseline
    assert prompt.startswith("A vertical live-action photograph of a performer wearing a gunmetal face appliance.")
    assert "The uncovered index finger points vertically beside the mouth." in prompt
    assert "The uncovered index finger reaches the lower lip." in prompt
    assert "armor ends at the base of the painted index finger" in prompt
    assert "gloved" not in prompt
    assert "The eyes look toward the camera." in prompt
    assert "Worn red hand armor with brass rings." in prompt


def test_fingertip_contact_reflects_local_landmarks_and_replaces_the_unverified_crossing():
    original = FingertipView(
        tip=[[300, 112]], nose=[450, 94], mouth_x=498, finger_at_lips_x=331,
        relation="near", alignment="upright",
        cue="A light index finger rises beside the nose.", exposed_paint="white",
        nail="dark_pointed", others_curled=True, mouth_visible=True,
    )
    reflected = original.model_copy(update={
        "tip": [700, 112], "nose": [550, 94], "mouth_x": 502, "finger_at_lips_x": 669, "relation": "touch",
    })
    agreed = agree_fingertip_contact(original, reflected)
    assert original.tip == [300, 112]
    assert agreed.landmark == "left_mouth_corner"
    assert agreed.relation is None and agreed.nose_side == "left"
    assert agree_fingertip_contact(original, original) is None
    reading = PhysicalReading(
        subject="a performer in painted hand armor", framing="Close-up", lighting="Side light",
        action="The shoulders lean forward. The gloved index finger presses against the right lip.",
        overlap="The index fingertip hides the right corner of the mouth.",
        surfaces=[PhysicalSurface(
            id="hand_covering", cue="Red plating ends at the rings",
            appearance="Worn red hand armor with brass rings",
        )],
    )
    construction = PracticalConstruction.model_validate({
        "subject": None,
        "boundaries": [{"id": "hand_covering", "cue": "The upper index finger is pale above the rings.",
                        "appearance": "The hand armor stops below the exposed index finger.",
                        "raised_index": "exposed"}],
    })
    opts = dict(width=640, height=960, practical_construction=construction)
    prompt, _ = compile_physical(reading, fingertip_contact=agreed, **opts)
    assert "An uncovered white-painted index finger rises almost vertically" in prompt
    assert "rests beside the frame-left corner of the mouth" in prompt
    assert "The tip and its dark pointed nail sit just to frame-left of the nose." in prompt
    assert "The rest of the lips and chin show at frame-right of the finger." in prompt
    assert "The shoulders lean forward." in prompt
    assert "hides the right corner" not in prompt
    trace = GestureTrace(part="forearm", relation="cover", landmark="mouth_and_chin",
                         segment=[[100, 670], [810, 470]], nose_visible=True)
    protected, _ = compile_physical(reading, fingertip_contact=agreed, gesture_trace=trace, **opts)
    assert "completely hides the mouth and chin" in protected
    assert "white-painted" not in protected


def test_practical_costume_keeps_portrait_details_and_places_covered_parts_up_front():
    reading = PhysicalReading(
        subject="a female android performer in a prosthetic costume",
        framing="Close-up", lighting="Side light",
        face=PhysicalFace(nose="A dark appliance covers the bridge and tip of the nose."),
        surfaces=[
            PhysicalSurface(id="facial_plate", cue="Metal next to the nose.", appearance="An angular face plate"),
            PhysicalSurface(id="armor", cue="White upper chest armor.", appearance="Cracked white armor"),
        ],
    )
    construction = PracticalConstruction.model_validate({"subject": None, "boundaries": [
        {"id": "facial_plate", "cue": "The lower face.",
         "appearance": "The nose is exposed above the plate."},
        {"id": "armor", "cue": "White plating at the shoulder.",
         "appearance": "A broken edge exposes rods beside the chest armor."},
    ]})
    layout = PhotoLayout.model_validate({"placements": [
        {"id": "armor", "appearance": "The chest armor fills frame-right."},
    ]})
    prompt, _ = compile_physical(reading, width=640, height=960, photo_layout=layout,
                                 practical_construction=construction)
    assert prompt.startswith("A vertical live-action photograph of a female performer in a prosthetic costume.")
    assert "A dark appliance covers the bridge and tip of the nose." in prompt
    assert "The nose is exposed above the plate." not in prompt
    assert prompt.index("The chest armor fills frame-right.") < prompt.index("Cracked white armor.")
    assert prompt.count("The chest armor fills frame-right.") == 1


@pytest.mark.parametrize("position_cue", [
    "The lower edge of the crown arches over the forehead above the jeweled center piece.",
    "The central gemstone hangs below the lower rim against the brow.",
])
def test_headgear_ornament_combines_color_and_location_without_guessing(position_cue):
    scene = EvidenceMap(
        schema_version=3, width=640, height=960, subject="A performer.", crop="Close-up.",
        composition="The performer fills the frame.", source_medium="Illustration.",
        medium_evidence="Painted contours.", lighting=None, pose=None, overlaps=[],
        elements=[Element(id="headgear", kind="garment", appearance="A worn blue headdress with red accents.",
                          material=Material(name="painted metal and stone", cue="Chipped paint with a glossy red gemstone."))],
    )
    reading = PhysicalReading(
        subject="a performer in a weathered headdress", framing="Close-up.", lighting="Side light.",
        surfaces=[PhysicalSurface(id="headpiece", cue="Blue headdress at the top.", appearance="Chipped blue paint.")],
    )
    construction = PracticalConstruction.model_validate({"subject": None, "boundaries": [{
        "id": "headpiece", "cue": position_cue, "appearance": "The headpiece covers the upper forehead.",
    }]})
    ornament = retain_headgear_ornament(scene, reading, construction, None)
    assert ornament is not None
    assert ornament.source_id == "headgear" and ornament.position_cue == position_cue
    opts = dict(width=640, height=960, practical_construction=construction)
    latest, _ = compile_physical(reading, retained_ornaments=[ornament], **opts)
    assert "A red gemstone in a centered setting sits low on the forehead above the eyebrows." in latest
    assert "The lower edge of the blue crown runs above the ornament." in latest
    assert "red gemstone" not in compile_physical(reading, **opts)[0]
    already_placed = PhotoLayout.model_validate({"placements": [
        {"id": "headpiece", "appearance": "The red gemstone is under the rim."},
    ]})
    assert retain_headgear_ornament(scene, reading, construction, already_placed) is None
    placement_unclear = construction.model_copy(update={"boundaries": [
        construction.boundaries[0].model_copy(update={"cue": "Red dots appear on the lower rim."}),
    ]})
    assert retain_headgear_ornament(scene, reading, placement_unclear, None) is None


def test_hair_clip_and_ear_cuffs_use_two_localized_observations():
    clip = Element(id="silver_hair", kind="garment", material=None,
                   appearance="Straight silver hair parted at frame-left with a metallic hairclip at frame-right.")
    cuffs = Element(id="earpiece", kind="product",
                    appearance="Silver ear cuffs line the visible ear cartilage at frame-right.",
                    material=Material(name="metal", cue="Segmented rings clasping the earlobe."))
    scene = EvidenceMap(
        schema_version=3, width=640, height=960, subject="A performer.", crop="Close-up.",
        composition="The performer fills the frame.", source_medium="Illustration.",
        medium_evidence="Painted contours.", lighting=None, pose=None, overlaps=[], elements=[clip, cuffs],
    )
    reading = PhysicalReading(
        subject="a performer with silver hair", framing="Close-up.", lighting="Side light.",
        face=PhysicalFace(nose="Soft light reaches the bridge of the nose."),
        surfaces=[PhysicalSurface(id="silver_hair", cue="Pale strands.", appearance="Straight silver hair.")],
    )
    detail = retain_ear_details(scene, reading)
    assert detail is not None and detail.side == "right"
    text, _ = compile_physical(reading, width=640, height=960, retained_ear_details=detail)
    assert ("Soft light reaches the bridge of the nose. A small metallic clip holds the silver hair at the frame-right temple. "
            "Silver cuffs line the visible rim of the ear on that side.") in text
    different_side = cuffs.model_copy(update={"appearance": cuffs.appearance.replace("frame-right", "frame-left")})
    assert retain_ear_details(scene.model_copy(update={"elements": [clip, different_side]}), reading) is None
    assert retain_ear_details(scene.model_copy(update={"elements": [clip]}), reading) is None


def test_paired_coverage_supersedes_one_blanket_claim_and_requires_a_known_side():
    reading = PhysicalReading(
        subject="a performer in a fabricated costume", framing="Close-up", lighting="Side light",
        surfaces=[
            PhysicalSurface(id="cables", cue="Dark rods below the jaw.",
                            appearance="Mounts and metal rods with tiny gold rings"),
            PhysicalSurface(id="armor", cue="White plating at one shoulder.",
                            appearance="A cracked white plate with recessed bolts"),
        ],
    )
    construction = PracticalConstruction.model_validate({"subject": None, "boundaries": [
        {"id": "cables", "cue": "Rods under the jaw.", "appearance": "The rods cover the whole throat."},
        {"id": "armor", "cue": "White armor.", "appearance": "White armor covers the whole chest."},
    ]})
    layout = PhotoLayout.model_validate({"placements": [
        {"id": "armor", "appearance": "The white plate starts at the shoulder at frame-right."},
    ]})
    split = PairedCoverage.model_validate({
        "cue": "A jagged edge meets exposed wires on the upper chest.",
        "frame_left": {"id": "cables", "appearance": "The dark rods fan across the chest."},
        "frame_right": {"id": "armor", "appearance": "A chipped plate covers the shoulder and upper chest."},
    })
    options = dict(width=640, height=960, photo_layout=layout, practical_construction=construction)
    baseline, _ = compile_physical(reading, **options)
    prompt, _ = compile_physical(reading, paired_coverage=split, **options)
    assert "White armor covers the whole chest." in baseline
    assert "White armor covers the whole chest." not in prompt
    assert "At frame-right, a chipped plate covers the shoulder and upper chest. At frame-left, the dark rods fan across the chest." in prompt
    assert "A cracked white plate with recessed bolts." in prompt
    assert "The rods cover the whole throat." in prompt
    swapped = split.model_copy(update={"frame_left": split.frame_right, "frame_right": split.frame_left})
    assert compile_physical(reading, paired_coverage=swapped, **options)[0] == baseline
    unbound = split.model_copy(update={"frame_left": split.frame_left.model_copy(update={"id": "unknown"})})
    assert compile_physical(reading, paired_coverage=unbound, **options)[0] == baseline
    self_conflicting = split.model_copy(update={
        "frame_left": split.frame_left.model_copy(update={"appearance": "The rods fill the right side."}),
    })
    assert compile_physical(reading, paired_coverage=self_conflicting, **options)[0] == baseline


def test_paired_coverage_uses_the_finish_of_the_same_surface():
    coverage = PairedCoverage.model_validate({
        "cue": "An exposed channel beside the armor.",
        "frame_left": {"id": "cables", "appearance": "Glossy rods fill the channel."},
        "frame_right": {"id": "armor", "appearance": "In the chest region, a glossy white plate exposes dark bolts."},
    })
    response = SurfaceResponse(surfaces=[SurfaceFinish(
        id="armor", cue="The white surface has a broad diffuse highlight.", appearance="The plate has a satin finish.", sheen="satin",
    )])
    corrected = reconcile_coverage_finish(coverage, response)
    assert corrected.frame_left == coverage.frame_left
    assert corrected.frame_right.appearance == "In the chest region, a white plate exposes dark bolts."
    glossy = response.model_copy(update={"surfaces": [response.surfaces[0].model_copy(update={"sheen": "glossy"})]})
    assert reconcile_coverage_finish(coverage, glossy) == coverage


def test_face_expression_keeps_gaze_on_agreement_and_mouth_behind_forearm():
    reading = PhysicalReading(
        subject="a performer", framing="A tight close-up.", face=PhysicalFace(gaze="Looking toward the camera."),
        overlap="The chrome forearm completely covers the mouth.",
        surfaces=[PhysicalSurface(id="arm", cue="Polished chrome.", appearance="Chrome reflects blue light.")],
        lighting="Soft side light.",
    )
    reconstruction = PhysicalReconstruction(observation_sha256="a" * 64, reading=reading)
    eyes = {side: Eye(state="open", iris="blue") for side in ("left", "right")}
    proposed = FaceExpression(left_lid="narrowed", right_lid="half_lidded", iris_color="glowing blue",
                              gaze="frame_right", lips="slightly_parted")
    agreed = preserved_expression(reconstruction, proposed, eyes, "Directed straight forward.")
    assert agreed.gaze == "lens" and agreed.lips is None and agreed.iris_color is None
    no_agreement = preserved_expression(reconstruction, proposed, eyes, "Gazing upward.")
    assert no_agreement.gaze == "frame_right"


def test_face_expression_keeps_corroborated_iris_color_and_does_not_infer_a_hidden_lip_seam():
    reading = PhysicalReading(
        subject="a performer", framing="A tight close-up.", face=PhysicalFace(eye_visibility="Amber irises are visible."),
        overlap="The index finger is obscuring part of the lower lip.",
        surfaces=[PhysicalSurface(id="hair", cue="Individual strands.", appearance="White hair catches the light.")],
        lighting="Soft side light.",
    )
    reconstruction = PhysicalReconstruction(observation_sha256="a" * 64, reading=reading)
    eyes = {side: Eye(state="open", iris="amber") for side in ("left", "right")}
    proposed = FaceExpression(left_lid="open", right_lid="open", iris_color="yellow", lips="slightly_parted")
    visible = preserved_expression(reconstruction, proposed, eyes)
    assert visible.iris_color == "amber" and visible.lips is None


def test_agreed_forearm_is_the_only_mouth_occluder_and_keeps_unrelated_reading():
    gesture = GestureTrace(part="forearm", relation="cover", landmark="mouth_and_chin",
                            segment=[[80, 650], [820, 380]], nose_visible=True, other_fingers="hanging_down")
    mirror = gesture.model_copy(update={"segment": [[180, 400], [920, 660]]})
    assert agree_gesture(gesture, mirror).segment == [[80, 655], [820, 390]]
    impossible = mirror.model_copy(update={"segment": [[100, 670], [940, 400]]})
    assert agree_gesture(gesture, impossible) is None
    reading = PhysicalReading(
        subject="a performer", framing="A tight portrait with arms resting horizontally in front.",
        action="Both forearms pass across the lower face with articulated chrome fingers pointing down. The shoulders lean forward.",
        overlap="Two chrome forearms cover the lips. Hair overlaps one ear.",
        surfaces=[PhysicalSurface(id="chrome", cue="Polished chrome.", appearance="Chrome reflects blue light.")],
        lighting="Soft side light.",
    )
    prompt, _ = compile_physical(reading, width=640, height=960, gesture_trace=gesture)
    assert "One foreground chrome forearm angles up from lower frame-left to mid frame-right." in prompt
    assert "Its upper edge crosses just below the visible nose and completely hides the mouth and chin." in prompt
    assert "The articulated chrome fingers hang downward in the lower foreground." in prompt
    assert "horizontally" not in prompt and "Two chrome forearms" not in prompt
    assert "The shoulders lean forward." in prompt and "Hair overlaps one ear." in prompt
    assert "Chrome reflects blue light." in prompt


def test_forearm_consensus_accepts_a_shorter_trace_of_the_same_edge():
    direct = GestureTrace(part="forearm", relation="cover", landmark="mouth_and_chin",
                          segment=[[0, 563], [716, 436]], nose_visible=True)
    mirrored = GestureTrace.model_validate([{
        "part": "forearm", "relation": "cover", "landmark": "mouth_and_chin",
        "segment": [[429, 431], [722, 579]], "nose_visible": True,
    }])
    assert agree_gesture(direct, mirrored).segment == [[278, 546], [571, 446]]
    too_low = mirrored.model_copy(update={"segment": [[429, 640], [722, 795]]})
    assert agree_gesture(direct, too_low) is None


def test_crossing_forearm_keeps_the_wrist_and_lower_knuckles_separate():
    crossing = GestureTrace(
        part="forearm", relation="cover", landmark="mouth_and_chin",
        segment=[[16, 638], [803, 448]], nose_visible=True, other_fingers="hanging_down",
    )
    joint = ArmJointView(wrist=[658, 158])
    mirrored_joint = ArmJointView(wrist=[278, 158])
    lower = LowerFingersView(knuckles=[538, 210], tip=[472, 730])
    mirrored_lower = LowerFingersView(knuckles=[310, 200], tip=[310, 900])
    connections = agree_hand_connections(crossing, joint, mirrored_joint, lower, mirrored_lower, blue_background=True)
    assert connections.entry_side == "left"
    assert connections.wrist == [690, 444] and connections.lower_knuckles == [614, 642]
    assert agree_hand_connections(crossing, joint, joint, lower, mirrored_lower, blue_background=True) is None
    two_cropped_edges = crossing.model_copy(update={"segment": [[16, 638], [970, 448]]})
    assert agree_hand_connections(
        two_cropped_edges, joint, mirrored_joint, lower, mirrored_lower, blue_background=True,
    ) is None
    reading = PhysicalReading(
        subject="a performer", framing="A tight portrait.", lighting="Soft side light.",
        action="The subject leans over crossed chrome forearms covering the mouth.",
        surfaces=[PhysicalSurface(id="chrome", cue="Polished chrome.", appearance="Chrome reflects blue light.")],
    )
    rendered, _ = compile_physical(reading, width=640, height=960, gesture_trace=crossing, hand_connections=connections)
    assert "from the lower frame-left edge" in rendered
    assert "ends at a round joint just to frame-right of the center" in rendered
    assert "a distinct row of knuckles near the center" in rendered
    assert "Chrome reflects blue light." in rendered


def test_physical_reconstruction_retains_the_observed_garment_neckline():
    collar = Element(id="garment_collar", kind="garment", material=None,
                     appearance="A dark, textured high-necked collar fitting closely around the neck.")
    reading = PhysicalReading(
        subject="a performer in a dark costume", framing="A tight portrait.", lighting="Soft side light.",
        surfaces=[PhysicalSurface(id="hat", cue="Velvet nap.", appearance="A dark velvet hat.")],
    )
    neckline = preserve_covered_neckline(reading, [collar], None, None)
    assert neckline == collar.appearance
    rendered, _ = compile_physical(reading, width=768, height=1376, covered_neckline=neckline)
    assert collar.appearance in rendered
    for existing in ("A high collar surrounds the neck.", "The open neckline leaves the neck uncovered."):
        assert preserve_covered_neckline(reading.model_copy(update={"overlap": existing}), [collar], None, None) is None
    assert preserve_covered_neckline(reading, [collar.model_copy(update={"kind": "hardware"})], None, None) is None


def test_garment_grip_uses_agreed_height_and_omits_a_disputed_fabric_direction():
    pose = "Her right hand at frame-left grips the collar. Her fingers curl over the cloth edge."
    action = (
        "The gesturing hand is at frame-left. "
        "She is pulling down the neckline of her dark tank top with her right hand to reveal a luminous grid on her torso."
    )
    assert has_garment_grip(pose, action)
    assert not has_garment_grip("Her hand touches her lower lip.", action)
    direct = GripView(grip=[300, 300], collarbone=[400, 200], finger_evidence="thumb and index finger")
    reflected = GripView(grip=[538, 300], collarbone=[472, 228], finger_evidence="thumb and index finger")
    grip = agree_garment_grip(direct, reflected, pose)
    assert grip.frame_side == "left"
    mirrored_grip = agree_garment_grip(reflected, direct, pose.replace("frame-left", "frame-right"))
    assert mirrored_grip.frame_side == "right"
    assert agree_garment_grip(direct, reflected, pose.replace("frame-left", "frame-right")) is None
    wrong_height = reflected.model_copy(update={"grip": [538, 510]})
    assert agree_garment_grip(direct, wrong_height, pose) is None
    full = GripContourView(hand_in_frame=True, forearm="below", cloth_from_grip="down_left")
    mirrored = GripContourView(hand_in_frame=True, forearm="below", cloth_from_grip="up_left")
    grip = agree_grip_contour(grip, full, mirrored)
    assert grip.hand_in_frame and grip.forearm == "below" and grip.cloth_from_grip is None
    result = grip.action(action)
    assert "Her whole right hand is inside the frame." in result
    assert "thumb and curled fingers pinch the neckline" in result
    assert "close to the collarbone at frame-left" in result
    assert "The grip exposes a luminous grid on her torso." in result
    assert "slopes" not in result


def test_garment_tension_requires_two_cues_for_the_gripped_garment():
    action = "She is pulling down the neckline of her dark tank top with her right hand to reveal a glowing blue wireframe grid on her torso."
    grip = GarmentGrip(frame_side="left", curled_fingers=True, thumb_visible=True, hand_in_frame=True, forearm="below")
    surface = PhysicalSurface(id="tank_top", cue="Creases where the fabric is pulled by the hand.", appearance="Dark ribbed fabric.")
    element = Element(id="tank_top", kind="garment", appearance="A dark top pulled open at the neckline.",
                      material=Material(name="fabric", cue="Folds and tension lines where gripped."))
    assert not grip.with_confirmed_tension(action, [element], [surface.model_copy(update={"cue": "Soft creases."})]).fabric_taut
    assert not grip.with_confirmed_tension(action, [element], [surface.model_copy(update={"id": "coat"})]).fabric_taut
    assert not grip.with_confirmed_tension(action.replace("tank top", "hoodie"), [element], [surface]).fabric_taut
    confirmed = grip.with_confirmed_tension(action, [element], [surface])
    assert confirmed.fabric_taut and not grip.fabric_taut
    lattice = LuminousGrid(surface_id="grid", pitch_per_mille=30)
    overlap = "Her right hand and the fabric of her tank top overlap her chest, partially covering the glowing blue grid beneath."
    text, remaining = lattice.reveal_with_overlap(confirmed.action(action), overlap)
    assert remaining is None
    assert "with the whole hand visible at frame-left" in text
    assert "The fabric pulls taut from the grip and its edge partly overlaps the chest" in text
    assert lattice.reveal_with_overlap(grip.action(action), overlap)[1] == overlap
    assert lattice.reveal_with_overlap(confirmed.action(action), "A hand masks her nose.")[1] == "A hand masks her nose."


def test_luminous_grid_needs_repeated_cyan_spacing_and_replaces_only_the_duplicate_wireframe():
    pose = "Her right hand at frame-left grips the collar. Her fingers curl over the cloth edge."
    grip = agree_garment_grip(
        GripView(grip=[300, 300], collarbone=[400, 200]),
        GripView(grip=[538, 300], collarbone=[472, 228]), pose,
    )
    reading = PhysicalReading(
        subject="a performer in a dark costume", framing="Medium close-up cropped below the waist.",
        action="She is pulling down the neckline of her dark tank top with her right hand to reveal a glowing blue wireframe grid on her torso.",
        lighting="Soft frontal light with a blue reflection below the collar.",
        surfaces=[
            PhysicalSurface(id="grid", cue="The cyan grid on the torso.",
                            appearance="A three-dimensional glowing cyan grid pattern that contours the shape of her torso, shining brightly from beneath the clothing."),
            PhysicalSurface(id="cloth", cue="Folded black cloth.", appearance="Dark ribbed cotton folds."),
        ],
    )
    element = Element(
        id="grid", kind="interface", appearance="A glowing blue grid pattern over the torso.",
        material=Material(name="light-emitting surface", cue="Bright cyan lines on dark cells."),
    )
    construction = PracticalConstruction.model_validate({
        "subject": None,
        "boundaries": [{
            "id": "grid", "cue": "The cyan grid under the tank top.",
            "appearance": "The glowing cyan grid continues beneath the top while the space between the grid lines appears dark.",
        }],
    })
    image = torch.zeros((1, 960, 640, 3))
    image[0, :, 3::24, 1:] = 1
    lattice = read_luminous_grid(image, [element], reading, construction, grip)
    assert lattice.surface_id == "grid" and lattice.pitch_per_mille == 38
    assert read_luminous_grid(torch.ones_like(image), [element], reading, construction, grip) is None
    alternate = compile_physical(reading, width=640, height=960, garment_grip=grip,
                                 practical_construction=construction, luminous_grid=lattice)[0]
    assert "close graph-paper grid" in alternate and "Dark ribbed cotton folds." in alternate
    assert "three-dimensional glowing cyan grid" not in alternate
    assert "wireframe grid" not in alternate


def test_closed_eye_streak_requires_mirrored_side_and_keeps_eyes_closed():
    surface = PhysicalSurface(id="skin", cue="Visible red pigment.",
                              appearance="Red glossy fluid tracks across pale skin.")
    eyes = {side: Eye(state="closed") for side in ("left", "right")}
    assert has_closed_eye_streak_cue(eyes, [surface])
    assert not has_closed_eye_streak_cue({**eyes, "right": Eye(state="open")}, [surface])
    a = EyeStreakView(side="right", cue="A red streak starts at the closed right eyelid and runs down the cheek.")
    b = EyeStreakView(side="left", cue="A red streak starts at the closed left eyelid and runs down the cheek.")
    assert agree_eye_streak(a, a) is None and agree_eye_streak(a, b) == "right"
    reading = PhysicalReading(subject="a performer", framing="A tight portrait.", lighting="Soft light.",
                              face=PhysicalFace(eye_visibility="Both eyes are closed."), surfaces=[surface])
    rendered = compile_physical(reading, width=640, height=960, closed_eye_streak=agree_eye_streak(a, b))[0]
    assert "Both eyes are closed. A thin red streak trails from the frame-right eyelid down the cheek." in rendered


def test_opaque_eye_rim_keeps_inventory_tone_and_does_not_repeat_the_same_pigment():
    eyes = {side: Eye(state="covered", covering="a glossy black lens") for side in ("left", "right")}
    element = Element(id="paint", kind="other", appearance="White paint with red makeup around the eyes.", material=None)
    paint = PhysicalSurface(id="paint", cue="White coating.",
                            appearance="An opaque white base with dry black markings, and bordered by sharp red eyeliner.")
    candidate = eye_rim_candidate(eyes, [element], [paint])
    assert candidate == ("paint", "red")
    assert eye_rim_candidate({**eyes, "right": Eye(state="open")}, [element], [paint]) is None
    assert eye_rim_candidate(eyes, [element], []) is None
    direct = EyeRimView(color="vivid_red", width="thin", position="hugging", finish="tapered", cue="Upper eyelid edge.")
    assert agree_eye_rim(candidate, direct, direct.model_copy(update={"width": "broad"})) is None
    assert agree_eye_rim(candidate, direct, direct.model_copy(update={"cue": "A colored patch."})) is None
    rim = agree_eye_rim(candidate, direct, direct)
    reading = PhysicalReading(subject="a performer", framing="A tight portrait.", lighting="Soft light.",
                              face=PhysicalFace(eye_visibility="Opaque black ovals.", nose="Matte paint on the nose."),
                              surfaces=[paint])
    detail = FaceSurfaceDetail(eye_rim="Bold bright red eyeliner with wide wings.")
    text, _ = compile_physical(reading, width=640, height=960, eyes=eyes, face_detail=detail, eye_rim=rim)
    assert "A thin red outline hugs the rim of each black eye opening." in text
    assert "An opaque white base with dry black markings." in text
    assert "Opaque black ovals." in text and "Matte paint on the nose." in text
    assert "eyeliner" not in text


def test_sleeve_contact_requires_the_same_hand_corner_and_cuff_in_both_views():
    trace = GestureTrace(part="fingertip", relation="touch", landmark="lower_lip",
                         hand_side="right", segment=[[790, 659], [733, 524]])
    direct = SleeveContactView(actor="index_finger", wrist_side="right", wrist_cover="black_sleeve",
                               point="right_mouth_corner", relation="touches", second_finger="raised",
                               cue="The black sleeve reaches the wrist, and the fingertip touches the mouth corner.")
    mirror = direct.model_copy(update={"wrist_side": "left", "point": "left_mouth_corner"})
    for changed in ({"actor": "held_tool"}, {"wrist_cover": "bare"}, {"point": "lower_lip"}, {"relation": "near"}):
        assert agree_sleeve_contact(trace, direct, mirror.model_copy(update=changed)) is None
    assert agree_sleeve_contact(trace.model_copy(update={"hand_side": "left"}), direct, mirror) is None
    contact = agree_sleeve_contact(trace, direct, mirror)
    assert contact is not None and contact.second_finger is None
    reading = PhysicalReading(
        subject="a performer", framing="A tight portrait.", lighting="Soft light.",
        surfaces=[PhysicalSurface(id="collar", cue="Visible weave.", appearance="A dark fabric collar.")],
        face=PhysicalFace(mouth="Glossy plum lipstick, and a finger with a red-painted nail is touching the lower right lip."),
    )
    text, _ = compile_physical(reading, width=736, height=1308, gesture_trace=trace, sleeve_contact=contact)
    assert "At frame-right the raised wrist emerges from a black sleeve." in text
    assert "index fingertip with a red-painted nail touches the corner of the lips on that same side" in text
    assert "Glossy plum lipstick." in text and "lower right lip" not in text
    assert "below the chin" not in text

    reading.overlap = ("The index finger touches the corner of the mouth while "
                       "the rest of the hand and fingers rest below the chin.")
    rendered, _ = compile_physical(reading, width=736, height=1308, gesture_trace=trace, sleeve_contact=contact)
    assert rendered == text.replace("lips on that same side.", "lips on that same side. The rest of the hand and fingers remain below the chin.")

    confirmed = contact.model_copy(update={"second_finger": "bends_under_chin"})
    rendered, _ = compile_physical(reading, width=736, height=1308, gesture_trace=trace, sleeve_contact=confirmed)
    assert rendered.count("below the chin") == 1 and "The middle finger bends inward below the chin." in rendered

    reading.overlap = "The index finger touches the lips while the other fingers do not rest below the chin."
    rendered, _ = compile_physical(reading, width=736, height=1308, gesture_trace=trace, sleeve_contact=contact)
    assert rendered == text


@pytest.mark.parametrize("matching_pixels", [True, False])
@pytest.mark.parametrize("fail_on_reconstruction", [True, False])
def test_gemini_quota_keeps_primary_backdrop_and_stops_followups(
    monkeypatch, matching_pixels, fail_on_reconstruction,
):
    inventory = {
        "subject": "a woman in a black costume", "crop": "Close portrait.", "composition": "Centered.",
        "source_medium": "Digital illustration", "medium_evidence": "Flat inked contours.",
        "pose": "One finger touches the corner of her lips.", "overlaps": [],
        "lighting": "Red light at frame-left and cyan light at frame-right.",
        "elements": [{"id": "costume", "kind": "other", "appearance": "She wears black fabric.", "material": None}],
        "plain_backdrop": {"is_dark": True, "even": True, "cue": "Empty upper corners behind the hat."},
    }
    reconstruction = {
        "subject": inventory["subject"], "framing": inventory["crop"], "face": None,
        "action": inventory["pose"], "overlap": None,
        "surfaces": [{"id": "costume", "cue": "Black cloth.", "appearance": "She wears black fabric."}],
        "lighting": "Magenta light at frame-left and deep blue light at frame-right.",
    }
    calls = []

    def generate(**options):
        calls.append(options)
        if len(calls) == 1:
            assert "plain_backdrop" in options["system_prompt"]
            return ModelAnswer(json.dumps(inventory), CONFIG["model"])
        assert options["single_attempt"] is False and options["retry_rate_limits"] is False
        if len(calls) == 2 and not fail_on_reconstruction:
            return ModelAnswer(json.dumps(reconstruction), CONFIG["model"])
        response = requests.Response()
        response.status_code = 429
        raise InferenceError("Gemini limit") from requests.exceptions.HTTPError(response=response)

    monkeypatch.setattr(node_scanner._model_client, "generate", generate)
    image = torch.zeros((1, 200, 150, 3))
    if matching_pixels:
        image[:] = torch.tensor([33, 55, 68]) / 255
    prompt, _, meta = FiLOpticScanner.execute(
        config=CONFIG, image=image, scene_map="read:1", **OPTIONS,
    ).result

    assert len(calls) == (2 if fail_on_reconstruction else 3)
    assert ("dark blue-green backdrop" in prompt) == matching_pixels
    assert "Red light at frame-left and cyan light at frame-right." in prompt
    assert bool(meta["scene_map"].get("physical_reconstruction")) != fail_on_reconstruction


def test_split_light_keeps_observed_hues_and_needs_two_matching_dark_margins():
    observed = "Warm reddish-orange light falls across frame-left while cyan light illuminates frame-right."
    estimate = "Vivid magenta light on the left and deep blue light on the right."
    cue = preserve_split_light(observed, estimate)
    assert cue.appearance == observed
    assert preserve_split_light(observed, "Red-orange light on the left and cyan light on the right.") is None
    assert preserve_split_light("Bright red and cyan spotlights.", estimate) is None
    assert preserve_split_light(observed.replace("frame-right", "frame-left"), estimate) is None
    rgb = torch.tensor([33, 55, 67], dtype=torch.uint8).expand(480, 320, 3).clone().numpy()
    assert dark_blue_green_margins(rgb) == ((33, 55, 67), (33, 55, 67))
    rgb[:, 240:, 2] = 160
    assert dark_blue_green_margins(rgb) is None


def test_blue_field_requires_background_color_between_the_lower_margins():
    rgb = torch.tensor([2, 88, 221], dtype=torch.uint8).expand(480, 320, 3).clone().numpy()
    rgb[75:400, 50:275] = [135, 117, 104]
    rgb[400:461, 142:178] = [72, 81, 92]
    assert blue_field_reaches_lower_edge(rgb)
    rgb[400:461, 64:256] = [72, 81, 92]
    assert not blue_field_reaches_lower_edge(rgb)
    rgb[:] = [83, 106, 133]
    assert not blue_field_reaches_lower_edge(rgb)


def test_layout_retains_subject_falloff_when_replacing_the_original_light_description():
    reading = PhysicalReading(
        subject="a performer", framing="A tight portrait.",
        lighting="Soft front light, with shallow depth of field causing the background and lower hand to fall out of focus.",
        surfaces=[PhysicalSurface(id="hat", cue="Velvet nap.", appearance="A velvet hat.")],
    )
    layout = PhotoLayout(lighting="Diffuse light on the face.", background="A dark, out-of-focus background.")
    focus = preserve_subject_focus(layout, reading.lighting)
    assert focus.appearance == "The shallow depth of field softens the lower hand."
    refined = layout.model_copy(update={"subject_focus": focus})
    rendered, _ = compile_physical(reading, width=768, height=1376, photo_layout=refined)
    assert focus.appearance in rendered
    assert layout.lighting.appearance in rendered and layout.background.appearance in rendered
    assert preserve_subject_focus(layout, "Shallow depth of field causing the backdrop to fall out of focus.") is None
    assert preserve_subject_focus(PhotoLayout(), reading.lighting) is None
    assert "subject_focus" not in layout.model_dump()


def test_layout_focus_uses_visible_subject_detail_without_camera_settings():
    layout = PhotoLayout.model_validate({
        "subject_focus": {
            "cue": "The crisp marks on the cheek contrast with blurred collar edges.",
            "appearance": "The cheek stays in focus while the collar falls out of focus.",
        },
    })
    assert preserve_subject_focus(layout, "Cool diffuse light.") == layout.subject_focus
    layout.subject_focus.appearance = "The face stays in focus while only the background is blurred."
    assert preserve_subject_focus(layout, "Cool diffuse light.") is None
    layout.subject_focus.appearance = "An 85 mm lens blurs the collar."
    assert preserve_subject_focus(layout, "Cool diffuse light.") is None


def test_photographic_layout_retains_observed_frame_side_and_drops_inferred_nighttime_sun():
    layout = PhotoLayout.model_validate({
        "lighting": {"cue": "Highlights along the collar.", "appearance": "Soft sunlight illuminates the collar."},
        "background": "Windows glow in the night city.",
        "placements": [
            {"id": "plate", "cue": "A chipped edge at frame-right.", "appearance": "A plate curves around the right shoulder."},
            {"id": "trim", "cue": "Trim on both sides.", "appearance": "Trim rests at the left shoulder."},
        ],
    })
    revised = reconcile_layout(layout)
    assert revised.lighting.appearance == "Soft light illuminates the collar."
    assert revised.background == layout.background
    assert revised.placements[0].appearance == "A plate curves around the shoulder at frame-right."
    assert revised.placements[1] == layout.placements[1]


def test_photographic_layout_does_not_replace_lighting_for_a_luminous_clothing_underlayer():
    layout = PhotoLayout.model_validate({
        "lighting": "Bright blue light from the grid illuminates the face.",
        "background": "Several dim lights dot a dark backdrop.",
        "placements": [
            {"id": "grid", "cue": "An outline at the shirt hem.", "appearance": "The cyan grid follows the torso."},
        ],
    })
    grid = Element(id="grid", kind="interface", appearance="A luminous pattern under the clothing.",
                   material=Material(name="light-emitting surface", cue="A blue glow at the hem."))
    revised = reconcile_layout(layout, [grid])
    assert revised.lighting is None
    assert revised.placements == []
    assert revised.background == layout.background
    sign = grid.model_copy(update={"appearance": "A luminous pattern behind the counter."})
    assert reconcile_layout(layout, [sign]) == layout


@pytest.mark.parametrize(("visibility", "keeps_color"), [
    ("Both eyes are fully visible.", True),
    ("Both eyes are covered by opaque black lenses.", False),
])
def test_physical_reconstruction_keeps_visible_color_and_omits_gaze_under_opaque_lenses(visibility, keeps_color):
    reading = PhysicalReading(
        subject="a film performer", framing="Close up.",
        face=PhysicalFace(gaze="Staring toward the lens.", eye_visibility=visibility),
        surfaces=[PhysicalSurface(id="mask", cue="Matte makeup.", appearance="Soft white face makeup.")],
        lighting="Soft side light.",
    )
    eye = Eye(state="open", iris="amber")
    prompt, _ = compile_physical(reading, width=640, height=960, eyes={"left": eye, "right": eye})

    assert ("amber iris" in prompt) == keeps_color
    assert ("Staring toward the lens." in prompt) == keeps_color
    assert visibility in prompt


def test_face_detail_does_not_inject_eye_emission_into_photographic_prompt():
    reading = PhysicalReading(
        subject="a film performer", framing="Close up.",
        face=PhysicalFace(eye_visibility="Amber irises are visible.", eye_rim="The eyelids have fine dark liner."),
        surfaces=[PhysicalSurface(id="mask", cue="Matte makeup.", appearance="Soft white face makeup.")],
        lighting="Soft side light.",
    )
    detail = FaceSurfaceDetail(eye_rim="Dark strokes around luminous orange eyes.", nose="The nose tip is metallic.")
    prompt, _ = compile_physical(reading, width=640, height=960, face_detail=detail)

    assert "Amber irises are visible." in prompt
    assert "The eyelids have fine dark liner." in prompt
    assert "The nose tip is metallic." in prompt
    assert "luminous orange eyes" not in prompt


@pytest.mark.parametrize(("cue", "expected"), [
    ("Chalky blue texture painted directly onto cracked white skin.", True),
    ("Chalky blue texture on white skin without cracks.", False),
    ("Possibly cracked white skin below the blue pigment.", False),
    ("Cracked blue pigment, intact white skin below it.", False),
])
def test_physical_reconstruction_keeps_wear_on_the_painted_surface(cue, expected):
    reading = PhysicalReading(
        subject="a performer", framing="A tight close-up.", action="A finger touches the lip.",
        surfaces=[
            PhysicalSurface(id="makeup", cue="Blue streaks down the cheeks.",
                            appearance="Blue face paint runs down the white skin."),
            PhysicalSurface(id="armor", cue="Rigid white plating.", appearance="Cracked white armor."),
        ], lighting="Soft side light.",
    )
    element = Element(id="face_paint", kind="graphic", appearance="Blue streaks.",
                      material=Material(name="matte pigment", cue=cue))
    corrected = preserve_surface_finish(reading, [element])
    assert ("cracks remain visible" in corrected.surfaces[0].appearance) is expected
    assert corrected.surfaces[1] == reading.surfaces[1]
    assert corrected.action == reading.action
    assert preserve_surface_finish(corrected, [element]) == corrected


def test_physical_reconstruction_preserves_the_finish_of_a_hard_mask():
    reading = PhysicalReading(
        subject="a performer in a practical mask", framing="A tight close-up.",
        surfaces=[
            PhysicalSurface(id="bare_cheek", cue="Skin to the side of the nose.",
                            appearance="Pale, flawless skin with faint freckles."),
            PhysicalSurface(id="mask", cue="White resin mask shaped like skin.",
                            appearance="Poreless skin texture molded in resin."),
        ], lighting="Soft side light.",
    )
    corrected = preserve_surface_finish(reading, [])
    assert "fine pores" in corrected.surfaces[0].appearance
    assert "faint freckles" in corrected.surfaces[0].appearance
    assert corrected.surfaces[1] == reading.surfaces[1]


@pytest.mark.parametrize(("overlap", "mouth", "keep"), [
    ("A chrome forearm completely covers the mouth.",
     "The lips are obscured by a sleek, reflective silver structure.", False),
    ("A hand covers the corner of the mouth.", "The lips are obscured by a silver robotic structure.", True),
    ("A hand passes the chin without completely covering the mouth.", "The lips are obscured by the hand.", True),
    ("A chrome forearm completely covers the mouth.", "The lips are covered in dark lipstick.", True),
    ("A chrome forearm completely covers the mouth.",
     "The lips are obscured by a chrome part, leaving a visible burgundy corner.", True),
])
def test_face_detail_defers_complete_mouth_occlusion_to_whole_frame(overlap, mouth, keep):
    reading = PhysicalReading(
        subject="a performer", framing="A tight close-up.", overlap=overlap,
        surfaces=[PhysicalSurface(id="arm", cue="Polished chrome.", appearance="Chrome reflects blue light.")],
        lighting="Soft side light.",
    )
    detail = FaceSurfaceDetail(mouth=mouth, nose="A small highlight crosses the bridge.")
    adjusted = reconcile_face_detail(detail, reading)
    assert adjusted.mouth == (mouth if keep else None)
    assert adjusted.nose == detail.nose


@pytest.mark.parametrize(("detail_id", "observed_detail", "keeps_ornament"), [
    ("earrings", "A gold hoop earring is visible near a rigid nose plate.", False),
    ("nose_ring", "No nose ring is visible.", False),
    ("nose_ring", "White pigment catches a highlight.", False),
    ("face_detail", "A silver hoop hangs from the septum.", True),
    ("face_detail", "A tiny silver nostril hoop glints in side light.", True),
])
def test_face_crop_keeps_corroborated_nose_ornaments_and_preserves_makeup(detail_id, observed_detail, keeps_ornament):
    detail = FaceSurfaceDetail(
        nose="The nose has a textured, matte white, weathered surface with a slight freckled appearance "
             "and a delicate ring piercing in the septum.",
        eye_rim="Dark red pigment follows the lid.",
        mouth="Dark lipstick covers the lips.",
    )
    reading = PhysicalReading(
        subject="a performer in stage makeup", framing="Close-up.", lighting="Side light.",
        surfaces=[PhysicalSurface(id="makeup", cue="White texture on the cheek.", appearance="Matte makeup.")],
    )
    scene = EvidenceMap(
        schema_version=3, width=640, height=960, subject="A performer.", crop="Close-up.",
        composition="The performer fills the frame.", source_medium="Illustration.",
        medium_evidence="Painted contours.", lighting=None, pose=None, overlaps=[],
        elements=[Element(id=detail_id, kind="other", appearance=observed_detail, material=None)],
    )
    resolved = reconcile_face_detail(detail, reading, scene)
    if keeps_ornament:
        assert resolved == detail
    else:
        assert resolved.nose == "The nose has a textured, matte white, weathered surface with a slight freckled appearance."
        assert resolved.eye_rim == detail.eye_rim
        assert resolved.mouth == detail.mouth


def test_physical_reading_retains_lost_frame_side_and_background():
    face = PhysicalFace(turn="Forward.", gaze="Toward the lens.")
    reading = PhysicalReading(
        subject="a performer", framing="A tight close-up.", face=face,
        action="Holding a finger at the lower lip.", overlap="The fingertip covers the mouth corner.",
        surfaces=[PhysicalSurface(id="nail", cue="Glossy red nail.", appearance="Glossy red lacquer.")],
        lighting="A red key light falls on the cheeks.",
    )
    scene = EvidenceMap(
        schema_version=3, width=640, height=960, subject="A performer.", crop="Close-up.",
        composition="The performer fills the frame. The background is dark and out of focus.",
        source_medium="Illustration.", medium_evidence="Painted contours.", lighting=None,
        pose="An index finger on her hand at frame-right touches the lower lip.", overlaps=[],
        elements=[Element(id="hand", kind="gesture", appearance="An upturned hand.", material=None)],
    )
    updated = preserve_frame_cues(reading, scene)
    assert updated.action == "The gesturing hand is at frame-right. Holding a finger at the lower lip."
    assert updated.lighting.endswith("The background is dark and out of focus.")
    assert updated.face == reading.face and updated.overlap == reading.overlap

    with_two_hands = scene.model_copy(update={"pose": "Both hands are raised, one hand at frame-right."})
    assert preserve_frame_cues(reading, with_two_hands).action == reading.action
    explicit = reading.model_copy(update={"action": "A hand is already at frame-right.",
                                          "lighting": "A grey backdrop falls into shadow."})
    assert preserve_frame_cues(explicit, scene) == explicit


def test_physical_forearm_trace_keeps_body_lean_separate_from_contact():
    reading = PhysicalReading(
        subject="a performer", framing="Close-up.",
        action="The chin rests on the crossed chrome forearms.",
        surfaces=[PhysicalSurface(id="chrome", cue="The arms reflect a blue field.", appearance="Polished chrome.")],
        lighting="Soft side light.",
    )
    scene = EvidenceMap(
        schema_version=3, width=640, height=960, subject="a performer",
        crop="Close-up.", composition="The performer fills the frame.",
        source_medium="Illustration", medium_evidence=None, lighting=None,
        pose="The figure rests her torso forward with arms crossed over a blue surface.",
        overlaps=[], elements=[Element(id="arms", kind="other", appearance="Two crossed chrome forearms.", material=None)],
    )
    trace = GestureTrace(part="forearm", relation="cover", landmark="mouth_and_chin",
                         segment=[[100, 670], [810, 410]], nose_visible=True)

    updated = preserve_frame_cues(reading, scene)
    prompt, fields = compile_physical(updated, width=640, height=960, gesture_trace=trace)
    posture = {"field": "pose.body_posture", "text": "The upper body leans forward behind the crossed forearms."}
    assert posture in fields[0]
    assert "completely hides the mouth and chin" in prompt
    assert "chin rests on" not in prompt
    assert preserve_frame_cues(updated, scene) == updated
    uncertain = scene.model_copy(update={"pose": "She might rest her torso forward with her arms crossed."})
    assert preserve_frame_cues(reading, uncertain).body_posture is None


@pytest.mark.parametrize(("relation", "cue", "keeps_edge", "keeps_recess"), [
    ("skin_recess", "A skin lip casts a shadow onto the inset metal.", True, True),
    ("surface_mount", "A narrow shadow falls from the plate onto intact skin.", True, False),
    ("garment_opening", "A stitched fabric lip frames the mechanism.", True, False),
    ("unclear", "A dark line runs along the edge.", False, False),
    ("skin_recess", None, False, False),
])
def test_skin_contact_uses_a_visible_cue_before_carrying_depth(relation, cue, keeps_edge, keeps_recess):
    observed = SkinHardwareRead(
        relation=relation, cue=cue, recess="Two tubes sit below the skin edge.",
        attachments="An amber dot sits on one tube.",
    )
    saved = observed.observation()
    if not keeps_edge:
        assert saved is None
        return
    assert saved.edge == cue
    assert (saved.recess == observed.recess) == keeps_recess
    assert saved.attachments == observed.attachments
    assert "relation" not in saved.model_dump()


def test_skin_contact_preserves_the_specific_cue_and_does_not_repeat_it():
    cue = "The plate casts a shadow onto the skin."
    read = SkinHardwareRead(relation="surface_mount", cue=cue, edge="The plate is small.")
    assert read.observation().edge == f"The plate is small. {cue}"
    read.edge = f"The plate is small. {cue}"
    assert read.observation().edge == read.edge


def test_skin_contact_uses_the_inset_trace_when_the_label_disagrees():
    trace = SkinHardware(
        edge="A bare skin lip curves around the shin opening.",
        recess="Two metal pins sit below the skin.",
        attachments="An unseen screw holds the two pins.",
    )
    audit = SkinHardwareRead(
        relation="surface_mount", cue="A brown part appears at the side of the shin.",
        edge="The part lies by the fabric.",
    )
    saved, relation, method = reconcile_skin_read(trace, audit)
    assert (relation, method) == ("skin_recess", "kept_inset_trace")
    assert saved.edge == trace.edge
    assert saved.recess == trace.recess
    assert saved.attachments is None


def test_skin_contact_accepts_the_fabric_rim_and_ignores_speculative_depth():
    trace = SkinHardware(recess="The space beneath the skin is not visible.")
    audit = SkinHardwareRead(
        relation="surface_mount", cue="Straps cross the plate next to the vest seam.",
        edge="A stitched fabric rim surrounds the plate.",
        recess="The plate is below the skin.",
    )
    saved, relation, method = reconcile_skin_read(trace, audit)
    assert (relation, method) == ("garment_opening", "audited")
    assert saved.recess is None
    assert saved.edge.startswith(audit.edge)


def test_local_raw_inventory_normalizes_contact_but_accepts_older_responses():
    response = {
        "subject": "a woman", "crop": None, "composition": "A close portrait.",
        "source_medium": None, "medium_evidence": None, "pose": None, "lighting": None,
        "elements": [{"id": "coat", "kind": "garment", "appearance": "A zippered coat.", "material": None}],
        "overlaps": [],
        "skin_hardware": {
            "relation": "garment_opening", "cue": "The metal is framed by a stitched fabric border.",
            "recess": "The mechanism sits below the skin.",
        },
    }
    observed, _ = parse_inventory(json.dumps(response), "Raw Realism")
    scene = evidence_map(observed, 600, 800)
    assert scene.skin_hardware.edge == response["skin_hardware"]["cue"]
    assert scene.skin_hardware.recess is None
    response["skin_hardware"] = {"recess": "A metal tube sits below the skin edges."}
    old, _ = parse_inventory(json.dumps(response), "Raw Realism")
    assert evidence_map(old, 600, 800).skin_hardware.recess == response["skin_hardware"]["recess"]


@pytest.mark.parametrize("raw", ["{", '{"schema_version":1,"schema_version":2}', "[]", '{"schema_version":2}'])
def test_invalid_scene_maps_fail_clearly(raw):
    with pytest.raises(ValueError, match="Scene Map"):
        parse_scene_json(raw, SceneMap)


def test_field_mapping_has_no_leaks_or_dropped_parts():
    scene = SceneMap.model_validate(SCENE)
    text, paragraphs = compile_scene_map(scene)
    assert "prosthetic" not in text
    assert [item["field"] for item in paragraphs[1]] == [
        "details.finger_bands.observed", "details.implant.observed", "details.implant.skin_boundary",
    ]
    assert " ".join(part["text"] for part in paragraphs[-1]) == SCENE["lighting"]


def test_v3_portrait_uses_eye_visibility_to_control_gaze_and_iris():
    scene = {
        "schema_version": 3, "width": 720, "height": 1280,
        "subject": "a woman", "crop": None, "composition": "A close portrait",
        "source_medium": None, "medium_evidence": None,
        "pose": "Her shoulders are level. Both eyes look directly into the camera.",
        "elements": [
            {"id": "face", "kind": "person", "appearance": "Pale skin, closed eyes, and red lips", "material": None},
            {"id": "left_eye", "kind": "gesture", "appearance": "Eyelashes curl at frame-left", "material": None},
        ],
        "overlaps": [], "lighting": None,
        "portrait": {
            "head": "Her face is turned toward frame-right",
            "gaze": "She looks toward frame-left",
            "left_eye": {"state": "covered", "covering": "a steel visor", "iris": "purple"},
            "right_eye": {"state": "closed"},
        },
    }

    def compile_scene():
        return FiLOpticScanner.execute(
            scene_map=json.dumps({"scene": scene}), **(OPTIONS | {"agent": "Portrait"}),
        ).result[0]

    text = compile_scene()
    assert "Her face is turned toward frame-right." in text
    assert "The eye at frame-left is covered by a steel visor." in text
    assert "The eyelid at frame-right is closed." in text
    assert "looks" not in text and "purple" not in text
    assert "directly into the camera" not in text and "Her shoulders are level." in text
    assert "closed eyes" not in text and "Eyelashes curl at frame-left" not in text
    assert "Pale skin, and red lips" in text
    scene["portrait"]["right_eye"] = {"state": "narrow", "iris": "brown"}
    text = compile_scene()
    assert "She looks toward frame-left." in text
    assert "The eye at frame-right is slightly open, showing a brown iris." in text


def test_v3_saved_junction_ignores_photographic_rewrite_of_a_contact():
    field = "skin_hardware.recess"
    original = "Amber tubes run inside the channel under the skin edges."
    saved = {
        "scene": {
            "schema_version": 3, "width": 1344, "height": 576,
            "subject": "a woman", "crop": None, "composition": "A side view",
            "source_medium": None, "medium_evidence": None, "pose": None,
            "elements": [{"id": "neck", "kind": "person", "appearance": "The neck is in view", "material": None}],
            "overlaps": [], "lighting": None, "skin_hardware": {"recess": original},
        },
        "photographic_treatments": {
            field: {"observation": original, "rendering": "A raised strip covers the neck.", "basis": "a highlight"},
        },
    }
    text, _, metadata = FiLOpticScanner.execute(scene_map=json.dumps(saved), **OPTIONS).result
    assert original in text
    assert "raised strip" not in text
    assert metadata["applied_photographic_treatments"] == []


@pytest.mark.parametrize("medium", ["painting", "photograph"])
def test_light_response_is_bound_to_the_original_scene_and_role(medium):
    scene = EvidenceMap(
        schema_version=3, width=640, height=768, subject="a woman", composition="Central.",
        pose="Her head is tilted.", crop=None, source_medium=medium, medium_evidence=None,
        lighting="Soft daylight.", overlaps=[], elements=[
            Element(id="skin", kind="other", material=None,
                    appearance="Blue makeup follows her cheek. Fine brushstrokes cover the face."),
        ],
    )
    record = {"light_response": {"cue": "Bright pearl beside a dim cheek.",
                                 "rendering": "a reflection catches the pearl. The cheek is rendered with soft shadows."}}
    response = light_response(scene, record)
    assert response.rendering.endswith("The cheek shows soft shadows.")
    saved = StoredSceneMap(scene=scene, photographic_treatments={"light_response": response})
    text, blocks, _ = compile_stored_map(saved, "Raw Realism")
    assert text.count(response.rendering) == 1
    assert any(p["field"] == "photographic.light_response" for p in blocks[0])
    assert "Blue makeup" in text and ("brushstrokes" in text) == (medium == "photograph")
    assert response.rendering not in compile_stored_map(saved, "Portrait")[0]
    saved.scene.lighting = "Bright flash."
    assert response.rendering not in compile_stored_map(saved, "Raw Realism")[0]
    record["light_response"]["rendering"] = "A CGI highlight."
    assert light_response(scene, record) is None
    assert light_response(scene, {}) is None


def test_single_inventory_wrapper_and_uncued_material_label():
    from FiL_Design_ImageMind.common.scanner_scene_map import parse_scene_json

    value = {"schema_version": 3, "width": 768, "height": 768, "subject": "a coat", "crop": None,
             "composition": "Central.", "source_medium": None, "medium_evidence": None, "pose": None,
             "lighting": None, "overlaps": [], "elements": [
                 {"id": "coat", "kind": "other", "appearance": "A coarse blue weave.", "material": "linen"},
             ]}
    normalize = scanner_scene_runtime._normalize_gemini_inventory
    item = parse_scene_json(json.dumps([value]), EvidenceMap, normalize=normalize).elements[0]
    assert item.material is None and "weave" in item.appearance
    with pytest.raises(ValueError):
        parse_scene_json(json.dumps([value, value]), EvidenceMap, normalize=normalize)


@pytest.mark.parametrize("teeth", [True, False, None])
def test_facial_light_preserves_main_read_and_requires_positive_teeth_cue(teeth):
    scene = EvidenceMap(
        schema_version=3, width=512, height=512, subject="a woman", composition="Central.",
        pose="She stands with a slight smile.", portrait={"expression": "A closed-mouth smile."},
        crop=None, source_medium="photograph", medium_evidence=None, lighting="Daylight.",
        elements=[Element(id="helmet", kind="other", appearance="A black helmet.", material=None)], overlaps=[],
    )
    record = {"light_response": {"cue": "Pale stripe.", "rendering": "The helmet reflects a white stripe."}}
    detail = FaceLight(cue="Dimples.", rendering="Soft shadows follow the cheek creases.",
                       smiling_with_teeth=teeth)
    updated = apply_face_light(scene, record, detail)
    assert "helmet" in updated["light_response"]["rendering"]
    assert "cheek" in updated["light_response"]["rendering"]
    assert ("teeth show" in scene.portrait.expression) == bool(teeth)
    assert ("slight" in scene.pose) != bool(teeth)


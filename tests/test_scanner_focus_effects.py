import json

from FiL_Design_ImageMind.common import scanner_scene_runtime as runtime
from FiL_Design_ImageMind.common.scanner_scene_map_profiles import StoredSceneMap
from FiL_Design_ImageMind.nodes.node_scanner import FiLOpticScanner


PERFECT = "Perfect Imperfections"


def _map(*items):
    return StoredSceneMap.model_validate({"scene": {
        "schema_version": 3, "width": 800, "height": 600,
        "subject": "a person", "composition": "A tight portrait.",
        "source_medium": None, "medium_evidence": None, "crop": None, "lighting": "Soft daylight.",
        "pose": "One finger points diagonally up.", "overlaps": [],
        "elements": [{"id": name, "kind": kind, "appearance": text, "material": None}
                     for name, kind, text in items],
    }})


def _run(saved, agent, focus, **kwargs):
    return FiLOpticScanner.execute(
        scene_map_enabled=True, scene_map=saved.model_dump_json(), language="en",
        agent=agent, agent_focus=focus, **kwargs,
    )


def test_texture_focus_preserves_pose_and_complete_fragments_with_positions():
    data = _map(
        ("background", "other", "A plain wall."),
        ("face", "person", "Fine pores on the cheeks."),
        ("hands", "gesture", "The striped fingers show tiny wrinkles."),
        ("implant", "other", "The ends of the implant disappear under the skin."),
    ).model_dump()
    item = data["scene"]["elements"][-1]
    item["material"] = {"name": "Titanium", "cue": "Tiny scratches along the edge."}
    data["positions"] = {"implant": {
        "box": [100, 100, 900, 900], "mirrored_box": [100, 100, 900, 900],
        "observation": item["appearance"],
    }}
    saved = StoredSceneMap.model_validate(data)
    before = saved.model_dump_json()
    opts = dict(model_type="MiniMax H3 Image")
    control, _, original = _run(saved, "Raw Realism", "None", **opts).result
    node = _run(saved, "Raw Realism", PERFECT, **opts)
    result, meta_json, meta = node.result
    blocks = meta["scene_fragments"]
    assert saved.model_dump_json() == before
    assert control.split() != result.split()
    assert sorted(control.split()) == sorted(result.split())
    assert blocks[0] == original["scene_fragments"][0]
    fields = [f["field"] for f in blocks[1]]
    assert fields == ["elements.face.appearance", "elements.hands.appearance", "elements.implant.appearance",
                      "positions.implant", "elements.implant.material.name", "elements.implant.material.cue"]
    effects = runtime.scene_effects(saved, "Raw Realism", PERFECT, **opts)
    assert effects == node.ui["fil_scanner"][0]["scene_effects"] == meta["scene_effects"]
    assert effects == json.loads(meta_json)["scene_effects"]
    assert effects["agent"] == effects["focus"] == "changed"
    assert [cue["field"] for cue in effects["textures"]] == [fields[0], fields[1], fields[-1]]
    assert all(cue["quote"] in result for cue in effects["textures"])


def test_only_current_treatments_and_concrete_texture_cues_count():
    data = _map(
        ("bowl", "product", "The polished surface has no scratches."),
        ("cloth", "garment", "A bright blue fabric."),
    ).model_dump()
    data["photographic_treatments"] = {"elements.cloth.appearance": {
        "observation": "A bright blue fabric.", "rendering": "Two frayed fibres at the hem.", "basis": "Visible threads.",
    }}
    saved = StoredSceneMap.model_validate(data)
    assert runtime.scene_effects(saved, "None", PERFECT, prompt="Small dents") == {
        "agent": "off", "focus": "same", "textures": [],
    }
    effects = runtime.scene_effects(saved, "Raw Realism", PERFECT)
    assert effects["focus"] == "changed"
    assert effects["textures"] == [{"field": "elements.cloth.appearance", "quote": "Two frayed fibres at the hem"}]
    saved.scene.elements[1].appearance = "Crimson fabric."
    assert runtime.scene_effects(saved, "Raw Realism", PERFECT)["textures"] == []


def test_motion_focus_keeps_the_gesture_and_visible_eyes_ahead_of_scene_detail():
    data = _map(("background", "other", "A plain wall.")).model_dump()
    data["scene"]["portrait"] = {
        "head": "The head faces forward.",
        "gaze": "One eye looks toward frame-left.",
        "left_eye": {"state": "narrow"},
        "right_eye": {"state": "covered", "covering": "a hand"},
    }
    saved = StoredSceneMap.model_validate(data)
    text, _, meta = _run(saved, "Portrait", "Emotion & Motion", model_type="MiniMax H3 Image").result
    fields = [entry["field"] for entry in meta["scene_fragments"][1]]
    assert fields == ["pose", "portrait.head", "portrait.gaze", "portrait.left_eye", "portrait.right_eye"]
    assert text.index("One finger points diagonally up.") < text.index("A plain wall.")
    assert text.index("One eye looks toward frame-left.") < text.index("A plain wall.")


def test_effects_compare_final_format_with_other_selector_fixed():
    saved = _map(("face", "person", "Visible freckles."))
    assert runtime.scene_effects(saved, "Portrait", "None") == {
        "agent": "format", "focus": "off", "textures": [],
    }
    # Perfect regroups the single promoted item identically for both agents.
    effects = runtime.scene_effects(saved, "Portrait", PERFECT)
    assert (effects["agent"], effects["focus"]) == ("same", "format")
    tags = runtime.scene_effects(saved, "Portrait", PERFECT, response_format="tags")
    assert (tags["agent"], tags["focus"]) == ("same", "same")
    assert runtime.scene_effects(saved, "City", "None")["agent"] == "same"


def test_all_comparisons_share_direction_and_run_the_final_adapter(monkeypatch):
    style_calls, texts = [], []

    def styles(**kwargs):
        style_calls.append(kwargs)
        return {"photo_style": ("one", "Selected style")}

    def adapt(text, *_args, **_kwargs):
        texts.append(text)
        return "Constant adapter result", {}

    monkeypatch.setattr(runtime._styles, "get_active_styles", styles)
    monkeypatch.setattr(runtime, "post_convert_prompt", adapt)
    saved = _map(("hand", "gesture", "Freckles."))
    effects = runtime.scene_effects(saved, "Raw Realism", "Cinematic", model_type="Krea 2",
                                    style_selections={"photo_style": "Random"}, seed=51,
                                    custom_style="Extra style", prompt="Daybreak")
    assert style_calls == [{"photo_style": "Random", "seed": 51}]
    assert len(set(texts)) == 3
    assert all("Selected style Extra style Daybreak" in text for text in texts)
    assert effects == {"agent": "same", "focus": "same", "textures": []}


def test_legacy_details_keep_their_attachment_and_cap_cues():
    scene = {"schema_version": 1, "subject": "a desk", "framing": "wide", "details": [
        {"id": "room", "observed": "Plain walls."},
        *[{"id": f"item_{i}", "observed": f"Drawer {i}.", "surface": "Worn edges."} for i in range(4)],
    ]}
    saved = StoredSceneMap.model_validate({"scene": scene})
    result, _, meta = _run(saved, "None", PERFECT).result
    assert len(meta["scene_effects"]["textures"]) == 3
    assert result.index("Drawer 2.") < result.index("Plain walls.") < result.index("Drawer 3.")
    assert all(f"Drawer {i}. Worn edges." in result for i in range(4))

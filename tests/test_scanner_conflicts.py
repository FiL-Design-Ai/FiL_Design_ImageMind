import pytest

from FiL_Design_ImageMind.common.scanner_conflicts import scene_conflicts
from FiL_Design_ImageMind.common.scanner_scene_map_profiles import StoredSceneMap


def _map(pose, appearance, subject="a woman"):
    return StoredSceneMap.model_validate({"scene": {
        "schema_version": 3, "width": 600, "height": 800,
        "subject": subject, "composition": "Hands near the chin.",
        "source_medium": None, "medium_evidence": None, "crop": None, "lighting": None,
        "pose": pose, "overlaps": [],
        "elements": [{"id": "hands", "kind": "gesture", "appearance": appearance, "material": None}],
    }})


def test_only_active_photographic_sources_are_reported():
    obj = _map("Raised fingers", "Two bare hands overlap.").model_dump()
    obj["photographic_treatments"] = {"composition": {
        "observation": "Hands near the chin.", "requires": {"pose": "Raised fingers."},
        "rendering": "Two hands covered in black and gray mechanical components.",
        "basis": "Shape",
    }}
    saved = StoredSceneMap.model_validate(obj)
    before = saved.model_dump_json()
    assert scene_conflicts(saved, "Raw Realism") == [{
        "kind": "hands",
        "fields": [
            {"field": "elements.hands.appearance", "quote": "bare hands", "photo": False},
            {"field": "composition", "quote": "hands covered in black and gray mechanical components", "photo": True},
        ],
    }]
    assert not scene_conflicts(saved, "None")
    assert saved.model_dump_json() == before
    saved.scene.pose = "A different pose"
    assert not scene_conflicts(saved, "Raw Realism")


@pytest.mark.parametrize(("pose", "appearance", "kind"), [
    ("The left hand is bare.", "Her gloved left hand is raised.", "hands"),
    ("She wears black gloves.", "Bare hands rest on her chin.", "hands"),
    ("She wears mechanical gloves.", "The fingers are bare.", "hands"),
    ("An index finger extends diagonally.", "All fingers are curled.", "gesture"),
    ("A right hand clenched into a fist.", "Right index finger extended.", "gesture"),
    ("Her face is frontal.", "The face is shown in full profile.", "view"),
])
def test_explicit_opposites(pose, appearance, kind):
    assert [issue["kind"] for issue in scene_conflicts(_map(pose, appearance), "None")] == [kind]


@pytest.mark.parametrize(("pose", "appearance"), [
    ("Bare hands", "Tiny mechanical components lie on the backs of her hands."),
    ("Bare hands", "She isn't wearing gloves."),
    ("Bare fingers", "Gloved hands. The gloves are fingerless."),
    ("The left hand is bare.", "The right hand is gloved."),
    ("A bare hand.", "A gloved hand."),
    ("Frontal light", "Her face is in profile."),
    ("The index finger is extended.", "Other fingers are curled."),
    ("An extended index finger.", "All fingers are curled except the index finger."),
    ("A left hand clenched into a fist.", "Right index finger extended."),
])
def test_compatible_or_ambiguous_phrases(pose, appearance):
    assert not scene_conflicts(_map(pose, appearance), "None")


def test_avoid_assignment_to_different_people():
    assert not scene_conflicts(_map("Bare hands", "Gloved hands", "two women"), "Portrait")


@pytest.mark.parametrize("version", [1, 2])
def test_legacy_detail_address(version):
    scene = {"schema_version": version, "framing": "close", "subject": "a woman",
             "pose": "Gloved hands", "details": [{"id": "hands", "observed": "Bare hands"}]}
    if version == 2:
        scene.update(source_medium=None, medium_evidence=None)
    issues = scene_conflicts(StoredSceneMap.model_validate({"scene": scene}), "None")
    assert issues[0]["fields"][0]["field"] == "details.hands.observed"


@pytest.mark.parametrize(("buried", "raised"), [
    ("The implant edge lies under the skin.", "The edge of the implant sits on top of the skin."),
    ("Skin covers the outer edge of the left cheek implant.", "Left cheek implant’s outer rim is above skin."),
    ("The edge of the implant is embedded beneath intact skin.", "The implant edge rests on the skin surface."),
])
def test_implant_boundary(buried, raised):
    saved = _map(buried, "Empty hands")
    saved.scene.composition = raised
    issue, = scene_conflicts(saved, "None")
    assert issue["kind"] == "implant"
    assert [f["field"] for f in issue["fields"]] == ["pose", "composition"]


@pytest.mark.parametrize("action", [
    "implant goes", "plate sinks", "inset recedes", "plate dips", "implant passes",
])
def test_cheek_boundary_aliases(action):
    saved = _map(f"The edge of the cheek {action} beneath the skin.", "Empty hands")
    saved.scene.composition = "The cheek implant edge rests on top of the skin."
    assert scene_conflicts(saved, "None")[0]["kind"] == "implant"


def test_face_and_hardware_can_describe_the_same_cheek_edge():
    obj = _map("Looking up", "The cheek implant edge rests above the skin.").model_dump()
    elements = obj["scene"]["elements"]
    elements[0]["id"] = "person_face"
    elements.append({**elements[0], "id": "plate_a",
                     "appearance": "The edge of the cheek implant slips under the skin."})
    assert scene_conflicts(StoredSceneMap.model_validate(obj), "None")[0]["kind"] == "implant"
    elements[0]["id"] = "plate_b"
    assert not scene_conflicts(StoredSceneMap.model_validate(obj), "None")


def test_photographic_conflict_resolves_slivers_to_their_site():
    obj = _map("Frontal portrait", "Two metal slivers sit beneath each eye. "
               "The ends of the slivers disappear beneath a fine fold of intact skin. "
               "Small contacts lie in the hand.").model_dump()
    obj["scene"]["elements"][0]["id"] = "components"
    obj["photographic_treatments"] = {"composition": {
        "observation": "Hands near the chin.",
        "rendering": "The ends of the cheek implants rest on top of the skin.",
        "basis": "Contact shadow.",
    }}
    saved = StoredSceneMap.model_validate(obj)
    assert not scene_conflicts(saved, "None")
    issue, = scene_conflicts(saved, "Raw Realism")
    assert issue == {"kind": "implant", "fields": [
        {"field": "elements.components.appearance", "photo": False,
         "quote": "ends of the slivers disappear beneath a fine fold of intact skin"},
        {"field": "composition", "photo": True, "quote": "ends of the cheek implants rest on top of the skin"},
    ]}
    saved.scene.composition = "Raised hands"
    assert not scene_conflicts(saved, "Raw Realism")


@pytest.mark.parametrize(("buried", "other"), [
    ("The implant edge lies under skin.", "The visible center of the implant sits above skin."),
    ("The implant edge lies under skin.", "A highlight on the implant edge sits above skin."),
    ("The implant edge lies under skin.", "The implant edge casts a shadow on the skin."),
    ("The implant edge lies under skin.", "The implant edge is flush with skin."),
    ("The implant edge lies under skin.", "The implant edge does not sit above skin."),
    ("The implant edge lies under skin.", "Another implant edge sits above skin."),
    ("The cheek implant edge lies under skin.", "The hand implant edge sits above skin."),
    ("The left cheek implant edge lies under skin.", "The right cheek implant edge sits above skin."),
    ("The outer implant edge lies under skin.", "The inner implant edge sits above skin."),
    ("Left cheek implant’s outer edge lies under skin.", "Left cheek implant’s inner edge sits above skin."),
    ("The implant end lies under skin.", "The implant rim sits above skin."),
    ("The plate edge lies under skin.", "The implant edge sits above skin."),
    ("The inset edge lies under skin.", "The implant edge sits above skin."),
    ("The edge lies under skin.", "The implant edge sits above skin."),
])
def test_compatible_or_unresolved_implant_descriptions(buried, other):
    saved = _map(buried, "Empty hands")
    saved.scene.composition = other
    assert not scene_conflicts(saved, "None")


_SKIN_OPENING = "A short, narrow opening sits in the bare skin of her upper back just beside a black shoulder strap."
_SKIN_RECESS = "Two ribbed cylinders of the mechanical device sit below the skin surface in the opening."
_GARMENT_DEVICE = (
    "A vertical slit in the back of the woman's black athletic outfit reveals a cylindrical device "
    "with orange interior and metallic ends."
)
_GARMENT_APPEARANCE = "The black athletic outfit has a shoulder strap."


def _skin_garment_map(appearance=_GARMENT_APPEARANCE, *, edge=_SKIN_OPENING, recess=_SKIN_RECESS):
    scene = {
        "schema_version": 3,
        "width": 600,
        "height": 800,
        "subject": "a woman in a black athletic outfit",
        "composition": "Her upper back is visible.",
        "crop": None,
        "source_medium": None,
        "medium_evidence": None,
        "pose": None,
        "lighting": None,
        "overlaps": [],
        "elements": [{"id": "outfit", "kind": "garment", "appearance": appearance, "material": None}],
        "skin_hardware": {"edge": edge, "recess": recess},
    }
    return StoredSceneMap.model_validate({"scene": scene})


def test_skin_garment_conflict_preserves_both_editable_sources():
    saved = _skin_garment_map(_GARMENT_DEVICE)
    before = saved.model_dump_json()
    issue, = scene_conflicts(saved, "None")
    assert issue["kind"] == "skin_garment"
    fields = {source["field"]: source for source in issue["fields"]}
    assert len(fields) == len(issue["fields"]) == 2
    garment = fields.pop("elements.outfit.appearance")
    skin_field, = fields
    assert skin_field in {"skin_hardware.edge", "skin_hardware.recess"}
    skin = fields[skin_field]
    original = getattr(saved.scene.skin_hardware, skin_field.rsplit(".", 1)[-1])
    assert skin["quote"] and skin["quote"].casefold() in original.casefold()
    assert garment["quote"] and garment["quote"].casefold() in _GARMENT_DEVICE.casefold()
    assert skin["photo"] is False
    assert garment["photo"] is False
    assert saved.model_dump_json() == before


def test_skin_garment_conflict_can_be_inside_the_typed_skin_block():
    saved = _skin_garment_map()
    saved.scene.skin_hardware.attachments = _GARMENT_DEVICE
    issue, = scene_conflicts(saved, "Raw Realism")
    assert issue["kind"] == "skin_garment"
    fields = {source["field"] for source in issue["fields"]}
    assert "skin_hardware.attachments" in fields
    assert fields & {"skin_hardware.edge", "skin_hardware.recess"}


def test_skin_garment_conflict_reports_the_active_photographic_phrase():
    obj = _skin_garment_map().model_dump()
    obj["photographic_treatments"] = {"elements.outfit.appearance": {
        "observation": _GARMENT_APPEARANCE,
        "rendering": _GARMENT_DEVICE,
        "basis": "The material border is dark.",
    }}
    saved = StoredSceneMap.model_validate(obj)
    assert not scene_conflicts(saved, "None")
    issue, = scene_conflicts(saved, "Raw Realism")
    assert issue["kind"] == "skin_garment"
    garment = next(source for source in issue["fields"] if source["field"] == "elements.outfit.appearance")
    assert garment["photo"] is True
    assert garment["quote"] and garment["quote"].casefold() in _GARMENT_DEVICE.casefold()
    saved.scene.elements[0].appearance = "The black athletic outfit has narrow straps."
    assert not scene_conflicts(saved, "Raw Realism")


@pytest.mark.parametrize("appearance", [
    "The shoulder strap runs beside the opening in her skin.",
    "A vertical cutout in the back of the outfit reveals bare skin.",
    "The same cylindrical device in the skin recess is visible through an aligned cutout in the garment.",
    "A vertical slit in the back of the outfit does not contain a cylindrical device.",
    "A vertical slit in the back of the outfit may reveal a cylindrical device.",
    "A slit in the garment at her chest reveals a cylindrical device.",
    "Another cylindrical device is sewn into a cutout in the back of her outfit.",
    "A slit in the black outfit reveals a cylindrical device.",
])
def test_skin_garment_check_ignores_compatible_or_ambiguous_details(appearance):
    assert not scene_conflicts(_skin_garment_map(appearance), "Raw Realism")


def test_skin_garment_check_does_not_pair_opposite_sides():
    saved = _skin_garment_map(
        "A slit in the black outfit on the right side of her back reveals a cylindrical device.",
        edge="A narrow opening sits in the bare skin on the left side of her upper back.",
    )
    assert not scene_conflicts(saved, "Raw Realism")


@pytest.mark.parametrize(("verb", "expected"), [("reveals", []), ("houses", ["skin_garment"])])
def test_skin_garment_alignment_from_overlay_distinguishes_visibility_and_placement(verb, expected):
    saved = _skin_garment_map(f"A slit in the outfit on her upper back {verb} a cylindrical device.")
    saved.scene.skin_hardware.overlay = "The cutout in the garment lines up with the opening beneath it."
    assert [issue["kind"] for issue in scene_conflicts(saved, "Raw Realism")] == expected


def test_skin_garment_check_ignores_a_real_garment_cutout_without_a_skin_recess():
    saved = _skin_garment_map(_GARMENT_DEVICE, edge="The skin around the outfit slit is intact.", recess=None)
    assert not scene_conflicts(saved, "Raw Realism")
    saved.scene.skin_hardware = None
    assert not scene_conflicts(saved, "Raw Realism")

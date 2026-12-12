import numpy as np

from FiL_Design_ImageMind.common import moss_mask_refinement as refinement


class Predictor:
    def __init__(self, masks, scores):
        self.masks = np.asarray(masks)
        self.scores = np.asarray(scores)

    def set_image(self, frame):
        self.frame = frame

    def predict(self, **_kwargs):
        return self.masks, self.scores, None


def test_mask_refinement_rejects_background_and_preserves_text():
    frame = np.zeros((80, 120, 3), dtype=np.uint8)
    subject = np.zeros(frame.shape[:2], dtype=bool)
    subject[16:48, 24:60] = True
    background = np.ones_like(subject)
    predictor = Predictor([background, subject], [1.05, 0.95])
    text = {"label": "text", "text": "TITLE", "bbox": [55, -40, 60, 20]}
    items = [{"label": "object", "bbox": [-40, -70, 0, 0]}, text.copy()]

    assert refinement._refine_items(items, frame, predictor, 240, 160) == 1
    assert items[0]["bbox"] == [-48, -72, 16, 0]
    assert items[1] == text


def test_mask_refinement_retains_original_box_on_low_confidence():
    frame = np.zeros((80, 120, 3), dtype=np.uint8)
    predictor = Predictor([np.ones(frame.shape[:2], dtype=bool)], [0.6])
    item = {"label": "object", "bbox": [-20, -30, 5, 10]}
    original = item.copy()
    assert refinement._refine_items([item], frame, predictor, 120, 80) == 0
    assert item == original


def test_distinct_items_cannot_collapse_onto_the_same_mask(monkeypatch):
    monkeypatch.setattr(refinement, "_refine_box", lambda *_: (20, 20, 60, 90))
    frame = np.zeros((80, 120, 3), dtype=np.uint8)
    items = [
        {"label": "object", "bbox": [-20, -40, 10, -10]},
        {"label": "object", "bbox": [-20, 0, 10, 30]},
    ]
    original = [item.copy() for item in items]
    assert refinement._refine_items(items, frame, Predictor([], []), 120, 80) == 0
    assert items == original


def test_overlapping_items_reject_a_mask_that_covers_both_subject_centers():
    frame = np.zeros((80, 120, 3), dtype=np.uint8)
    left = np.zeros(frame.shape[:2], dtype=bool)
    left[18:65, 20:64] = True
    right = np.zeros_like(left)
    right[28:61, 55:106] = True
    predictor = Predictor([left | right, left, right], [1.05, 0.95, 0.93])
    items = [
        {"label": "object", "bbox": [-15, -34, 15, 0]},
        {"label": "object", "bbox": [-8, 4, 15, 38]},
    ]
    assert refinement._refine_items(items, frame, predictor, 120, 80) == 2
    assert [item["bbox"] for item in items] == [[-22, -40, 25, 4], [-12, -5, 21, 46]]


def test_refinement_is_optional_without_the_checkpoint():
    layout = '{"items":[]}'
    assert refinement.refine_moss_reference_layout(layout, None, 0, 120, 80, None) == (
        layout, {"status": "checkpoint_unavailable", "refined": 0},
    )

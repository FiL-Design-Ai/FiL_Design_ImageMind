"""Cache fingerprint behavior for 🕵️ Optic Scanner."""
from __future__ import annotations

import torch

from FiL_Design_ImageMind.nodes.node_scanner import FiLOpticScanner


def test_fingerprint_is_stable_for_identical_image_content():
    image = torch.zeros((2, 16, 16, 3))

    assert FiLOpticScanner.fingerprint_inputs(image=image) == FiLOpticScanner.fingerprint_inputs(
        image=image.clone(),
    )


def test_fingerprint_changes_when_pixels_outside_the_old_sample_change():
    image = torch.zeros((2, 16, 16, 3))
    changed = image.clone()
    changed[1, 10, 10, 2] = 1

    assert FiLOpticScanner.fingerprint_inputs(image=image) != FiLOpticScanner.fingerprint_inputs(
        image=changed,
    )

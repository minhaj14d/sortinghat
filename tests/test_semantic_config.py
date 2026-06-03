from __future__ import annotations

from sortinghat.semantic import load_semantic_label_config


def test_load_semantic_labels_from_defaults():
    names, thresholds, global_t = load_semantic_label_config()
    assert "Work" in names
    assert len(names) == len(thresholds)
    assert global_t == 0.35

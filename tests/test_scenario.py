"""S3 yol çalışması: kapanacak şeritlerin seçimi."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services" / "sumo_bridge"))
from scenario import closure_lanes  # noqa: E402

AP = {"K2": {"approaches": {"K2_SE": {"edges": ["e1", "e0"], "lanes": ["e1_0", "e1_1", "e1_2", "e0_0"]}}}}


def test_right_side_closes_lowest_index_lanes():
    assert closure_lanes({"approach": "K2_SE", "lanes": 1, "side": "right"}, AP) == (["e1_0"], ["e1_1", "e1_2"])


def test_left_side_closes_highest_index_lanes():
    assert closure_lanes({"approach": "K2_SE", "lanes": 2, "side": "left"}, AP) == (["e1_1", "e1_2"], ["e1_0"])


def test_cannot_close_whole_road_or_unknown_approach():
    with pytest.raises(ValueError):
        closure_lanes({"approach": "K2_SE", "lanes": 3}, AP)
    with pytest.raises(ValueError):
        closure_lanes({"approach": "K9_N", "lanes": 1}, AP)

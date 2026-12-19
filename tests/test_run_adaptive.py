"""scripts/run_adaptive.py: deney matrisi ve sonuç tablosu."""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from run_adaptive import merge_rows, plan_runs  # noqa: E402

CFG = yaml.safe_load((ROOT / "config/experiments.yaml").read_text(encoding="utf-8"))


def test_full_matrix_has_nine_unique_runs():
    ids = [r["run_id"] for r in plan_runs(CFG, "adaptive", None, None)]
    assert len(ids) == len(set(ids)) == 9
    assert ids[0] == "S1_adaptive_seed1"


def test_selection():
    assert [r["run_id"] for r in plan_runs(CFG, "fixed", ["S2"], [3])] == ["S2_fixed_seed3"]


def test_unknown_scenario_is_rejected():
    with pytest.raises(ValueError, match="S9"):
        plan_runs(CFG, "adaptive", ["S1", "S9"], None)


def test_rerun_replaces_only_its_own_row():
    old = [{"run_id": "b", "records": "1"}, {"run_id": "a", "records": "2"}]
    assert merge_rows(old, [{"run_id": "b", "records": "9"}]) == [
        {"run_id": "a", "records": "2"}, {"run_id": "b", "records": "9"}]

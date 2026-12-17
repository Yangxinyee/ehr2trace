"""UNIT_HOMOGENEOUS_PER_CODE tells a mix of units from a missing unit and from a respelling.

On the MIMIC-IV demonstration subset the check failed on five codes, and on none of them
because the converter had done something wrong: two were a placeholder (`N/A`) beside a
real unit, one was two spellings of one logged copy number, and two are analytes MIMIC-IV
reports under two conventions. A check that always fails hides the failure that matters.
Placeholders and respellings no longer count, and a dataset declares the genuine mixes
with a bound, past which the check fails again.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from ehr2trace.config import DatasetConfig
from ehr2trace.paths import WorkLayout
from ehr2trace.validate import CHECKS, Layers

CHECK = dict(CHECKS)["UNIT_HOMOGENEOUS_PER_CODE"][0]


def config(declared: dict | None = None) -> DatasetConfig:
    return DatasetConfig.model_validate({
        # the dataset id selects reference/units/mimiciv.csv, which declares `N/A` not a unit
        "dataset_id": "mimiciv",
        "identity": {"person_key": "PID"},
        "partitions": [{"id": "p1", "dir": "p1"}],
        "time": {"timezone_assumption": "UTC"},
        "sources": {"s": {
            "adapter": "parquet", "shape": "point_event", "event_kind": "measurement",
            "fields": {"person_id": {"from": ["PID"]}, "event_time": {"from": ["T"]}, "source_code": {"from": ["K"]}},
        }},
        "validation": {"unit_mix_expected": declared or {}},
    })


def build(tmp_path: Path, rows: list[tuple[str, str, int]]) -> WorkLayout:
    layout = WorkLayout(root=tmp_path / "work" / "mimiciv", dataset_id="mimiciv").ensure()
    codes, units = [], []
    for code, unit, n in rows:
        codes += [code] * n
        units += [unit] * n
    pl.DataFrame({
        "event_id": [f"e{i}" for i in range(len(codes))],
        "event_kind": ["measurement"] * len(codes),
        "code_system": ["SOURCE"] * len(codes),
        "source_code": codes,
        "unit_source": units,
        "unit_normalized": [None] * len(codes),
    }, schema_overrides={"unit_normalized": pl.String}).write_parquet(layout.canonical_path("events"))
    return layout


def test_a_placeholder_beside_a_unit_is_not_a_mix(tmp_path):
    result = CHECK(Layers.load(config(), build(tmp_path, [("A", "mg/dL", 60), ("A", "N/A", 40)])))
    assert result.passed, result.detail


def test_two_spellings_of_one_unit_are_not_a_mix(tmp_path):
    result = CHECK(Layers.load(config(), build(tmp_path, [("B", "U/L", 50), ("B", "[U]/L", 50)])))
    assert result.passed, result.detail


def test_an_undeclared_mix_still_fails(tmp_path):
    result = CHECK(Layers.load(config(), build(tmp_path, [("C", "g/dL", 50), ("C", "%", 50)])))
    assert not result.passed
    assert "C" in result.detail


@pytest.mark.parametrize("bound,passes", [(0.6, True), (0.3, False)])
def test_a_declared_mix_passes_only_within_its_bound(tmp_path, bound, passes):
    declared = {"C": {"max_share": bound, "reason": "two reporting conventions"}}
    result = CHECK(Layers.load(config(declared), build(tmp_path, [("C", "g/dL", 55), ("C", "%", 45)])))
    assert result.passed is passes, result.detail
    entry = next(m for m in result.metrics["mixed"] if m["source_code"] == "C")
    assert entry["second_family_share"] == 0.45 and entry["declared_max_share"] == bound

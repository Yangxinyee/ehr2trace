"""Which time MEDS `time` carries, and what an as-of view filters on.

MIMIC-IV-MEDS and the MEDS-DEV task extraction read `time` as the moment information
became available. Releases before 0.8.0 wrote the occurrence there and kept the
availability in an extension column, so a standard tool that cut a history at a
prediction time admitted results that had not been reported yet. These tests hold the
default (`time` is the availability, `occurrence_time` the occurrence), the escape
hatch (`meds.time_clock: occurrence`), and the as-of view under both.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl
import pytest

import meds as meds_spec
from ehr2trace.config import load_dataset_config
from ehr2trace.meds import as_of_view, build_meds, utc_naive
from ehr2trace.validate import CHECKS, Layers
from tests.integration.test_generic_ehr_pipeline import CONFIG, run_pipeline

CUTOFF = datetime(2021, 5, 29, 6, 30)


def _config(clock: str):
    cfg = load_dataset_config(CONFIG)
    return cfg.model_copy(update={"meds": cfg.meds.model_copy(update={"time_clock": clock})})


def _build(tmp_path_factory, monkeypatch, clock: str):
    monkeypatch.delenv("OMOP_VOCAB_DIR", raising=False)
    layout = run_pipeline(tmp_path_factory.mktemp(f"clock-{clock}"), workers=1)
    build_meds(_config(clock), layout)
    frame = pl.read_parquet(sorted((layout.meds_dir / meds_spec.data_subdirectory).rglob("*.parquet")))
    return layout, frame


@pytest.fixture(scope="module")
def monkeypatch_module():
    with pytest.MonkeyPatch.context() as patch:
        yield patch


@pytest.fixture(scope="module")
def available(tmp_path_factory, monkeypatch_module):
    return _build(tmp_path_factory, monkeypatch_module, "available")


@pytest.fixture(scope="module")
def occurrence(tmp_path_factory, monkeypatch_module):
    return _build(tmp_path_factory, monkeypatch_module, "occurrence")


def test_time_is_the_availability_and_occurrence_time_the_event(available):
    _layout, frame = available
    timed = frame.filter(pl.col("occurrence_time").is_not_null())
    assert timed.height > 0
    assert timed["time"].null_count() == 0
    assert timed.filter(pl.col("time") < pl.col("occurrence_time")).height == 0
    reported_later = timed.filter(pl.col("time") > pl.col("occurrence_time"))
    assert reported_later.height > 0, "the fixture must hold a result reported after it was drawn"
    # the deprecated column still carries the availability, for one release
    assert timed.filter(pl.col("available_time") != pl.col("time")).height == 0


def test_static_rows_stay_untimed(available):
    _layout, frame = available
    static = frame.filter(pl.col("occurrence_time").is_null())
    assert static.height > 0
    assert static["time"].null_count() == static.height


def test_rows_are_ordered_by_the_published_time(available):
    _layout, frame = available
    for _subject, rows in frame.group_by("subject_id", maintain_order=True):
        times = rows["time"].to_list()
        timed = [t for t in times if t is not None]
        assert timed == sorted(timed)
        assert times[: len(times) - len(timed)] == [None] * (len(times) - len(timed))


def test_the_occurrence_clock_restores_the_previous_layout(available, occurrence):
    _l1, new = available
    _l2, old = occurrence
    assert old.filter(pl.col("time") != pl.col("occurrence_time")).height == 0
    key = ["event_id"]
    joined = new.select(key + ["time"]).join(old.select(key + ["available_time"]), on=key)
    assert joined.height == new.height
    # the availability is the same instant whichever column carries it
    assert joined.filter(pl.col("time") != pl.col("available_time")).height == 0


@pytest.mark.parametrize("which", ["available", "occurrence"])
def test_an_as_of_view_hides_what_was_not_yet_reported_under_either_clock(which, request):
    layout, frame = request.getfixturevalue(which)
    metadata = json.loads((layout.meds_dir / meds_spec.dataset_metadata_filepath).read_text())
    assert metadata["time_clock"] == which
    view = as_of_view(layout, CUTOFF)
    hidden = frame.filter((pl.col("occurrence_time") <= CUTOFF) & (pl.col("available_time") > CUTOFF))
    assert hidden.height > 0
    assert not set(hidden["event_id"].to_list()) & set(view["event_id"].to_list())
    assert view.filter(pl.col("available_time") > CUTOFF).height == 0


def test_an_as_of_view_takes_a_zoned_prediction_time(available):
    layout, _frame = available
    naive = as_of_view(layout, CUTOFF)
    for zone in ("UTC", "America/New_York", "Asia/Tokyo"):
        zoned = CUTOFF.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(zone))
        assert as_of_view(layout, zoned)["event_id"].to_list() == naive["event_id"].to_list()
    # one second earlier in a zone is one second earlier in UTC
    earlier = (CUTOFF - timedelta(seconds=1)).replace(tzinfo=timezone.utc).astimezone(ZoneInfo("Asia/Tokyo"))
    assert utc_naive(earlier) == CUTOFF - timedelta(seconds=1)


@pytest.mark.parametrize("which", ["available", "occurrence"])
def test_the_availability_check_passes_under_either_clock(which, request):
    layout, _frame = request.getfixturevalue(which)
    check, _slow = dict(CHECKS)["MEDS_AVAILABILITY_PREVENTS_LEAKAGE"]
    result = check(Layers.load(_config(which), layout))
    assert result.passed, result.detail
    by_source = result.metrics["assumed_by_source"]
    assert by_source and all(0.0 <= s["assumed_share"] <= 1.0 for s in by_source.values())
    assert sum(s["availability_assumed"] for s in by_source.values()) == result.metrics["availability_assumed"]

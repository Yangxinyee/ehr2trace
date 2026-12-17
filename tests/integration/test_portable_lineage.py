"""Published lineage names no directory of the machine that converted the data.

Before 0.8.0 every source-layer row carried its input's absolute path, so a published
table told a reader where the converting machine kept the export, and the same delivery
read from two directories gave two different tables. The path is now recorded relative
to the partition directory; the absolute one stays in the local run report.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import duckdb
import polars as pl

from ehr2trace.config import load_dataset_config
from ehr2trace.ingest import portable_path
from ehr2trace.meds import build_meds
from ehr2trace.omop import build_omop
from tests.integration import test_generic_ehr_pipeline as pipeline


def _source_rows(layout) -> pl.DataFrame:
    files = sorted(layout.source_dir.rglob("*.parquet"))
    assert files
    return pl.concat([pl.read_parquet(f, columns=["source_row_id", "source_file"]) for f in files])


def _convert_from(tmp_path: Path, name: str, monkeypatch):
    data = tmp_path / name / "export"
    shutil.copytree(pipeline.FIXTURE, data)
    monkeypatch.setattr(pipeline, "FIXTURE", data)
    monkeypatch.delenv("OMOP_VOCAB_DIR", raising=False)
    layout = pipeline.run_pipeline(tmp_path / name / "work", workers=1)
    cfg = load_dataset_config(pipeline.CONFIG)
    build_omop(cfg, layout, vocabulary_dir=None)
    build_meds(cfg, layout, vocabulary_dir=None)
    return data, layout


def test_portable_path_is_relative_to_the_root(tmp_path):
    root = tmp_path / "part"
    (root / "sub").mkdir(parents=True)
    assert portable_path(root / "sub" / "a.csv", root) == "sub/a.csv"
    assert portable_path(tmp_path / "elsewhere.csv", root) == "elsewhere.csv"


def test_lineage_is_the_same_from_two_directories(tmp_path, monkeypatch):
    first_data, first = _convert_from(tmp_path, "one", monkeypatch)
    second_data, second = _convert_from(tmp_path, "two", monkeypatch)
    a, b = _source_rows(first), _source_rows(second)
    for data, rows in ((first_data, a), (second_data, b)):
        files = rows["source_file"].unique().to_list()
        assert files and not any(os.path.isabs(f) or str(data) in f for f in files), files
    assert a.sort("source_row_id").equals(b.sort("source_row_id"))
    for layout, data in ((first, first_data), (second, second_data)):
        con = duckdb.connect(str(layout.omop_dir / "omop.duckdb"), read_only=True)
        try:
            input_files, notes = con.execute("SELECT input_files, notes FROM etl_audit.run").fetchone()
        finally:
            con.close()
        assert not os.path.isabs(input_files)
        for text in (input_files, notes or ""):
            assert str(data) not in text and str(layout.root) not in text
    # the cache addresses do not name the directory either: a work tree moved elsewhere
    # reuses what it built instead of rebuilding it
    def addresses(layout):
        return sorted(p.relative_to(layout.root).as_posix() for p in layout.canonical_dir.glob("buckets/*/*"))
    assert addresses(first) and addresses(first) == addresses(second)
    # nor do the build reports shipped with the OMOP and MEDS layers
    for layout, data in ((first, first_data), (second, second_data)):
        for report in (layout.omop_dir / "build_report.json", layout.meds_dir / "build_report.json"):
            text = report.read_text(encoding="utf-8")
            leaks = sorted(k for k, v in json.loads(text).items() if str(data) in str(v) or str(layout.root) in str(v))
            assert not leaks, (report.parent.name, leaks)

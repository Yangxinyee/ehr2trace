"""The MIMIC-IV preparation end to end, on a handful of fabricated rows.

Three properties that releases before 0.8.0 lacked:

* every output is written in one row order, so the row numbers the converter's lineage
  ids count do not depend on how the engine's threads finished;
* an ICD procedure row carries its admission's discharge time, when the code became
  available;
* a prescription row carries the later of its start and its pharmacy order's entry,
  and nothing where the order has no pharmacy row.
"""

from __future__ import annotations

import csv
import gzip
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from ehr2trace.config import load_dataset_config
from ehr2trace.prepare.mimiciv import build

REPO = Path(__file__).resolve().parents[2]

ADMISSIONS = ["subject_id", "hadm_id", "admittime", "dischtime", "deathtime", "admission_type",
              "admission_location", "discharge_location", "insurance", "language",
              "marital_status", "race", "edregtime", "edouttime", "hospital_expire_flag"]
PRESCRIPTIONS = ["subject_id", "hadm_id", "pharmacy_id", "poe_id", "starttime", "stoptime",
                 "drug_type", "drug", "formulary_drug_cd", "gsn", "ndc", "prod_strength",
                 "dose_val_rx", "dose_unit_rx", "route", "doses_per_24_hrs"]
PHARMACY = ["subject_id", "hadm_id", "pharmacy_id", "poe_id", "starttime", "stoptime",
            "medication", "proc_type", "status", "entertime", "verifiedtime", "route",
            "frequency", "dispensation", "fill_quantity"]


def write(path: Path, header: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", newline="") as fh:
        out = csv.DictWriter(fh, fieldnames=header)
        out.writeheader()
        for row in rows:
            out.writerow({k: row.get(k, "") for k in header})


@pytest.fixture()
def delivery(tmp_path: Path) -> Path:
    hosp = tmp_path / "mimic" / "hosp"
    # rows deliberately out of order
    write(hosp / "admissions.csv.gz", ADMISSIONS, [
        {"subject_id": "20", "hadm_id": "200", "admittime": "2150-03-01 08:00:00", "dischtime": "2150-03-09 14:30:00"},
        {"subject_id": "10", "hadm_id": "100", "admittime": "2150-01-01 08:00:00", "dischtime": "2150-01-05 11:00:00"},
    ])
    write(hosp / "d_icd_procedures.csv.gz", ["icd_code", "icd_version", "long_title"], [
        {"icd_code": "0DTJ4ZZ", "icd_version": "10", "long_title": "Resection of appendix"},
    ])
    write(hosp / "procedures_icd.csv.gz", ["subject_id", "hadm_id", "seq_num", "chartdate", "icd_code", "icd_version"], [
        {"subject_id": "20", "hadm_id": "200", "seq_num": "1", "chartdate": "2150-03-02", "icd_code": "0DTJ4ZZ", "icd_version": "10"},
        {"subject_id": "10", "hadm_id": "100", "seq_num": "1", "chartdate": "2150-01-02", "icd_code": "0DTJ4ZZ", "icd_version": "10"},
    ])
    write(hosp / "prescriptions.csv.gz", PRESCRIPTIONS, [
        # entered after it starts: available at entry
        {"subject_id": "20", "hadm_id": "200", "pharmacy_id": "9", "starttime": "2150-03-02 08:00:00", "drug_type": "MAIN", "drug": "Heparin", "ndc": "1"},
        # entered before it starts: available at start
        {"subject_id": "10", "hadm_id": "100", "pharmacy_id": "7", "starttime": "2150-01-02 12:00:00", "drug_type": "MAIN", "drug": "Aspirin", "ndc": "2"},
        # no pharmacy row
        {"subject_id": "10", "hadm_id": "100", "pharmacy_id": "8", "starttime": "2150-01-03 09:00:00", "drug_type": "MAIN", "drug": "Insulin", "ndc": "3"},
    ])
    write(hosp / "pharmacy.csv.gz", PHARMACY, [
        {"subject_id": "20", "hadm_id": "200", "pharmacy_id": "9", "starttime": "2150-03-02 08:00:00", "medication": "Heparin", "entertime": "2150-03-02 09:15:00"},
        {"subject_id": "10", "hadm_id": "100", "pharmacy_id": "7", "starttime": "2150-01-02 12:00:00", "medication": "Aspirin", "entertime": "2150-01-02 10:00:00"},
    ])
    return tmp_path / "mimic"


def rows(out: Path, name: str) -> list[dict]:
    return pq.read_table(out / f"{name}.parquet").to_pylist()


def test_procedures_carry_the_discharge_time(delivery, tmp_path):
    out = tmp_path / "out"
    build(delivery, None, None, out, threads=2, memory_limit="1GB")
    by_hadm = {r["hadm_id"]: r for r in rows(out, "procedures_icd10")}
    assert by_hadm["100"]["hadm_dischtime"] == "2150-01-05 11:00:00"
    assert by_hadm["200"]["hadm_dischtime"] == "2150-03-09 14:30:00"
    assert by_hadm["100"]["chartdate"] == "2150-01-02"


def test_a_prescription_is_available_once_entered_and_started(delivery, tmp_path):
    out = tmp_path / "out"
    build(delivery, None, None, out, threads=2, memory_limit="1GB")
    by_order = {r["pharmacy_id"]: r for r in rows(out, "prescriptions")}
    assert by_order["9"]["order_available_time"] == "2150-03-02 09:15:00"
    assert by_order["7"]["order_available_time"] == "2150-01-02 12:00:00"
    assert by_order["8"]["order_available_time"] is None
    assert by_order["9"]["pharmacy_entertime"] == "2150-03-02 09:15:00"


def test_every_output_is_sorted_and_the_same_whatever_the_threads(delivery, tmp_path):
    one, many = tmp_path / "one", tmp_path / "many"
    build(delivery, None, None, one, threads=1, memory_limit="1GB")
    build(delivery, None, None, many, threads=4, memory_limit="1GB")
    outputs = sorted(p.name for p in one.glob("*.parquet"))
    assert {"admissions.parquet", "procedures_icd10.parquet", "prescriptions.parquet", "pharmacy.parquet"} <= set(outputs)
    for name in outputs:
        table = pq.read_table(one / name)
        records = table.to_pylist()
        key = [tuple("" if v is None else str(v) for v in r.values()) for r in records]
        assert key == sorted(key), f"{name} is not in sorted order"
        assert (one / name).read_bytes() == (many / name).read_bytes(), name


def test_the_config_reads_the_new_availability_columns():
    cfg = load_dataset_config(REPO / "datasets" / "mimiciv.yaml")
    for source in ("procedures_icd9", "procedures_icd10"):
        assert cfg.sources[source].fields["available_time"].from_ == ["hadm_dischtime"]
        assert cfg.sources[source].fields["event_time"].from_ == ["chartdate"]
    for source in ("prescriptions", "prescriptions_named"):
        assert cfg.sources[source].fields["available_time"].from_ == ["order_available_time"]
        assert cfg.sources[source].fields["event_time"].from_ == ["starttime"]


# -- an installed package runs the preparation and finds its configuration ---------


def test_the_preparation_runs_as_a_command(delivery, tmp_path):
    from typer.testing import CliRunner

    from ehr2trace.cli import app

    out = tmp_path / "prepared" / "mimiciv"
    result = CliRunner().invoke(app, ["prepare", "mimiciv", "--mimic-root", str(delivery), "--out", str(out),
                                      "--threads", "2", "--memory-limit", "1GB"])
    assert result.exit_code == 0, result.output
    assert (out / "prescriptions.parquet").exists() and (out / "prepare_manifest.json").exists()


def test_a_checkout_style_config_path_falls_back_to_the_shipped_copy(tmp_path, monkeypatch):
    import ehr2trace.config as config_module

    shipped = tmp_path / "site-packages" / "datasets"
    shipped.mkdir(parents=True)
    (shipped / "mimiciv.yaml").write_text((REPO / "datasets" / "mimiciv.yaml").read_text(encoding="utf-8"))
    monkeypatch.setattr(config_module, "resource_dir", lambda name: shipped)
    elsewhere = tmp_path / "anywhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert config_module.find_dataset_config("datasets/mimiciv.yaml") == shipped / "mimiciv.yaml"
    assert config_module.find_dataset_config("mimiciv") == shipped / "mimiciv.yaml"
    with pytest.raises(config_module.ConfigError):
        config_module.find_dataset_config("datasets/nonexistent.yaml")

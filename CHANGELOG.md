# Changelog

All notable changes to EHR2Trace are recorded here. Versions follow
[semantic versioning](https://semver.org/).

## 0.8.0 (2026-12-17)

The MEDS time columns change meaning, and MIMIC-IV conversions publish different
availability times and lineage ids. A layer written by 0.7 is not comparable row for row
with one written by 0.8; rebuild it.

**Upgrading from 0.7:** rebuild the MEDS layer. Code that filtered on `available_time`
should filter on `time`; code that read `time` as when the event happened should read
`occurrence_time`, or set `meds.time_clock: occurrence` to keep the 0.7 layout.

### Breaking

- MEDS `time` is now when the information became available: a result when it was
  reported, a diagnosis code at discharge. This is how MIMIC-IV-MEDS and MEDS-DEV task
  extraction read `time`, so a standard tool that cuts a history at a prediction time
  no longer sees results that had not been reported yet. The time the event happened is
  the new extension column `occurrence_time` (extension columns version 3), and rows are
  ordered by the published `time`.
  - `meds.time_clock: occurrence` in a dataset configuration restores the previous
    layout. `metadata/dataset.json` records the clock as `time_clock`.
  - `available_time` is still written, equal to the availability, and is deprecated; it
    will be removed in the next minor release.
- MIMIC-IV: ICD procedure codes become available at the admission's discharge, as
  diagnoses already did; the procedure date stays the event time. Their availability
  was previously the procedure date, flagged as assumed; on the demonstration subset the
  date precedes discharge by a median of seven days.
- MIMIC-IV: a prescription becomes available at the later of its start and its pharmacy
  order's entry time. On the demonstration subset 1,404 of 18,087 prescriptions start
  before that entry. Prescriptions without a pharmacy order stay flagged as assumed.
- MIMIC-IV: the preparation writes every file sorted on all of its columns, so the
  source row numbers, and with them every `source_row_id`, differ from 0.7.
- `source_file` in the source layer is the path under the partition directory rather
  than the absolute path. OMOP's `etl_audit.run` and the build reports shipped with the
  OMOP and MEDS layers name no directory of the machine that ran the conversion, and no
  cache address depends on where the work tree is, so a moved work tree is reused
  rather than rebuilt.

### Added

- `ehr2trace prepare mimiciv`: the MIMIC-IV preparation runs from an installed package.
  `tools/prepare_mimiciv.py` remains in the repository with the same arguments.
- `-d datasets/<name>.yaml` falls back to the shipped configuration of that name outside
  a checkout.
- `validation.unit_mix_expected`: a dataset declares a code known to mix units, with the
  reason and the largest share the second unit may hold.
- `MEDS_AVAILABILITY_PREVENTS_LEAKAGE` reports the share of each source's events whose
  availability is assumed, and checks that the deprecated `available_time` agrees with
  `time`.
- `as_of_view` accepts a prediction time with a timezone and converts it to UTC.
  `metadata/dataset.json` states that every time is UTC.
- The publish workflow refuses to build a release unless the tests workflow passed on
  the commit being released.

### Fixed

- The mapping registry (`mappings/`) now ships with the package, so the OMOP and MEDS
  steps build from a wheel install; before, they refused to run outside a checkout. A
  build reads `EHR_MAPPINGS_DIR`, else `mappings/` in the working directory, else the
  shipped registry, and recorded decisions are still written to the working directory.

### Changed

- `UNIT_HOMOGENEOUS_PER_CODE` no longer counts a spelling the unit table declares is not
  a unit (`N/A`), and treats `[U]` and `U` as one unit. `mimiciv.yaml` declares five
  codes that mix units. On the demonstration subset every check now passes or is
  skipped (44 passed, 10 skipped).
- CI converts the MIMIC-IV demonstration subset from the built wheel, in a directory with
  no checkout, and fails on any failing check.
- Lower bound `typer>=0.13`: under typer 0.12 the command line cannot be built at all.
- The README documents the MEDS time columns, UTC, the share of assumed availability per
  source on the demonstration subset, and what is reproducible across environments.

### Compatibility

- Within one environment, the same delivery gives the same published rows and digests
  whatever the number of workers and whichever directory the data and the work tree are
  in. Under another DuckDB release the MIMIC-IV preparation writes the same rows in the
  same order, but `source_row_id` values differ, because they are built from file
  hashes.

## 0.7.1 (2026-12-16)

A compatibility release. The data written is unchanged.

### Fixed

- `ehr2trace meds` failed under DuckDB 2.0 with an `AttributeError`, because the
  result method it called to fetch the code metadata table was removed. A fresh
  `pip install ehr2trace` resolves to DuckDB 2.0, so the MEDS step failed on every
  new installation. The table is now fetched with `to_arrow_table()`, which both
  DuckDB 1.5 and 2.0 provide.
- The README said that the unit-homogeneity check fails on the MIMIC-IV demonstration
  subset only once a vocabulary is installed. It fails with or without one.

### Changed

- The main dependencies now have upper bounds at their next major release:
  `duckdb<3`, `polars<3`, `pyarrow<27` and `pydantic<3`.
- The lower bounds for DuckDB and polars are raised to `duckdb>=1.5.5` and
  `polars>=1.43.2`. The test suite fails on DuckDB 1.0 and polars 1.0, which the old
  bounds allowed, and passes on these versions with every other dependency at its
  lower bound.
- CI runs weekly as well as on every push, installing the latest releases within the
  bounds. A new job runs the test suite on the exact environment in
  `requirements.lock`.

### Compatibility

- On the MIMIC-IV demonstration subset under `requirements.lock`, every MEDS table
  0.7.1 writes is identical, row for row, to the one 0.7.0 writes, and so are 53 of
  the 55 OMOP tables. The other two, `cdm_source` and `etl_audit.run`, record the code
  version and the run itself.
- The code version is part of every content-addressed output path and is recorded in
  run reports, so those paths and records change and a cache from 0.7.0 is recomputed.

## 0.7.0 (2026-10-17)

First public release, with the companion paper
([arXiv:2609.38193](https://arxiv.org/abs/2609.38193)).

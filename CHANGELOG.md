# Changelog

All notable changes to EHR2Trace are recorded here. Versions follow
[semantic versioning](https://semver.org/).

## 0.7.1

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

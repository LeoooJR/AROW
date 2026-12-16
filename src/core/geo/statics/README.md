# Packaged railway reference

Desktop pins Python contract **0.4.0**, schema **5**, and data revision **2** at
contract revision `e8572ac27ef8d57d7f023d23078fe77b7aed8c87a46f2dd582e64e5ee74ad662`.

- The [vendored wheel](../../../../vendor/arow_contract-0.4.0-py3-none-any.whl)
  has SHA-256 `6d05908ca57daedf996e436eb0f82b474eb7b5f1c64b5555870cde2522dc3043`.
- The [bundle manifest](reference-v5-r2/manifest.json) has SHA-256
  `5600734637468401960faa8b9968ac33cb6cec8fc27fc9de53391bbecdd372ee`.
  It contains the SHA-256 hashes of the SQLite database, normalized line
  GeoJSON, and import report. Desktop verifies the files and validates the
  SQLite and GeoJSON pair through the wheel before opening the database read-only.

Update the wheel, its path in `pyproject.toml`, `uv.lock`, the bundle, and these
pins together at a contract release. Use `uv sync --locked --dev` to verify the
checkout installs from the vendored wheel.

The raw SNCF line GeoJSON and PK CSV directly under this directory remain
available as offline inputs to the contract reference build. The station
GeoJSON remains a Desktop map asset.

# Packaged railway reference

Desktop uses the `arow-contract` wheel for CLI and map lookups and for
resolving saved railway positions. The bundled line GeoJSON supplies the
railway shapes drawn on the map. See the
[Desktop adapter](../reference_data.py) for the public package APIs Desktop calls.

Desktop pins Python contract **0.4.0**, schema **5**, and data revision **2** at
contract revision `e8572ac27ef8d57d7f023d23078fe77b7aed8c87a46f2dd582e64e5ee74ad662`.

- The [vendored wheel](../../../../vendor/arow_contract-0.4.0-py3-none-any.whl)
  has SHA-256 `6d05908ca57daedf996e436eb0f82b474eb7b5f1c64b5555870cde2522dc3043`.
- The [bundle manifest](reference-v5-r2/manifest.json) has SHA-256
  `5600734637468401960faa8b9968ac33cb6cec8fc27fc9de53391bbecdd372ee`.

The raw SNCF line GeoJSON and PK CSV directly under this directory remain
available as offline inputs to the contract reference build. The station
GeoJSON remains a Desktop map asset.

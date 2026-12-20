# Packaged railway reference

Desktop uses the `arow-contract` wheel for CLI and map lookups and for
resolving saved railway positions. The bundled line GeoJSON supplies the
railway shapes drawn on the map. See the
[Desktop adapter](../reference_data.py) for the public package APIs Desktop calls.

Desktop pins Python contract **0.4.2**, schema **5**, and data revision **2** at
contract revision `fa0027f46b9c3c5306ba474fb0228db83e35d90dbac24a34da6e6add9aab0fc7`.

- The [vendored wheel](../../../../vendor/arow_contract-0.4.2-py3-none-any.whl)
  has SHA-256 `62b73024689e02bd8b07f16d9f0352699a69eef89760120ef74be743207356c7`.
- The [bundle manifest](reference-v5-r2/manifest.json) has SHA-256
  `5600734637468401960faa8b9968ac33cb6cec8fc27fc9de53391bbecdd372ee`.

The raw SNCF line GeoJSON and PK CSV directly under this directory remain
available as offline inputs to the contract reference build. The station
GeoJSON remains a Desktop map asset.

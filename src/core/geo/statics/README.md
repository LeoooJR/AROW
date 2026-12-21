# Packaged railway reference

Desktop uses the `arow-contract` wheel for CLI and map lookups and for
resolving saved railway positions. The bundled line GeoJSON supplies the
railway shapes drawn on the map. See the
[Desktop adapter](../reference_data.py) for the public package APIs Desktop calls.

Desktop pins Python contract **0.5.0**, schema **5**, and data revision **2** at
contract revision `115908c02b952d3298e11e85dfcb47bc75729849b0013f049405019e084b0460`.

- The [vendored wheel](../../../../vendor/arow_contract-0.5.0-py3-none-any.whl)
  has SHA-256 `009b80c325093200088a23de2b590aa1c39d4a9218f481979368fcdc5fc00b12`.
- The [bundle manifest](reference-v5-r2/manifest.json) has SHA-256
  `5600734637468401960faa8b9968ac33cb6cec8fc27fc9de53391bbecdd372ee`.

The raw SNCF line GeoJSON and PK CSV directly under this directory remain
available as offline inputs to the contract reference build. The station
GeoJSON remains a Desktop map asset.

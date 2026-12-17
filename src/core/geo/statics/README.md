# Packaged railway reference

Desktop uses the `arow-contract` wheel for CLI and map lookups and for
resolving saved railway positions. The bundled line GeoJSON supplies the
railway shapes drawn on the map. See the
[Desktop adapter](../reference_data.py) for the public package APIs Desktop calls.

Desktop pins Python contract **0.4.1**, schema **5**, and data revision **2** at
contract revision `0323695ca3b51cf327681d158bbcadd4817716b7bccbca425f3a1178193a1b30`.

- The [vendored wheel](../../../../vendor/arow_contract-0.4.1-py3-none-any.whl)
  has SHA-256 `92ac8841877f9aa646bf7da042535afa5ae0fb0394690eaf89d29aa889cb3b74`.
- The [bundle manifest](reference-v5-r2/manifest.json) has SHA-256
  `5600734637468401960faa8b9968ac33cb6cec8fc27fc9de53391bbecdd372ee`.

The raw SNCF line GeoJSON and PK CSV directly under this directory remain
available as offline inputs to the contract reference build. The station
GeoJSON remains a Desktop map asset.

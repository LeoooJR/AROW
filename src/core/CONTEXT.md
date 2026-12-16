# Model and domain state

Keep domain updates usable without a window. A background worker can finish
after cancellation. Apply changes to live model state and publish typed events
in the main-thread outcome handler. When a workflow sequence changes, update
its companion specification if it has one.

## Phones and saved simulations

ADB reports connections. Return each observation to the device repository,
which has the history needed to recognize a handset across USB and Wi-Fi.
Keep mock replies on the same parsing path as real replies.

Two handsets can share a model and descriptive fingerprint. Merging phones on
that evidence alone can give one phone another's simulation. Keep absent
phones' saves available for the next selection and apply the
[retention limit](../../docs/reopening-simulations.md#how-many-simulations-are-kept)
according to recorded use.

## Railway geometry

Prefer columnar or spatial operations for railway datasets. Isolate per-row
loops where an external API requires them. Reuse the
[Desktop reference adapter](geo/reference_data.py) for railway lookups and
line geometry. The adapter shows how Desktop uses
`arow_contract.reference.RailwayReferenceRepository`. The [packaged reference](geo/statics/README.md)
records the installed wheel and data revision.

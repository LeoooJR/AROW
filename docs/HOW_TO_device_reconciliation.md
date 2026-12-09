# How device reconciliation works

This guide explains how AROW turns a fresh `adb devices -l` snapshot into the
canonical set of physical phones used by simulations and the GUI. It follows the
implementation in `src/core/devices/reconciliation.py` and the aggregate rules in
`src/core/devices/phone.py`. Endpoint snapshots and repository indexes live in
`src/core/adb/adb_connection.py` and `src/core/devices/phone_repository.py`.
The ADB listing parser returns `AdbListedConnection` rows, not physical phones.
Each row carries one `AdbConnection` and listing metadata; a worker constructs
one provisional `Phone` candidate per row and enriches active endpoints before
reconciliation assigns physical identity.

Read this with [`HOW_TO_async_jobs.md`](HOW_TO_async_jobs.md) when you need the
worker-thread flow that produces and applies the discovery snapshot.

## Mental model

Reconciliation does not replace the repository with newly allocated `Phone`
objects. It preserves the canonical `Phone` instance whenever discovery can
safely prove that an observation represents the same physical handset.

Four domain objects divide the work:

| Object | Question it answers |
|---|---|
| `_DiscoverySnapshot` | Which ADB rows describe the same physical phone? |
| `_CanonicalPhoneMatcher` | Which existing repository phone may this discovery group update? |
| `Phone.apply_discovery(...)` | Did applying this complete snapshot change the aggregate? |
| `_PhoneChangeJournal` | Which meaningful events must downstream code handle? |

`ReconciliationEngine` only coordinates those objects. Repository ownership,
phone mutation, and downstream effects remain separate responsibilities.

## Workflow

The following flowchart is UML-like rather than formal UML. Mermaid is the source
format so the diagram stays reviewable beside the code.

```mermaid
flowchart TD
    A["adb devices -l rows"] --> A2["AdbListedConnection<br/>endpoint plus listing metadata"]
    A2 --> A3["Worker builds and enriches<br/>provisional Phone candidates"]
    A3 --> B["_DiscoverySnapshot<br/>keep last row per connection id"]
    B --> C{"Do all Tier-1 and endpoint-owner<br/>signals agree?"}
    C -- "No" --> X["Abort snapshot with ValueError<br/>no repository changes"]
    C -- "Yes" --> C2["Join observations by owner and Tier-1;<br/>validate each complete group"]
    C2 --> D
    D["Merge each group<br/>USB first, then Wi-Fi"]
    D --> E{"_CanonicalPhoneMatcher<br/>can claim an existing phone?"}

    E -- "No" --> F["Add discovered Phone<br/>record PhoneAdded"]
    E -- "One owner" --> G["Phone.apply_discovery"]
    E -- "Multiple validated owners" --> V["Prevalidate simulation and indexes;<br/>choose survivor"]
    V --> W["Apply snapshot and consolidate owners;<br/>record PhoneMerged"]
    G --> H{"Effective state changed?"}
    H -- "No" --> I["Record nothing"]
    H -- "Yes" --> J["Reindex the same Phone instance"]
    J --> K{"Physical identity changed?"}
    K -- "No" --> L["Record PhoneUpdated"]
    K -- "Yes" --> M["Record PhoneIdentityChanged"]

    F --> N["Remove unclaimed canonical phones<br/>record PhoneRemoved"]
    I --> N
    L --> N
    M --> N
    W --> N
    N --> O["PhoneReconciliationReport"]
    O --> P["ModelEntrypoint<br/>rebind or delete simulations"]
    O --> Q["RefreshKnownDevicesWork<br/>emit DEVICES_UPDATED when non-empty"]
```

Text alternative: normalize and group discovery rows, claim at most one existing
phone for each group, apply the group to that canonical instance, remove existing
phones that were never claimed, then expose the ordered changes to simulations
and the device-list refresh flow.

Startup follows the same normalization after its server and client are ready.
It reconciles enriched candidates into the startup repository before restoring
simulations or publishing the initial device list, so simultaneous USB and Wi-Fi
connections produce one canonical handset there as well.

## Snapshot rules

### Deduplicate by ADB connection

ADB may report the same connection identifier more than once in one refresh.
`_DiscoverySnapshot` keeps the last observation for that identifier. This makes a
later `offline` row override an earlier `device` row from the same snapshot.

### Group only with strong evidence

Each remaining observation contributes its Tier-1 key (when known) and existing
endpoint owner (when known). Observations linked by either signal form a proposed
physical-phone group. Every group's observed and owner-held Tier-1 keys must
agree before any canonical phone is changed. An absent Tier-1 key is unknown,
not agreement with a conflicting key:

1. An endpoint already indexed by `PhoneRepository` groups with its owner. A
   Tier-1 observation of that owner joins the same group even if another owned
   endpoint has no Tier-1 key.
2. The same Tier-1 key, such as `hw:v1:SERIAL-1`, joins observations and their
   provisional owners across USB and Wi-Fi endpoints.
3. Without either form of evidence, an unowned endpoint remains separate.

Different Tier-1 keys in one group, an owner holding a different Tier-1 key,
multiple established owners, or multiple owners without an observed Tier-1 key
abort the whole refresh with `ValueError`. Distinct provisional owners are not
proof of distinct physical phones, but none of their ownership links may be
ignored. The snapshot is grouped, validated, and assigned before any repository
mutation or change event; an earlier valid row cannot cause a partial update
when a later row conflicts.

Tier-2 keys beginning with `fp:v1:` are fingerprints of descriptive metadata.
Two identical handset models may share one, so reconciliation never uses them to
merge or rebind physical phones.

### Build one discovery aggregate

Within a group, USB observations sort before Wi-Fi observations, then by
connection id. The first observation becomes the primary `Phone`; later
observations contribute their connections and the first available enrichment
values. The result is one discovery aggregate containing the complete connection
snapshot for that refresh.

## Matching rules

`_CanonicalPhoneMatcher` captures the repository indexes before any mutation and
claims each canonical phone at most once. For a group with one owner, it keeps
that instance. For a validated multi-owner group, it chooses an established
Tier-1 owner; otherwise the selected owner, then a USB owner, then repository
order. The other owners are absorbed. For an unowned group it tries:

1. Exact physical `PhoneIdentity`.
2. An unclaimed phone with the same Tier-1 stable key.
3. No match, which means the discovered aggregate is added as a new phone.

This preserves a provisional phone when its known endpoint gains a Tier-1 key
and allows a known handset to reconnect under a different ADB endpoint without
replacing its canonical object. A merge is prevalidated against repository
indexes and linked simulations before any group is applied.

## Applying discovery

`Phone.apply_discovery(...)` owns the mutation and reports whether effective
state changed. It replaces the complete connection snapshot, metadata, and any
non-provisional physical identity while preserving these invariants:

- An inactive observation preserves the last known active timestamp for the same
  endpoint, including one previously owned by a phone absorbed in a merge.
- A provisional discovery identity cannot replace an established identity.
- A preferred connection remains selected while it still exists and is active.
- Otherwise the command target falls back deterministically to active USB, then
  active Wi-Fi.
- The display name is recomputed after the final target and metadata are known.

If identity, descriptor, and connections are all effectively unchanged,
`apply_discovery(...)` returns `False` and reconciliation emits no event.

## Change report

`PhoneReconciliationReport` contains one ordered tuple of domain events:

| Event | Meaning |
|---|---|
| `PhoneAdded(phone_id)` | A previously unknown physical phone entered the repository. |
| `PhoneUpdated(phone_id)` | The canonical phone changed without changing physical identity. |
| `PhoneIdentityChanged(previous_phone_id, current_phone_id)` | The same canonical object moved to a new physical identity key. |
| `PhoneRemoved(phone_id)` | A canonical phone was absent from the complete snapshot. |
| `PhoneMerged(absorbed_phone_id, canonical_phone_id)` | A validated owner was absorbed by the surviving canonical phone; this is not stale-phone removal. |

An empty journal means a no-op. Discovery events keep snapshot order; removal
events follow repository order.

`ModelEntrypoint.reconcile_paired_devices(...)` consumes identity changes and
removals to rebind or delete simulations. Before merging, it rejects competing
simulations; a single linked simulation retains its ID and data and moves to the
survivor. `RefreshKnownDevicesWork` converts identity-change and merge events
into the existing GUI payload mapping and emits
`DEVICES_UPDATED` only when the report contains at least one event.

## Example: two provisional owners become one handset

The repository initially has `phone_A` for USB `usb-1` and `phone_B` for Wi-Fi
`wifi-1`. Both identities are provisional; `phone_B` has a persisted simulation.
The next snapshot reports `hw:v1:SERIAL-1` for both endpoints. Prevalidation
joins both observations and both owners, finds one agreeing Tier-1 key, and
checks that there is only one linked simulation. If `phone_A` is selected, it
survives and receives the complete two-endpoint snapshot; `phone_B` is absorbed.
The simulation retains its ID, location, and files but now references `phone_A`.
The report contains `PhoneIdentityChanged(phone_A_old, hw:v1:SERIAL-1)` and
`PhoneMerged(phone_B_old, hw:v1:SERIAL-1)`, and the GUI mapping rebinds both old
IDs to the one displayed handset. If both phones had simulations, the refresh
would abort before changing either phone or any persisted simulation.

## Example: one phone reconnects over USB and Wi-Fi

This scenario mirrors the regression coverage in
`src/core/tests/test_reconciliation_engine.py`.

### Before discovery

The repository owns one canonical phone:

```text
Phone object:       phone_A
Physical identity:  phone:v1:provisional:a1b2c3
Connections:        usb-1 (device)
Simulation:         simulation_42 -> phone_A
```

The provisional identity means enrichment has not yet provided a collision-safe
hardware serial. The simulation holds the actual `phone_A` object.

### New ADB snapshot

The refresh discovers two active endpoints and shell enrichment reports the same
hardware serial for both:

```text
USB observation
  connection:       usb-1
  transport:        USB
  state:            device
  hardware serial:  SERIAL-1
  Tier-1 key:       hw:v1:SERIAL-1

Wi-Fi observation
  connection:       wifi-1
  transport:        Wi-Fi
  state:            device
  hardware serial:  SERIAL-1
  Tier-1 key:       hw:v1:SERIAL-1
```

### Reconciliation, step by step

1. `_DiscoverySnapshot` groups both observations by `hw:v1:SERIAL-1`.
2. USB becomes the primary observation; Wi-Fi contributes `wifi-1`.
3. Exact physical identity does not match because `phone_A` is still
   provisional.
4. Endpoint ownership does match: the repository already knows that `usb-1`
   belongs to `phone_A`.
5. The matcher claims `phone_A`; no new `Phone` is allocated for the repository.
6. `phone_A.apply_discovery(...)` installs both endpoints and promotes the
   identity to `hw:v1:SERIAL-1`.
7. `PhoneRepository.reindex(...)` removes the provisional key and indexes the
   same object under the Tier-1 key and both connection ids.
8. The journal records exactly one event:

```python
PhoneIdentityChanged(
    previous_phone_id="phone:v1:provisional:a1b2c3",
    current_phone_id="hw:v1:SERIAL-1",
)
```

9. `ModelEntrypoint` rebinds `simulation_42` to the new identity. Its device
   reference is still `phone_A`.
10. The refresh flow emits the unchanged GUI payload shape:

```python
{"phone:v1:provisional:a1b2c3": "hw:v1:SERIAL-1"}
```

### Result

```text
Phone object:       phone_A (same instance)
Physical identity:  hw:v1:SERIAL-1
Connections:        usb-1 (device), wifi-1 (device)
Command target:     usb-1
Simulation:         simulation_42 -> phone_A
Report:             one PhoneIdentityChanged event
```

## Common outcomes

| Observation | Result |
|---|---|
| Identical inactive snapshot | No event; no device-list signal. |
| Active endpoint observed again with a newer timestamp | `PhoneUpdated`; the device list refreshes. |
| Active endpoint becomes offline | `PhoneUpdated`; its prior active timestamp is retained. |
| Known Tier-1 phone appears under a new ADB id | Same canonical object, replaced connection snapshot, `PhoneUpdated`. |
| Tier-2 lookalike appears under another id | Separate phone; no identity rebinding. |
| Canonical phone is absent from the complete snapshot | `PhoneRemoved`; its simulation is deleted best-effort. |

## Where to make changes

- Reconciliation pipeline and events: `src/core/devices/reconciliation.py`
- Phone snapshot application and connection targeting: `src/core/devices/phone.py`
- ADB endpoint snapshots: `src/core/adb/adb_connection.py`
- Repository ownership and indexes: `src/core/devices/phone_repository.py`
- Simulation side effects: `ModelEntrypoint.reconcile_paired_devices(...)` in
  `src/core/entrypoint.py`
- GUI update application: `RefreshKnownDevicesWork.apply_main_thread(...)` in
  `src/core/work/refresh_known_devices_work.py`

Behavioral tests live in:

- `src/core/tests/test_reconciliation_engine.py`
- `src/core/tests/test_phone.py`
- `src/core/tests/test_entrypoint_reconcile.py`
- `src/core/work/tests/test_refresh_known_devices_work.py`

When changing a rule, update the closest domain test first, then run the focused
reconciliation tests and the complete suite because identity and event semantics
cross persistence, simulation, and GUI boundaries.

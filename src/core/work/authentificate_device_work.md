# Authenticate device async flow

Companion to [`authentificate_device_work.py`](authentificate_device_work.py).
For shared runner and dispatch conventions, see
[`HOW_TO_async_jobs.md`](../../../docs/HOW_TO_async_jobs.md).

**Job:** `authentification_workflow` | **Pool:** thread | **Coalesce key:**
`authentification`

```mermaid
sequenceDiagram
    autonumber
    participant View
    participant Controller as AdbSubController
    participant Runner as AsyncRunner
    participant Entrypoint as ModelEntrypoint
    participant Reconciliation as ReconciliationEngine
    participant Work as AuthenticateDeviceWork
    participant Bus as Core signal bus

    View->>Controller: AuthentificationConfirmed(ip, port, code)
    Controller->>Runner: submit authentification_workflow<br/>thread, latest wins
    Runner->>Entrypoint: authentificate_device(...) in worker thread
    Entrypoint->>Work: construct(current runtime references and inputs) and run()
    Work->>Work: preflight unpaired IP/port, server, client, host network, and mDNS
    Work->>Work: validate input, pair, and enrich phone
    opt ADB protocol fault
        Work->>Work: restart server and retry once
    end
    alt pairing succeeds
        Work-->>Runner: AuthentificateDeviceOutcome
        Runner->>Entrypoint: apply_result(outcome) on main thread
        Entrypoint->>Work: apply_main_thread(entrypoint, outcome)
        Work->>Entrypoint: register_paired_device(fresh Phone)
        Entrypoint->>Reconciliation: register_pairing(repository, fresh Phone)
        Reconciliation->>Reconciliation: shared canonical matcher checks identity, endpoint, and Tier-1 evidence
        alt existing canonical Phone
            Reconciliation->>Reconciliation: merge pairing and reindex same instance
        else new physical Phone
            Reconciliation->>Reconciliation: add and verify repository ownership
        end
        Reconciliation-->>Entrypoint: canonical Phone and optional identity change
        Entrypoint->>Entrypoint: rebind simulations after identity promotion
        Entrypoint->>Bus: emit DEVICES_UPDATED (canonical snapshot and any ID rebinding)
        Bus-->>Controller: device list update
        Controller-->>View: refresh rows, preserving active selection
        Entrypoint-->>Work: canonical Phone
        Work->>Bus: emit DEVICE_AUTHENTIFICATION_SUCCEEDED (canonical Phone)
        Bus-->>Controller: success payload
        Controller-->>View: update or insert row and show success toast
    else registration conflicts with another canonical phone
        Entrypoint--xWork: ValueError
        Work->>Bus: emit ERROR_RAISED (no pairing success)
    else validation, preflight, or pairing fails
        Work--xRunner: DeviceAuthentificationError in JobError
        Runner->>Entrypoint: apply_failure(job_error) on main thread
        Entrypoint->>Work: apply_failure_main_thread(entrypoint, exception)
        Work->>Bus: emit DEVICE_AUTHENTIFICATION_FAILED
        Bus-->>Controller: failure payload
        Controller-->>View: forward device failure
    else unexpected exception
        Work--xRunner: exception in JobError
        Runner->>Entrypoint: apply_failure(job_error) on main thread
        Entrypoint->>Work: apply_failure_main_thread(entrypoint, exception)
        Work->>Bus: emit ERROR_RAISED
    end
```

Pairing registers one observation incrementally: it retains unrelated phones and
the canonical phone's other ADB endpoints. A full discovery reconciliation instead
uses the complete ADB snapshot to remove missing phones and prune missing endpoints.
Both paths use the same canonical matching evidence, but pairing rejects conflicting
owners before mutating the repository.

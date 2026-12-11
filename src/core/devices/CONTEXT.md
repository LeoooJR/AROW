# Device domain context

## Purpose

`core.devices` defines host and phone descriptors, device behavior, stable
identity keys, and device-related repository semantics.

## Boundaries and philosophy

- Keep device metadata and behavior in typed domain objects; controllers and GUI
  consume those objects through model APIs.
- Maintain stable identity independently from transient transport metadata such as
  display names, IP addresses, and ports.
- Model a handset as one `Phone` aggregate with immutable `AdbConnection`
  snapshots. Endpoint ids, state, transport metadata, and connection timestamps
  belong to `AdbConnection`, never to `PhoneDescriptor`.
- Index phones by physical `PhoneIdentity`; use the repository's secondary
  connection index only to resolve an ADB endpoint to its owning phone.
- Pass a concrete `AdbConnection` into ADB command APIs. Do not add endpoint
  forwarding properties back to `Phone`.
- Keep descriptors and related value objects explicit and type annotated.
- Route operations that execute ADB commands through `core.adb`; this package does
  not open subprocesses.
- Preserve equality, hashing, serialization, and update semantics when extending
  descriptors.

## Primary dependencies

- Python **dataclasses** model device descriptors and stable values.
- **Loguru** records repository and device-state diagnostics.
- **pytest** verifies identity, descriptor, host, and phone behavior without real
  devices.

Versions remain in `pyproject.toml`.

## Validation and references

- Run device tests discovered under `src/core` plus affected ADB, work, and
  controller tests.
- Parent context: [`../CONTEXT.md`](../CONTEXT.md).
- Mock ADB workflow: [`../../../docs/try-a-mock-phone.md`](../../../docs/try-a-mock-phone.md).

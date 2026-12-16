# Desktop integration with AROW Mobile

## Current status

Desktop saves a simulated position locally. Live exchange with Mobile is
planned. The Desktop `active` flag records local intent. It cannot confirm
what a handset has applied.

Use the [AROW-contract exchange specification](https://github.com/LeoooJR/AROW-contract/blob/main/docs/protocol-v1.md)
for message formats, lifecycle, compatibility, and the shared fixtures.

## Where the integration belongs

When implementing the exchange, put transport and serialization behind typed
interfaces in `src/core`. The GUI emits user intent and renders state.
Controllers use the [shared runner](../src/controller/runner.md) for blocking
work off the Qt main thread. Convert Mobile results into typed core payloads
before forwarding them to controllers or the GUI. Keep local simulation intent
and handset status separately available to the GUI.

On shutdown, settle, cancel, or preserve pending command state. Keep the
existing ADB and logger redaction guarantees when adding a transport. Test
with a fake Mobile peer and `MockAdb` so tests can run without a real device,
network service, credentials, or pairing state.

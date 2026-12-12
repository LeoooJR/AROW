# Working on AROW

AROW is a PySide6 desktop app for railway geolocation. A user selects a phone,
opens its railway map, and chooses a milestone as the simulated position for
that phone.

## Find the instructions for your change

For work under `src/`, start with the [source context](src/CONTEXT.md).
Read any further `CONTEXT.md` files along the path to the code you will
change. Directories without one inherit their parent's guidance. For tests
and assets, follow the path to the production code they belong to.

Add a package context only when its local guidance would distract readers of
the parent. Fold a short rule into the parent when its scope is clear there.

## Work with phones and test data

Use `MockAdb` by default for development and automated checks. For an interactive
session, follow [Try a mock phone](docs/try-a-mock-phone.md).

Pairing, connecting, disconnecting, starting or stopping location spoofing, or
otherwise altering a real device requires an explicit user request for that
operation. Never expose pairing codes, credentials, or other sensitive device
data. For changes to discovery or phone identity, see the
[phone matching rules](src/core/CONTEXT.md#phones-and-saved-simulations).

Keep tests deterministic. Use a real device, live service, or user-specific
state in a test only when the user explicitly authorizes that integration test.

## Project checks and visual design

For a visual change, use the [design checklist](DESIGN.md#design-checklist) to review the result.

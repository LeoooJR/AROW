# Working on AROW

AROW is a PySide6 desktop app for railway geolocation. A user selects a phone,
opens its railway map, and chooses a milestone as the simulated position for
that phone. For a first run, follow the [mock phone walkthrough](README.md#try-it-with-a-mock-phone).
Sending the position to the companion app is planned. For work involving both
apps, check the [communication contract and its current status](docs/HOW_TO_mobile_communication.md#current-status).

## Find the instructions for your change

Before editing under `src/`, read [the source context](src/CONTEXT.md), then each `CONTEXT.md` on the path
to the package you will change. Each adds local rules and checks within this
policy. Follow the detailed guides the applicable contexts reference. Tests
and non-Python assets inherit the context of the production package that owns
them.

## Work with phones and test data

Use `MockAdb` by default for development and automated checks. For an interactive
session, follow [Try a mock phone](docs/try-a-mock-phone.md).

Pairing, connecting, disconnecting, starting or stopping location spoofing, or
otherwise altering a real device requires an explicit user request for that
operation. Never expose pairing codes, credentials, or other sensitive device
data. For package-specific rules, see the [ADB context](src/core/adb/CONTEXT.md)
and [device context](src/core/devices/CONTEXT.md).

Keep tests deterministic. Use a real device, live service, or user-specific
state in a test only when the user explicitly authorizes that integration test.

## Verify the change

- **Visual changes.** Follow the [design guide](DESIGN.md).

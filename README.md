# AROW

<p align="center">
  <img src="logo.png" alt="AROW logo" width="220">
</p>

AROW (Advanced Railway geOlocation Workflow) is a desktop app for exploring
railway lines, stations, and milestones. Click a milestone on the map to see
where that point on the line falls in latitude and longitude. You can use those
coordinates as the simulated position for a phone and reopen its simulation
later.

## Try it with a mock phone

You'll need a graphical desktop, Python 3.12 or later, and `uv`. Mock mode
supplies the Android phones, so you can follow the walkthrough without a handset
or an Android Debug Bridge (ADB) installation.

From a terminal, clone the repository and install its dependencies. If you
already have a checkout, run just `uv sync --dev` from its root.

```sh
git clone https://github.com/LeoooJR/AROW.git
cd AROW
uv sync --dev
```

On macOS or Linux, launch the app with the command below. The seed gives you
the same mock phones each time. If you already have saved simulations, mock
startup deletes any it cannot match to the mock phones. For PowerShell or IDE
launch settings, see [Try a mock phone](docs/try-a-mock-phone.md).

```sh
PYTHONPATH=src AROW_MOCK_ADB_SEED=42 uv run python -m main run --mock-adb gui
```

1. Under **Available devices**, select a phone and confirm. If you started on
   the map, **Open device list** takes you there.
2. Open the map for the selected phone. On the first visit you may see
   **Preparing map** while AROW builds it.
3. Click a railway milestone. When its latitude and longitude appear under
   **Simulated position**, you've set the position for this desktop simulation.

To see how a marker becomes a confirmed position, follow [the map walkthrough](docs/choose-a-simulated-position.md).
Sending that position to a handset through the companion app is planned.
See the [desktop–mobile communication contract](docs/HOW_TO_mobile_communication.md#current-status).

## Explore the simulation

- **Close AROW and reopen it with the same seed.** AROW can recognize the last
  selected phone and reopen its simulation. See [what gets saved and when a simulation reopens](docs/reopening-simulations.md).
- **Use a phone over USB and Wi-Fi.** A single handset can have two connections.
  See [how AROW recognizes the phone and chooses a connection](docs/recognizing-phones.md).
- **Refresh the device list while a scan is running.** The current scan supplies
  the result. See [how AROW handles repeated requests, map loading, and shutdown](docs/background-tasks.md).

For a session with configured Android devices, omit `--mock-adb` and leave
`AROW_USE_MOCK_ADB` unset. AROW then uses real ADB connections.

## Look up a railway or milestone from the terminal

From the repository root, query a line by its six-digit code and section
number. To find a milestone on that section, add its kilometer number. These
examples look up section 1 of line `001000`, then kilometer 1 on that section.

```sh
PYTHONPATH=src uv run python -m main query railway 001000 1
PYTHONPATH=src uv run python -m main query milestone 001000 1 1
```

A matching railway returns its details and a QR code. A matching milestone
also shows its coordinates.

## Write structured logs to a chosen directory

To capture a mock session for debugging, add `--json-logs` and `--log-dir` to
the launch command. Use a writable directory.

```sh
PYTHONPATH=src AROW_MOCK_ADB_SEED=42 uv run python -m main run --mock-adb --json-logs --log-dir ./arow-logs gui
```

The main log and map worker logs share a run identifier. If the default log
directory is unwritable, `AROW_LOG_FALLBACK_DIR` can supply a fallback. An
explicit `--log-dir` must succeed for the app to start.

## Contributing

Start with the [repository instructions](AGENTS.md). For a code change, read
the [application overview](src/CONTEXT.md) and the package guidance on the path
to your change. For a visual change, follow the [design and screenshot guide](DESIGN.md).

Run the test suite and repository checks from the root of your checkout.

```sh
uv run pytest
uv run pre-commit run --all-files
```

## License

AROW is licensed under the [GNU Affero General Public License v3.0](LICENSE.md).

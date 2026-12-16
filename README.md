# AROW

<p align="center">
  <img src="logo.png" alt="AROW logo" width="220">
</p>

AROW (Advanced Railway geOlocation Workflow) is a desktop app for exploring
railway lines, stations, and milestones. Click a milestone on the map to see
where that point on the line falls in latitude and longitude. You can use those
coordinates as the simulated position for a phone and reopen its simulation
later.

Desktop uses AROW-contract for railway lookups and ships the reference bundle
for offline use.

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

[Launch AROW with a mock phone](docs/try-a-mock-phone.md#launch-with-repeatable-devices)
on macOS, Linux, or Windows. Mock mode keeps its saves separate from
your usual simulations. Select a phone and click a milestone on its map.
When **Simulated position** shows the coordinates, you've set the position
on the desktop. Sending it to a handset is part of the
[planned desktop–mobile exchange](docs/HOW_TO_mobile_communication.md#current-status).

## Explore the simulation

- **Find a milestone on the map.** See [which markers to click and how to tell when AROW accepts a position](docs/choose-a-simulated-position.md).
- **Relaunch with the same mock seed.** AROW can recognize the last
  selected phone and reopen its simulation. See [what gets saved and when a simulation reopens](docs/reopening-simulations.md).
- **Use a phone over USB and Wi-Fi.** A single handset can have two connections.
  See [how AROW recognizes the phone and chooses a connection](docs/recognizing-phones.md).
- **Refresh the device list while a scan is running.** The current scan supplies
  the result. See [how AROW handles repeated requests, map loading, and shutdown](docs/background-tasks.md).

To use configured Android devices, run `PYTHONPATH=src uv run python -m main run gui`
on macOS or Linux with `AROW_USE_MOCK_ADB` unset. This uses real ADB and
your usual saves. See [which simulation opens on startup](docs/reopening-simulations.md#which-simulation-opens-on-startup).

## Look up a railway or milestone from the terminal

From the repository root, query a line by its six-digit code and section
number. To find an exact recorded milestone, add its PK in `KM+MMM` format.
These examples look up section 1 of line `893000` and two recorded milestones on
that section. The PK `500+752` is absent.

```sh
PYTHONPATH=src uv run python -m main query railway 893000 1
PYTHONPATH=src uv run python -m main query milestone 893000 1 499+752
PYTHONPATH=src uv run python -m main query milestone 893000 1 509+000
```

The milestone result shows the source PK label, recorded coordinates, and
an ID you can share using the QR code. The bundled
[railway reference](src/core/geo/statics/README.md) records the source version.

## Write structured logs to a chosen directory

In the [mock launch command](docs/try-a-mock-phone.md#launch-with-repeatable-devices),
insert `--json-logs --log-dir ./arow-logs` between `--mock-adb` and `gui`.
Choose a writable directory. Changing the log directory leaves the simulation
folder unchanged.

The main log and map worker logs share a run identifier. If the default log
directory is unwritable, `AROW_LOG_FALLBACK_DIR` can supply a fallback. An
explicit `--log-dir` must succeed for the app to start.

## Contributing

Follow the [repository instructions](AGENTS.md) to find the guidance for your
change. For visual changes, see the [design guide](DESIGN.md).

From the repository root, run `uv sync --dev` once to install the development
tools. Run the full suite and repository checks with the commands below.
Some hooks edit files in place, so review the diff afterward.

```sh
uv run pytest
uv run pre-commit run --all-files
```

## License

AROW is licensed under the [GNU Affero General Public License v3.0](LICENSE.md).

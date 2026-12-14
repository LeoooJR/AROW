# Try AROW without a phone

Choose a railway milestone, then reopen AROW to see whether it remembers
your position. Mock mode supplies synthetic phones without a handset or an
Android Debug Bridge (ADB) installation.

## Launch with repeatable devices

On a graphical desktop with Python 3.12 or later and `uv`, run `uv sync --dev`
from the repository root if you haven't already. Stay in that directory.

Mock mode uses its own [simulation folder](reopening-simulations.md#where-are-the-files).
The commands below use seed `42` to generate the same starting phones each time.

### macOS or Linux

```sh
PYTHONPATH=src AROW_MOCK_ADB_SEED=42 uv run python -m main run --mock-adb gui
```

Mock saves are in `~/.arow/mock-simulations/`.

### Windows PowerShell

```powershell
$env:PYTHONPATH = "src"
$env:AROW_MOCK_ADB_SEED = "42"
uv run python -m main run --mock-adb gui
```

Mock saves are in `%LOCALAPPDATA%\arow\mock-simulations\`.

## Open your first map

1. Under **Available devices**, click a phone. If the map asks you to
   choose a device, click **Open device list** first.
2. Choose **Yes** in **Connecting to device**. Wait for the **Active** badge
   beside the phone. A highlight alone doesn’t confirm selection.
3. Open **Map**. Zoom in along a railway line until orange circles appear.
   Click one and check that **Simulated position** shows its latitude and
   longitude. See [how AROW checks the milestone](choose-a-simulated-position.md#choose-a-position).

Close AROW and repeat the launch command with the same seed.
Check for the same active phone and coordinates. If either is missing,
see [which simulations reopen](reopening-simulations.md). If the map fails
to load, see [where to find the error](background-tasks.md#where-can-i-see-why-a-map-failed).

## Change the launch settings

- Change the integer in `AROW_MOCK_ADB_SEED` to generate different phones.
  Missing or invalid seeds let the phones vary. The mock folder holds up to
  50 saves, including saves for phones absent from the current run.
- In an IDE, set `AROW_USE_MOCK_ADB=1` to enable mock mode through the
  environment. It also accepts `true` or `yes`, ignoring case and
  surrounding spaces.
- If startup looks for a real ADB binary, check that `--mock-adb` appears
  between `run` and `gui`, or that the launch environment enables mock mode.
  The seed alone doesn't enable it.

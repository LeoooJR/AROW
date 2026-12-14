# Try AROW without a phone

Choose a railway milestone, then reopen AROW to see whether it remembers
your position. Mock mode supplies synthetic phones without a handset or an
Android Debug Bridge (ADB) installation.

## Launch with repeatable devices

On a graphical desktop with Python 3.12 or later and `uv`, run `uv sync --dev`
from the repository root if you haven't already. Stay in that directory.

**Keep mock saves separate.** By default, mock and real phones share a
simulation folder. Startup deletes saves it can't match to a phone. The
commands below give AROW a separate folder and use seed `42` to generate
the same starting phones each time.

### macOS or Linux

```sh
mkdir -p "$HOME/.arow-demo"
uv run env HOME="$HOME/.arow-demo" XDG_CONFIG_HOME="$HOME/.arow-demo/.config" \
  PYTHONPATH=src AROW_MOCK_ADB_SEED=42 python -m main run --mock-adb gui
```

The saves are in `~/.arow-demo/.arow/simulations/`. The changes to `HOME`
and `XDG_CONFIG_HOME` apply only to the launched process and its children.

### Windows PowerShell

Open a new PowerShell window in the repository root. Close that window
after the walkthrough so other commands don't inherit the demo settings.

```powershell
$env:LOCALAPPDATA = "$HOME\.arow-demo\Local"
$env:APPDATA = "$HOME\.arow-demo\Roaming"
$env:PYTHONPATH = "src"
$env:AROW_MOCK_ADB_SEED = "42"
.\.venv\Scripts\python.exe -m main run --mock-adb gui
```

The saves are in `$HOME\.arow-demo\Local\arow\simulations\`.

## Open your first map

1. Under **Available devices**, click a phone. If the map asks you to
   choose a device, click **Open device list** first.
2. Choose **Yes** in **Connecting to device**. Wait for the **Active** badge
   beside the phone. A highlight alone doesn’t confirm selection.
3. Open **Map**. Zoom in along a railway line until orange circles appear.
   Click one and check that **Simulated position** shows its latitude and
   longitude. See [how AROW checks the milestone](choose-a-simulated-position.md#choose-a-position).

Close AROW and repeat the launch command with the same folder and seed.
Check for the same active phone and coordinates. If either is missing,
see [which simulations reopen](reopening-simulations.md). If the map fails
to load, see [where to find the error](background-tasks.md#where-can-i-see-why-a-map-failed).

## Change the launch settings

- For different phones, use a fresh demo folder and change the integer in
  `AROW_MOCK_ADB_SEED`. Missing or invalid seeds let the phones vary.
- In an IDE, use the same environment settings for your platform. You can
  set `AROW_USE_MOCK_ADB=1` instead of passing `--mock-adb`. It also accepts
  `true` or `yes`, ignoring case and surrounding spaces.
- If startup looks for a real ADB binary, check that `--mock-adb` appears
  between `run` and `gui`, or that the launch environment enables mock mode.
  The seed alone doesn't enable it.

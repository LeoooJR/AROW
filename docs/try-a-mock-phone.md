# Try AROW without a phone

You can open the railway map and choose a simulated position with just the desktop app. AROW normally uses Android Debug Bridge (ADB) to discover and communicate with phones. In mock mode, a set of synthetic Android devices answers those requests. You can try device selection and pairing without installing ADB or connecting a phone.

If you already use AROW, mock mode shares the usual simulation folder. At startup, AROW deletes saved simulations whose phones it cannot match to the mock devices.

## Launch with repeatable devices

Start on a graphical desktop with Python 3.12 or later and `uv`. From the repository root, install the dependencies with `uv sync --dev`, then run the command for your shell. The seed gives you the same starting devices the next time you launch, so AROW can recognize the phone you selected.

**macOS or Linux**

```bash
PYTHONPATH=src AROW_MOCK_ADB_SEED=42 uv run python -m main run --mock-adb gui
```

**Windows PowerShell**

```powershell
$env:PYTHONPATH = "src"
$env:AROW_MOCK_ADB_SEED = "42"
uv run python -m main run --mock-adb gui
```

## Open your first map

1. Open **Available devices**. If the map says **Choose a device to open the map**, use **Open device list** to get there.
2. Select a mock phone and confirm the selection. Its row becomes **Active**.
3. Open the map and click a railway milestone. Once AROW checks the marker, its coordinates appear under **Simulated position**.

To follow what happens between the click and the coordinates appearing, read [how a phone selection becomes a simulation](choose-a-simulated-position.md).

## Change the launch settings

- For different starting devices, change the integer in `AROW_MOCK_ADB_SEED`. Omitting the seed or supplying an invalid value lets the generated data vary. A different set of phones can affect [which saved simulations reopen](reopening-simulations.md).
- To enable mock mode from an IDE or script, set `AROW_USE_MOCK_ADB=1` in its environment. It also accepts `true` or `yes`, ignoring case and surrounding spaces.
- If startup looks for a real ADB binary, check that `--mock-adb` appears between `run` and `gui`, or that the launch environment enables mock mode.

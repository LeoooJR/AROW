# What AROW remembers when you reopen a simulation

Choose a phone, open its railway map, and select a milestone. Next time you select that phone, AROW reuses its simulation, including the saved position. To try this across two launches with a mock phone, reuse the [same seed](try-a-mock-phone.md#launch-with-repeatable-devices).

## What gets saved?

AROW remembers the last phone you selected. For each simulation, it saves the phone identity and connections, the real and simulated positions, whether the desktop simulation is active, and where its map and log live. It saves changes as you work and tries to save everything again when you close the app. If a write fails, you can keep working, but the latest change may be missing on the next launch.

## Which simulation opens on startup?

AROW first discovers the phones it can see and checks the saves for the current mode. It uses the hardware identity to match a saved simulation to a phone, including when the same phone switches from USB to Wi-Fi. A save without a verified hardware identity stays on disk under the same retention limit.

| What AROW finds | What happens |
| --- | --- |
| Your last selected phone has an active connection | AROW selects it again and reopens its simulation. A saved milestone is checked against the railway data. |
| A matching phone is listed but offline or unauthorized | AROW restores its simulation but skips automatic selection for that phone. |
| A saved simulation has no verified hardware match | AROW keeps the save. When the phone returns with the same hardware identity, select it to reopen its simulation. |
| A saved simulation has invalid data | AROW removes the simulation from the index and deletes its directory, including its map and log. |

Opening the map rebuilds a missing or outdated cached map. New targets are
saved by line code, section rank, and exact position in metres. AROW reopens
that PK at its recorded coordinates. If the save only contains a legacy
kilometre target, the simulated position opens unset.

## How many simulations are kept?

AROW keeps up to 50 simulations for real phones and 50 for mock phones.
When a folder goes over its limit, AROW removes the least recently used
simulation and its files. Creating or reopening a simulation, changing its
position, and starting or stopping it all count as use.

## Where are the files?

| Platform | Real phones | Mock phones |
| --- | --- | --- |
| macOS and Linux | `~/.arow/simulations/` | `~/.arow/mock-simulations/` |
| Windows | `%LOCALAPPDATA%\arow\simulations\` | `%LOCALAPPDATA%\arow\mock-simulations\` |

Earlier versions may have stored mock saves in a regular `simulations/`
folder. Upgrading starts mock mode with its separate folder and leaves
existing files in place.

In the simulation folder, `index.json` lists the simulations AROW will try to restore. Each listed simulation has its own directory containing `simulation.json`, a log, and, once generated, an HTML file under `map/`.

A directory can exist without appearing in the index. Startup skips these directories. If the index contains invalid JSON or uses an unsupported format, AROW starts with an empty index and leaves the unlisted directories on disk.

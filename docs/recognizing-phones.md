# How AROW recognizes the same phone on USB and Wi-Fi

A phone can appear twice to Android Debug Bridge (ADB), once through its USB cable and once over Wi-Fi. In **Available devices**, AROW tries to show one entry for the handset. Its simulation belongs to that handset and can follow it from one connection to the other.

## What happens when the connection changes?

Imagine your working phone is connected by USB. At the next device refresh, AROW also sees it on Wi-Fi. If both connections report the same hardware serial, AROW groups them under the same phone and keeps using USB. If a later scan sees only Wi-Fi, that becomes the route for commands. Your selected phone and its simulation survive the switch.

AROW keeps the selected connection as long as it is active. When it needs another route, it tries active USB first, then active Wi-Fi. An offline connection keeps its last known active time.

## Why might one phone appear twice?

AROW can recognize a connection it has seen before or match two connections by a hardware serial. Two phones can share a manufacturer and model, so those details alone are insufficient to combine entries.

If a later scan establishes that two entries represent one handset, AROW combines them. A single simulation attached to either entry keeps its position and files. If each entry already has its own simulation, or if the hardware identities conflict, AROW rejects the refresh before changing the device list.

## What if the phone disappears?

A phone still listed as offline can remain known. If a completed scan no longer sees the phone through **any** connection, it disappears from the device list and AROW keeps its simulation. When the phone returns, select it again to reopen the saved position and map. See [which simulations reopen at launch](reopening-simulations.md#which-simulation-opens-on-startup).

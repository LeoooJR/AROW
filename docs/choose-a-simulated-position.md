# Follow a phone selection onto the railway map

In AROW, each phone has its own simulation. Choose a phone to tell the desktop which simulation you want to work on. Then choose a railway milestone to give that simulation a position. You can follow the whole sequence with a [mock phone](try-a-mock-phone.md).

## Choose the working phone

If the phone you want already has the **Active** badge, open **Map**.
Otherwise, click **Open device list** if the list is hidden. Click a phone
under **Available devices** and choose **Yes** in **Connecting to device**.
Wait for **Active** to appear beside the phone. AROW creates a simulation
the first time you select that phone and reopens it on later selections.

## Choose a position

1. Open **Map**. If you see **Preparing map**, wait for the railway lines to appear.
2. Zoom in along a line until you see orange circles. Each circle marks a
   milestone on a particular line and section. At zoom 10, markers appear every
   tenth kilometre where a PK is recorded. At zoom 14, the remaining recorded
   whole-kilometre markers appear. If you hid **Railway Features**, turn it
   back on to see the markers.
3. Click a circle. AROW resolves the exact line, section, and PK in the
   reference database. **Simulated position** shows the recorded latitude and
   longitude and **Start simulation** becomes available. **Real position**
   is a separate reading for the phone's own location.

These steps set the position on the desktop. Applying it on a handset is part
of the [planned desktop–mobile exchange](HOW_TO_mobile_communication.md#current-status).

## What if I switch phones before the coordinates appear?

The result belongs to the phone you had selected when you clicked the marker.
Switch back to that phone to see its position. If you click another milestone
for the same phone while the first check is running, the latest choice wins.
See [how AROW handles repeated requests](background-tasks.md#what-if-i-ask-again).

## What if the map fails to load?

**Map could not be generated** means phone selection succeeded but the map
failed to load. Check the [activity log and map worker logs](background-tasks.md#where-can-i-see-why-a-map-failed).

## What a signal tells you

A signal reports an event. The first signal from a marker click requests a
location check. The controller forwards the request to the model that owns
the simulation. A later signal carries the result back to the screen.
For the sequence of events, see the [marker validation diagram](../src/core/work/validate_simulation_marker_location_work.md).

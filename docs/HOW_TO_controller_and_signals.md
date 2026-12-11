# Follow a phone selection onto the railway map

In AROW, each phone has its own simulation. Choose a phone to tell the desktop which simulation you want to work on. Then choose a railway milestone to give that simulation a position. You can follow the whole sequence with a [mock phone](HOW_TO_mock_adb.md).

## Choose the working phone

At startup, AROW looks for phones and checks whether it can reopen the one you used last. If the map asks you to choose a device, click **Open device list**. Select a phone under **Available devices** and confirm. AROW creates a simulation on the first selection and reopens the existing one on later selections. The **Active** badge beside the phone tells you which phone you are working with.

## Choose a position

1. Open the map. On the first visit you may see **Preparing map** while AROW builds the railway map for this simulation.
2. Click a milestone marker. A milestone identifies a point along a particular railway line and section. AROW checks the marker against its railway data.
3. Look at **Simulated position**. Once AROW accepts the milestone, this row shows its latitude and longitude and the **Start simulation** control becomes available. **Real position** is a separate reading for the phone's own location.

These steps let you choose a position on the desktop. Applying it on a handset through the companion app is part of the [planned desktop–mobile exchange](HOW_TO_mobile_communication.md#current-status).

## What a signal tells you

A signal is a notification that something happened. Clicking a marker sends a request to check that location. A second signal reports the outcome. The controller connects those two parts of the interaction, passing the request to the model that owns the simulation and passing the confirmed position back to the screen. If you switch phones while the check runs, the result belongs to the phone you originally chose.

The same distinction explains a map error. **Map could not be generated** means the phone selection succeeded and the map failed to load. Check the activity log for details. For slow or repeated requests, see [what AROW does in the background](HOW_TO_async_jobs.md).

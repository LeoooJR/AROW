# What happens while AROW prepares a map or looks for phones?

When you open a simulation's map for the first time, AROW may show **Preparing map**. Building the map takes time, so AROW does that work in the background while the window continues to respond. When the result is ready, the desktop displays it if you are still viewing that simulation. Opening the map again reuses the saved HTML file if it still exists.

## What if I ask again?

| Action | What happens |
| --- | --- |
| Click **Refresh device list** during a scan | The scan already in progress supplies the result. AROW also requests a scan every 30 seconds. |
| Request the same map again while it is being built | Only the latest request for that simulation can update the view. Other simulations have their own map requests. |
| Click a second milestone while the first is being checked | The latest choice for that simulation takes precedence. An older result cannot overwrite it. |
| Delete a simulation while its map is being built | AROW cancels the request. Even if the worker finishes, its result cannot reopen the deleted simulation. |

If a job has a time limit and runs past it, AROW reports a failure. Work already running can finish in the background, but AROW discards the late result.

## Why is the window still open after I close it?

**Closing AROW** means shutdown is underway. AROW pauses automatic scans, lets startup finish if necessary, closes its Android connection service, and saves simulations. The window stays open during that sequence.

If **Shutdown is taking longer** appears, choose **Keep waiting** to let AROW close automatically when the remaining work finishes. **Force close** attempts to save simulation data and exits even if an operation is incomplete.

## Where can I see why a map failed?

Start with the activity log in the desktop app. For a detailed trace, look in the application's log directory for the main file named `<run_identifier>.log` and files named `<run_identifier>.worker-<pid>.log` with the same identifier. Map generation runs in a separate process, so its error may be in a worker file. To choose the directory yourself, see [the logging command](../README.md#write-structured-logs-to-a-chosen-directory).

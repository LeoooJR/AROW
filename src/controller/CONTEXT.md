# Controller boundaries

Keep blocking work on the shared runner so cancellation and shutdown account
for every job. A cancelled worker can still finish. For changes to the point
at which a result becomes visible, follow the [runner contract](runner.md).

Apply the model outcome before starting work that reads the new state. A late
callback may release only its own handle. A newer request may already own
the same job key.

During shutdown, keep Qt processing events while work drains. Startup
completion can schedule another job before the runtime is ready to close.

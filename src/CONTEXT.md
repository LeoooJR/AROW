# Application boundaries

Log a domain outcome once, in the layer that produces it. Reserve GUI-level
INFO messages for explicit user actions. Forwarding a result to the screen
should not produce a second account of the operation.

Keep sensitive values out of free-form messages so field redaction applies.
Give process workers separate log files under the same run identifier because
independent sinks cannot safely rotate the same file.

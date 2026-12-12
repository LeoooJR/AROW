# Reusable GUI components

Keep domain decisions in the consuming block. Treat object names used by the
stylesheet as part of the component's public interface.

Let owners act on a confirmed choice. Dismissing a card or cancelling a file
dialog must leave pairing, shutdown, and file writes untouched.

Preserve meaning when presentation changes. An elided file path still needs
its full value for actions and resizing. Icon-only actions need accessible
names, and a status must remain distinguishable without color.

Treat segmented input as one field for paste and backspace. A toast can
outlive the window that triggered it, so bind its timers and animations to
the toast's own lifetime.

# Desktop presentation

Keep dimensions and timings local to the widget family that needs them.
Promote a value to the shared theme when it is a design choice that should
change across families together.

After changing a Qt resource or its manifest, rebuild the generated module
from the repository root.

```sh
uv run pyside6-rcc src/gui/ressources.qrc -o src/gui/ressources_rc.py
```

Connect widget signals after the children used by their handlers exist.
Let initialization errors reach the caller. A partially initialized widget
can appear usable even when its handlers were never connected.

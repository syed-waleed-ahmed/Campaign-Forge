"""Load the current code when the running process still holds an older version of it.

Streamlit forgets changed modules only through the file watchers of open sessions. When
Community Cloud pulls an update while nobody has the app open, no watcher sees it: the
process keeps the old ``campaign_forge`` in memory, and visitors get the previous release
until someone reboots the app by hand.
"""

from __future__ import annotations

import importlib
import re
import sys
import threading
from pathlib import Path

import streamlit as st

_PACKAGE = "campaign_forge"
_lock = threading.Lock()


def reload_if_stale(source: Path) -> bool:
    """Forget the package if it was imported from an older version of ``source``.

    True if it did. Only a checkout can be refreshed this way: a copy installed in
    site-packages stays as it is, because only reinstalling changes it.
    """
    with _lock:
        package = sys.modules.get(_PACKAGE)
        loaded_from = getattr(package, "__file__", None)
        init = source / _PACKAGE / "__init__.py"
        if loaded_from is None or not init.is_file():
            return False
        if Path(loaded_from).resolve() != init.resolve():
            return False
        current = re.search(r'^__version__ = "([^"]+)"', init.read_text(encoding="utf-8"), re.M)
        if current is None or current.group(1) == getattr(package, "__version__", None):
            return False
        for name in list(sys.modules):
            if name.partition(".")[0] == _PACKAGE:
                del sys.modules[name]
        importlib.invalidate_caches()
    # The shared deployment is an instance of a class just forgotten. Its daily live-run
    # count starts again, as it does after a reboot.
    st.cache_resource.clear()
    st.cache_data.clear()
    return True

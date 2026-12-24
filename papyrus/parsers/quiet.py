"""Protect CLI output and MCP stdio from third-party Python and native logs."""

import os
import sys
from contextlib import contextmanager, redirect_stdout
from threading import RLock


# dup2 and redirect_stdout both affect the whole process. Overlapping redirects
# could otherwise restore the wrong descriptor when batch threads finish.
_stdout_lock = RLock()


@contextmanager
def suppress_library_stdout():
    with _stdout_lock, open(os.devnull, "w", encoding="utf-8") as sink:
        sys.stdout.flush()
        saved = os.dup(1)
        try:
            os.dup2(sink.fileno(), 1)
            with redirect_stdout(sink):
                yield
        finally:
            os.dup2(saved, 1)
            os.close(saved)

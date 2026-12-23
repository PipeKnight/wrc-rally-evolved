"""Serialize whole phone series, including APK replacement and restoration."""
from contextlib import contextmanager,closing
import os
from pathlib import Path
import sqlite3
from threading import local


_owner=local()


@contextmanager
def phone():
    # A standalone screen and the same screen inside a longer series both
    # need exclusion. Only the owning process and thread can nest a lease.
    # run_pilot children remain under the parent's lease.
    if getattr(_owner,"pid",None)==os.getpid():
        yield
        return
    root=Path(__file__).resolve().parents[1]/"local/android"
    root.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(root/"phone-slot.db",timeout=86400)) as db:
        db.execute("BEGIN EXCLUSIVE")
        _owner.pid=os.getpid()
        try:
            yield
        finally:
            del _owner.pid

"""Read-only access to SQLite files, independent of what they contain.

Quiz files are built outside this app and uploaded into QUIZ_DIR, so the app
only ever opens them read-only. How they are named and queried belongs to the
features that read them.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

# Container path of the quiz directory. docker-compose bind-mounts the host
# `sqlite/data/` here read-only; the builder uploads files into it over SFTP.
QUIZ_DIR = Path("/data/quizzes")

# Upper bound for memory-mapping a quiz file, not an allocation: SQLite maps
# only the file's size (about 10MB now) and pages are shared with the OS page
# cache, so mmap skips copying each page into SQLite's own cache. 64MB leaves
# room for the word pool to grow about 3x; any part beyond it is read normally.
# Largest value a SQLite INTEGER can hold; binding a larger int raises OverflowError.
SQLITE_MAX_INTEGER = 2**63 - 1

MMAP_SIZE = 64 * 1024 * 1024


def connect_readonly(path: Path) -> sqlite3.Connection:
    # mode=ro also prevents creating an empty database when the path is missing.
    # immutable=1 skips locking and change detection: files are never modified
    # in place, only replaced by renaming a new file over them.
    # Truncating a mapped file in place would kill the worker with SIGBUS;
    # the rename-only replacement above rules that out.
    uri = f"{path.resolve().as_uri()}?mode=ro&immutable=1"
    conn = sqlite3.connect(uri, uri=True)
    conn.execute(f"PRAGMA mmap_size = {MMAP_SIZE}")
    return conn


def open_readonly(path: Path) -> closing[sqlite3.Connection]:
    """`connect_readonly` as a context manager that closes the connection."""
    return closing(connect_readonly(path))

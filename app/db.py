import os
import sqlite3
from contextlib import contextmanager

DB_PATH = os.environ.get(
    "BLOODBANK_DB",
    os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "bloodbank.db"),
)


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

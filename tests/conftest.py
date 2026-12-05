import os
import sys

ROOT = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, ROOT)

TEST_DB = os.path.join(ROOT, "data", "test_bloodbank.db")
os.environ["BLOODBANK_DB"] = TEST_DB
os.environ.pop("OPENAI_API_KEY", None)  # force deterministic planner in tests

import data.generate_data as generate_data  # noqa: E402


def _regenerate(scenario="normal", seed=42):
    import random

    random.seed(seed)
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)
    import sqlite3

    conn = sqlite3.connect(TEST_DB)
    generate_data.build_schema(conn)
    generate_data.seed_hospitals(conn)
    hospital_ids = list(range(1, len(generate_data.HOSPITALS) + 1))
    generate_data.seed_units(conn, scenario, hospital_ids)
    generate_data.seed_usage(conn, scenario, hospital_ids)
    generate_data.seed_donors(conn)
    conn.commit()
    conn.close()


_regenerate()

import pytest


@pytest.fixture
def fresh_db():
    _regenerate()
    yield TEST_DB

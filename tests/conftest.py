"""Shared setup, and a record of every test session in results.db (table test_runs)."""

import datetime
import json
import os
import sqlite3
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_started = time.monotonic()
_outcomes = {}


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    import db
    monkeypatch.setattr(db, "DB_FILE", str(tmp_path / "test.db"))
    return db


def pytest_runtest_logreport(report):
    if report.when == "call" or report.outcome != "passed":
        _outcomes[report.nodeid] = report.outcome


def pytest_sessionfinish(session, exitstatus):
    failed = sorted(k for k, v in _outcomes.items() if v == "failed")
    con = sqlite3.connect(os.path.join(ROOT, "results.db"))
    with con:
        con.execute("CREATE TABLE IF NOT EXISTS test_runs (id INTEGER PRIMARY KEY, created TEXT, "
                    "passed INTEGER, failed INTEGER, seconds REAL, failed_tests TEXT)")
        con.execute("INSERT INTO test_runs (created, passed, failed, seconds, failed_tests) VALUES (?, ?, ?, ?, ?)",
                    (datetime.datetime.now().isoformat(timespec="seconds"),
                     sum(v == "passed" for v in _outcomes.values()), len(failed),
                     round(time.monotonic() - _started, 2), json.dumps(failed)))
    con.close()

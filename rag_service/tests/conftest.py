"""Strict mode: with REQUIRE_SERVICES=1 a skipped test is a failure.

Several tests skip when PostgreSQL, Ollama or the built corpora are missing.
That keeps a bare checkout usable, but a run where the database was down looks
green while checking nothing. CI and pre-merge runs set REQUIRE_SERVICES=1.
"""

import os

import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if os.environ.get("REQUIRE_SERVICES") != "1":
        return
    if report.skipped and not hasattr(report, "wasxfail"):
        reason = report.longrepr[2] if isinstance(report.longrepr, tuple) else str(report.longrepr)
        report.outcome = "failed"
        report.longrepr = f"skipped under REQUIRE_SERVICES=1: {reason}"

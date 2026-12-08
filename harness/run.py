import os
import sys
from pathlib import Path
from unittest import TextTestResult


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.conf import settings
from django.core import checks
from django.core.management import call_command
from django.db import connections
from django.db.utils import Error as DatabaseError
from django.test.runner import DiscoverRunner

from harness.analyzer import analyze_codebase, render_report


class RecordingResult(TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records = []

    def _record(self, test, status, detail=""):
        self.records.append(
            {"name": test.id(), "status": status, "detail": detail}
        )

    def addSuccess(self, test):
        super().addSuccess(test)
        self._record(test, "PASS")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._record(test, "FAIL", err[0].__name__)

    def addError(self, test, err):
        super().addError(test, err)
        self._record(test, "FAIL", err[0].__name__)

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._record(test, "WARNING", reason)

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._record(test, "WARNING", "expected failure")

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._record(test, "FAIL", "unexpected success")

    def printErrors(self):
        for test, _ in self.failures:
            self.stream.writeln(f"FAIL: {test.id()}")
        for test, _ in self.errors:
            self.stream.writeln(f"ERROR: {test.id()}")


class HarnessTestRunner(DiscoverRunner):
    def run_suite(self, suite, **kwargs):
        result = super().run_suite(suite, **kwargs)
        self.records.extend(result.records)
        return result

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records = []

    def get_resultclass(self):
        return RecordingResult


def _check_project(extra_warnings):
    try:
        errors = checks.run_checks()
    except Exception as exc:
        extra_warnings.append(
            f"Django system checks raised {type(exc).__name__}."
        )
        return [{"name": "Django system checks", "status": "FAIL",
                 "detail": type(exc).__name__}]
    if errors:
        return [
            {
                "name": f"Django system check: {error.id or 'configuration'}",
                "status": "FAIL",
                "detail": error.msg,
            }
            for error in errors
        ]
    return [{"name": "Django system checks", "status": "PASS"}]


def _check_migrations():
    try:
        call_command(
            "makemigrations",
            check=True,
            dry_run=True,
            verbosity=0,
            interactive=False,
        )
    except (SystemExit, Exception) as exc:
        return {
            "name": "Migration/model state check",
            "status": "FAIL",
            "detail": type(exc).__name__,
        }
    return {"name": "Migration/model state check", "status": "PASS"}


def _run_tests(labels):
    runner = HarnessTestRunner(
        verbosity=1,
        interactive=False,
        keepdb=False,
        parallel=0,
    )
    failures = runner.run_tests(labels)
    return runner.records, failures


def _database_test_name_guard():
    config = settings.DATABASES.get("default", {})
    production_name = config.get("NAME")
    if not production_name:
        return False, "The default database NAME is not configured."
    test_name = f"test_{production_name}"
    if test_name == production_name:
        return False, "The generated test database name matches the configured database."
    config.setdefault("TEST", {})["NAME"] = test_name
    return True, ""


def main():
    os.chdir(ROOT)
    analysis = analyze_codebase(ROOT)
    records = _check_project(analysis["warnings"])
    records.append(_check_migrations())

    pure_records, pure_failures = _run_tests(
        ["harness.tests.PureHarnessTests"]
    )
    records.extend(pure_records)
    failure_count = pure_failures
    extra_warnings = []

    database_ready, reason = _database_test_name_guard()
    if database_ready:
        try:
            db_records, db_failures = _run_tests(
                ["harness.tests.APISmokeTests", "places"]
            )
            records.extend(db_records)
            failure_count += db_failures
        except (DatabaseError, OSError, RuntimeError) as exc:
            failure_count += 1
            records.append(
                {
                    "name": "Isolated database/API test setup",
                    "status": "FAIL",
                    "detail": type(exc).__name__,
                }
            )
            extra_warnings.append(
                "Database-backed tests could not start; verify PostgreSQL "
                "availability and test-database creation permissions. "
                "Production data was not queried."
            )
            records.append(
                {
                    "name": "Database-backed tests (API, model, and DB connection coverage)",
                    "status": "WARNING",
                    "detail": "Not run because isolated test database setup failed.",
                }
            )
    else:
        extra_warnings.append(reason)
        records.append(
            {
                "name": "Database-backed tests (API, model, and DB connection coverage)",
                "status": "WARNING",
                "detail": "Not run because database configuration is incomplete.",
            }
        )

    output = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "harness" / "report.md"
    output.write_text(
        render_report(analysis, records, extra_warnings, failure_count),
        encoding="utf-8",
    )
    for alias in connections:
        connections[alias].close()

    print(f"\nHarness report: {output}")
    print(
        "Summary: "
        f"{sum(item['status'] == 'PASS' for item in records)} passed, "
        f"{sum(item['status'] == 'FAIL' for item in records)} failed, "
        f"{sum(item['status'] == 'WARNING' for item in records)} test warning/not run, "
        f"{len(analysis['warnings']) + len(extra_warnings)} code/configuration warnings."
    )
    return 1 if failure_count else 0


if __name__ == "__main__":
    raise SystemExit(main())

# Wander India Codebase Harness

Run the harness from the repository root with the project's Python environment:

```powershell
.\venv\Scripts\python.exe harness\run.py
```

An optional first argument selects a report output path:

```powershell
.\venv\Scripts\python.exe harness\run.py harness\report.md
```

The harness runs Django system checks, checks model/migration consistency,
analyzes imports/configuration/routes/models/external hosts, runs pure feature
tests, and runs API/model tests with synthetic fixtures in Django's temporary
test database. Outbound geocoding is mocked. It does not call production
management commands or inspect production rows.

The Markdown report distinguishes **PASS**, **FAIL**, and **WARNING**. A
database-backed test is never reported as passed when it could not run. The
harness exits with status 1 when a check or test fails and status 0 when checks
complete without failures (warnings may still be present). Secret values,
database passwords, and API keys are not written to the report.

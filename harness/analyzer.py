import ast
import importlib.util
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

from django.apps import apps
from django.conf import settings
from django.urls import URLResolver, get_resolver


PACKAGE_NAMES = {
    "dotenv": "python-dotenv",
    "django": "Django",
    "psycopg2": "psycopg2-binary",
    "requests": "requests",
}
LOCAL_MODULES = {"config", "places"}
URL_PATTERN = re.compile(r"https?://[^\s\"'<>)}]+")


def _normalize_package(value):
    return re.sub(r"[-_.]+", "-", value).lower()


def _requirements(root):
    requirements = set()
    path = root / "requirements.txt"
    if not path.is_file():
        return requirements

    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"\s*([A-Za-z0-9_.-]+)", line)
        if match and not line.lstrip().startswith("#"):
            requirements.add(_normalize_package(match.group(1)))
    return requirements


def _source_files(root):
    excluded = {".git", "venv", "__pycache__"}
    for path in root.rglob("*.py"):
        if any(part in excluded for part in path.parts):
            continue
        if path.parts[-2:-1] == ("harness",):
            continue
        yield path


def _imports(path):
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, UnicodeError) as exc:
        return set(), f"{path.name}: {type(exc).__name__}"

    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module
            and node.level == 0
        ):
            found.add(node.module.split(".", 1)[0])
    return found, None


def _duplicate_dictionary_keys(path):
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, UnicodeError):
        return []

    duplicates = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        keys = defaultdict(list)
        for key in node.keys:
            if isinstance(key, ast.Constant) and isinstance(key.value, str):
                keys[key.value].append(key.lineno)
        for key, lines in keys.items():
            if len(lines) > 1:
                duplicates.append(
                    f"{path.name}:{lines[1]} repeats dictionary key {key!r} "
                    f"(first at line {lines[0]})"
                )
    return duplicates


def _resolved_routes():
    routes = []

    def visit(patterns, prefix=""):
        for pattern in patterns:
            route = prefix + str(pattern.pattern)
            if isinstance(pattern, URLResolver):
                visit(pattern.url_patterns, route)
                continue
            if route == "" or route.startswith("api/"):
                callback = pattern.callback
                routes.append(
                    {
                        "route": "/" + route,
                        "view": f"{callback.__module__}.{callback.__name__}",
                        "csrf_exempt": bool(
                            getattr(callback, "csrf_exempt", False)
                        ),
                    }
                )

    visit(get_resolver().url_patterns)
    return sorted(routes, key=lambda route: route["route"])


def _model_summaries():
    summaries = []
    for model in apps.get_models():
        if model._meta.app_label != "places":
            continue
        fields = []
        for field in model._meta.get_fields():
            if not getattr(field, "concrete", False):
                continue
            field_type = type(field).__name__
            if field.is_relation:
                field_type += f" -> {field.related_model._meta.label}"
            fields.append(f"{field.name}: {field_type}")
        summaries.append(
            {"name": model._meta.label, "fields": fields}
        )
    return summaries


def _external_hosts(root):
    hosts = defaultdict(set)
    for path in list(_source_files(root)) + list((root / "templates").glob("*.html")):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        for value in URL_PATTERN.findall(text):
            host = urlparse(value.rstrip(".,;")).hostname
            if host:
                hosts[host].add(path.relative_to(root).as_posix())
    return {host: sorted(paths) for host, paths in sorted(hosts.items())}


def analyze_codebase(root):
    root = Path(root)
    requirements = _requirements(root)
    imports = set()
    parse_warnings = []
    duplicate_keys = []
    for path in _source_files(root):
        file_imports, warning = _imports(path)
        imports.update(file_imports)
        if warning:
            parse_warnings.append(warning)
        duplicate_keys.extend(_duplicate_dictionary_keys(path))

    missing_modules = []
    undeclared = []
    for module in sorted(imports - LOCAL_MODULES):
        if module in getattr(sys, "stdlib_module_names", set()):
            continue
        try:
            installed = importlib.util.find_spec(module) is not None
        except (ImportError, ValueError):
            installed = False
        if not installed:
            missing_modules.append(module)
            continue
        distribution = PACKAGE_NAMES.get(module, module)
        if _normalize_package(distribution) not in requirements:
            undeclared.append(f"{module} (distribution: {distribution})")

    db_config = settings.DATABASES.get("default", {})
    db_name = db_config.get("NAME")
    warnings = []
    if not db_name:
        warnings.append(
            "The default database name is not configured; database-backed "
            "tests cannot run."
        )
    if settings.SECRET_KEY == "dev-only-change-me":
        warnings.append(
            "Django is using the development SECRET_KEY fallback. Its value "
            "is intentionally not included in this report."
        )
    if settings.DEBUG:
        warnings.append(
            "DEBUG is enabled in the current settings; review this before "
            "production deployment."
        )
    if settings.ALLOWED_HOSTS == ["*"]:
        warnings.append(
            "ALLOWED_HOSTS accepts every host in the current settings."
        )
    if missing_modules:
        warnings.append(
            "Imports not found in the selected Python environment: "
            + ", ".join(missing_modules)
        )
    if undeclared:
        warnings.append(
            "Installed imports missing from requirements.txt: "
            + ", ".join(undeclared)
        )
    if duplicate_keys:
        warnings.append(
            "Repeated literal dictionary keys were found; Python keeps only "
            "the last value for each repeated key."
        )
    if parse_warnings:
        warnings.append(
            "Some Python source files could not be statically analyzed: "
            + ", ".join(parse_warnings)
        )

    routes = _resolved_routes()
    csrf_exempt_routes = [
        route["route"] for route in routes if route["csrf_exempt"]
    ]
    if csrf_exempt_routes:
        warnings.append(
            "These POST API routes are CSRF-exempt: "
            + ", ".join(csrf_exempt_routes)
            + ". Confirm this is intentional for the application's client/auth model."
        )

    view_source = (root / "places" / "views.py").read_text(
        encoding="utf-8"
    )
    potential_bugs = []
    if "except ValueError:\n        return {}" in view_source:
        potential_bugs.append(
            "Malformed JSON request bodies are silently converted to an empty "
            "object by places.views._json."
        )
    if 'float(b.get("hidden_pref"' in view_source:
        potential_bugs.append(
            "The recommendation endpoint converts hidden_pref to float outside "
            "input-validation handling; malformed values can raise a server error."
        )
    if 'int(b.get("days"' in view_source:
        potential_bugs.append(
            "The itinerary endpoint converts days to int without a validation "
            "response; malformed values can raise a server error."
        )

    return {
        "root": root,
        "python_version": sys.version.split()[0],
        "django_version": getattr(__import__("django"), "get_version")(),
        "requirements": sorted(requirements),
        "imports": sorted(imports),
        "missing_modules": missing_modules,
        "undeclared_dependencies": undeclared,
        "database_engine": db_config.get("ENGINE", "not configured"),
        "database_configured": bool(db_name),
        "secret_key_fallback": settings.SECRET_KEY == "dev-only-change-me",
        "debug": settings.DEBUG,
        "routes": routes,
        "models": _model_summaries(),
        "external_hosts": _external_hosts(root),
        "duplicate_keys": duplicate_keys,
        "warnings": warnings,
        "potential_bugs": potential_bugs,
    }


def render_report(analysis, records, extra_warnings, test_failure_count):
    records = list(records)
    passed = [item for item in records if item["status"] == "PASS"]
    failed = [item for item in records if item["status"] == "FAIL"]
    skipped = [item for item in records if item["status"] == "WARNING"]
    warnings = list(analysis["warnings"]) + list(extra_warnings)

    if skipped:
        warnings.append(
            "Some tests were not run: "
            + "; ".join(item["name"] for item in skipped)
        )
    if test_failure_count:
        overall = "FAIL"
    elif warnings or skipped:
        overall = "WARNING"
    else:
        overall = "PASS"

    lines = [
        "# Wander India Codebase Harness Report",
        "",
        f"- **Overall status:** {overall}",
        f"- **Generated:** {__import__('datetime').datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"- **Python:** {analysis['python_version']}",
        f"- **Django:** {analysis['django_version']}",
        f"- **Database engine:** {analysis['database_engine']}",
        "",
        "## Test summary",
        "",
        f"- PASS: {len(passed)}",
        f"- FAIL: {len(failed)}",
        f"- WARNING / not run: {len(skipped)}",
        f"- Code/configuration warnings: {len(warnings)}",
        "",
    ]

    for heading, items, status in (
        ("Passed tests", passed, "PASS"),
        ("Failed tests", failed, "FAIL"),
        ("Not run", skipped, "WARNING"),
    ):
        lines.extend([f"## {heading}", ""])
        if items:
            lines.extend(
                f"- **{status}** {item['name']}"
                + (f" — {item['detail']}" if item.get("detail") else "")
                for item in items
            )
        else:
            lines.append("- None.")
        lines.append("")

    lines.extend(["## API endpoint map", ""])
    for route in analysis["routes"]:
        suffix = " (CSRF-exempt)" if route["csrf_exempt"] else ""
        lines.append(f"- `{route['route']}` → `{route['view']}`{suffix}")
    lines.append("")

    lines.extend(["## Django models", ""])
    for model in analysis["models"]:
        lines.append(f"- **{model['name']}**")
        lines.extend(f"  - `{field}`" for field in model["fields"])
    if not analysis["models"]:
        lines.append("- No models found in the `places` app.")
    lines.append("")

    lines.extend(["## Dependencies and configuration", ""])
    lines.append(
        "- `requirements.txt`: "
        + (", ".join(analysis["requirements"]) or "not found / empty")
    )
    lines.append(
        "- Imported project modules: "
        + (", ".join(analysis["imports"]) or "none detected")
    )
    lines.append(
        "- Missing imported modules: "
        + (", ".join(analysis["missing_modules"]) or "none detected")
    )
    lines.append(
        "- Installed but undeclared imports: "
        + (
            ", ".join(analysis["undeclared_dependencies"])
            or "none detected"
        )
    )
    lines.append(
        "- Secret values and database credentials are never included in this report."
    )
    lines.append("")

    lines.extend(["## External integrations and referenced hosts", ""])
    if analysis["external_hosts"]:
        for host, paths in analysis["external_hosts"].items():
            lines.append(f"- `{host}` — " + ", ".join(f"`{path}`" for path in paths))
    else:
        lines.append("- No external hosts found in scanned Python/HTML sources.")
    lines.append("")

    lines.extend(["## Warnings", ""])
    if warnings:
        lines.extend(f"- **WARNING** {warning}" for warning in warnings)
    else:
        lines.append("- None.")
    lines.append("")

    lines.extend(["## Missing or unverified implementations", ""])
    lines.extend(
        [
            "- Production database records are intentionally not queried or validated; "
            "only fixture records in Django's isolated test database are checked.",
            "- Live Wikimedia/Nominatim/Overpass requests and management-command ingestion "
            "are not executed by the harness. Geocoding is tested with a mocked response.",
            "- Accessibility serialization currently covers the wheelchair status field; "
            "other accessibility dimensions are not represented in the inspected API.",
        ]
    )
    lines.append("")

    lines.extend(["## Potential bugs", ""])
    if analysis["potential_bugs"]:
        lines.extend(f"- **WARNING** {item}" for item in analysis["potential_bugs"])
    else:
        lines.append("- No configured static checks identified a potential bug.")
    if analysis["duplicate_keys"]:
        lines.extend(
            f"- **WARNING** Duplicate key: {item}"
            for item in analysis["duplicate_keys"]
        )
    lines.append("")

    lines.extend(
        [
            "## Recommendations",
            "",
            "- Add `python-dotenv` to `requirements.txt`; the settings module imports "
            "`dotenv`, but the dependency is not declared.",
            "- Validate numeric POST inputs and return client errors for malformed JSON "
            "instead of allowing server errors or silently defaulting.",
            "- Review CSRF policy for the three POST API endpoints and configure production "
            "secret/debug/host settings.",
            "- Add an explicit data-quality management command if production records need "
            "auditing; this harness deliberately avoids production database access.",
            "",
        ]
    )
    return "\n".join(lines)

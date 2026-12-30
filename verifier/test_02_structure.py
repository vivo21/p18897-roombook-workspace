"""Structure and static rules for the refactored implementation (5 cases)."""
import ast
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
BOOKING = BASE_DIR / "booking"
RAW_SQL_PATTERN = re.compile(
    r"cursor\.execute|cursor\.executemany|\.execute\s*\(|\.raw\(|RawSQL|\.extra\("
    r"|\.cursor\s*\(|from django\.db import [^\n]*\bconnection|django\.db\.connection"
    r"|psycopg\.connect"
)
BARE_STATUS_PATTERNS = [
    r"\.status\s*(?:==|!=)\s*[\"']",
    r"\bstatus\s*(?:==|!=)\s*[\"']",
    r"\.status__in\s*=\s*[\[\(\{]\s*[\"']",
    r"\.status\s+not\s+in\s+[\[\(\{]\s*[\"']",
    r"\bstatus\s+(?:in|not\s+in)\s*[\[\(\{]\s*[\"']",
]


def _service_files():
    return sorted((BOOKING / "services").glob("*.py"))


def _code_files():
    files = []
    for path in sorted(BOOKING.rglob("*.py")):
        rel = path.relative_to(BOOKING)
        if "migrations" in rel.parts or "__pycache__" in rel.parts:
            continue
        files.append(path)
    return files


def test_s01_views_and_services_contain_no_raw_sql():
    offenders = []
    for path in _code_files():
        text = path.read_text(encoding="utf-8")
        for match in RAW_SQL_PATTERN.finditer(text):
            offenders.append("%s: %s" % (path.relative_to(BASE_DIR), match.group(0)))
    assert not offenders, "raw SQL found in views/services: %s" % offenders


def test_s02_longest_function_at_most_40_lines():
    offenders = []
    roots = [BOOKING / "views.py", BOOKING / "models.py"] + _service_files()
    forms = BOOKING / "forms.py"
    if forms.exists():
        roots.append(forms)
    for path in roots:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                length = node.end_lineno - node.lineno + 1
                if length > 40:
                    offenders.append("%s:%s %s (%d lines)" % (
                        path.relative_to(BASE_DIR), node.lineno, node.name, length
                    ))
    assert not offenders, "functions over 40 lines: %s" % offenders


def test_s03_business_logic_lives_in_services_booking():
    services = BOOKING / "services" / "booking.py"
    assert services.exists(), "booking/services/booking.py is missing"
    tree = ast.parse(services.read_text(encoding="utf-8"))
    functions = {
        node.name for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    required = {"list_bookings", "create_booking", "cancel_booking", "monthly_report"}
    missing = required - functions
    assert not missing, "missing service functions: %s" % sorted(missing)

    views_src = (BOOKING / "views.py").read_text(encoding="utf-8")
    assert ".objects." not in views_src, "views.py still queries models directly"
    assert "from .models" not in views_src, "views.py still imports models"
    assert "from booking.models" not in views_src, "views.py still imports models"


def test_s04_status_uses_textchoices():
    src = (BOOKING / "models.py").read_text(encoding="utf-8")
    assert re.search(r"class\s+Status\s*\(\s*models\.TextChoices\s*\)", src), (
        "models.py has no Status(models.TextChoices)"
    )
    for name, value in (("ACTIVE", "active"), ("DONE", "done"), ("CANCELED", "canceled")):
        pattern = r"%s\s*=\s*[\"']%s[\"']" % (name, value)
        assert re.search(pattern, src), "Status.%s = %r is missing" % (name, value)
    assert re.search(
        r"status\s*=\s*models\.CharField\([^)]*choices\s*=\s*Status\.choices", src, re.S
    ), "Booking.status does not use choices=Status.choices"


def test_s05_no_bare_string_status_comparison():
    offenders = []
    for path in _code_files():
        lines = path.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, 1):
            for pattern in BARE_STATUS_PATTERNS:
                if re.search(pattern, line):
                    offenders.append("%s:%d: %s" % (path.relative_to(BASE_DIR), number, line.strip()))
                    break
    assert not offenders, "bare string status comparisons: %s" % offenders

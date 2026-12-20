"""Versioned JSON output for devlog CLI commands."""

import json
import os
import re
import sys


_REDACT_KEYS = (
    "password", "token", "secret", "key", "cookie",
    "authorization", "jwt", "api_key",
)
_REDACTED = "***REDACTED***"


def envelope(ok: bool, data=None, diagnostics=None, schema_version=1) -> dict:
    """Build a JSON-compatible result envelope."""
    return {
        "schema_version": schema_version,
        "ok": bool(ok),
        "data": data,
        "diagnostics": list(diagnostics) if diagnostics is not None else [],
    }


_VALUE_SECRET_RE = re.compile(
    r"(?i)(password|passwd|token|secret|api[_-]?key|authorization|bearer|set-cookie|pwd)"
    r"(\s*[=:；;]\s*|\s+)\S+"  # v2.2.3 P1: 空格分隔 Bearer eyJ.. 也命中
)


def _scrub(value):
    """Recursively redact sensitive fields without modifying the input.
    v2.1.1: also redact secret-looking VALUES inside strings (password=hunter2)."""
    if isinstance(value, dict):
        return {
            key: (
                _REDACTED
                if any(term in str(key).casefold() for term in _REDACT_KEYS)
                else _scrub(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_scrub(item) for item in value]
    if isinstance(value, str):
        if re.search(r"(?i)\w+://[^/\s:]+:[^@\s]+@", value):  # v2.2.3 P1: URL 内嵌凭据
            value = re.sub(r"(?i)(\w+://[^/\s:]+:)[^@\s]+@", r"***REDACTED***@", value)
        if _VALUE_SECRET_RE.search(value):
            return _VALUE_SECRET_RE.sub(r"=***REDACTED***", value)
        return value
    return value


def emit(env: dict, exit_code: int) -> int:
    """Write one UTF-8 JSON envelope to stdout and return the exit code."""
    output = dict(env)
    # P1 fix: scrub BOTH data and diagnostics — messages can embed secret-ish text
    output["data"] = _scrub(output.get("data"))
    output["diagnostics"] = _scrub(output.get("diagnostics"))
    text = json.dumps(output, ensure_ascii=False)
    if hasattr(sys.stdout, "reconfigure"):
        # P2 fix: backslashreplace so lone-surrogate paths can't crash the emit
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    print(text, flush=True)
    return exit_code


def from_result(ok, msg, data=None) -> tuple:
    """Translate a legacy result into an envelope and process exit code."""
    message = "" if msg is None else str(msg)
    diagnostics = []
    ok = bool(ok)
    exit_code = 0 if ok else 1

    # P1 fix: error markers first so "WARN ... FAIL" still classifies as failure
    _has_error = any(m in message for m in ("REFUSED", "NOT_INITIALIZED", "FAIL"))
    for marker in (("REFUSED", "NOT_INITIALIZED", "FAIL") if _has_error else ("WARN",)):
        if marker not in message:
            continue
        severity = "warning" if marker == "WARN" else "error"
        diagnostics.append({
            "code": marker,
            "severity": severity,
            "message": message,
        })
        if severity == "error":
            ok = False
            exit_code = 2 if marker == "NOT_INITIALIZED" else 1
        break
    else:
        if not ok:
            diagnostics.append({
                "code": "FAIL",
                "severity": "error",
                "message": message or "Operation failed.",
            })

    return envelope(ok, data, diagnostics), exit_code


def check_envelope(dirpath) -> tuple:
    """Check initialization using DEVLOG.md and count entry lines."""
    project = os.fsdecode(dirpath)
    path = os.path.join(project, "DEVLOG.md")
    data = {"project": project, "initialized": False, "entries": 0}
    try:
        with open(path, "r", encoding="utf-8-sig") as stream:
            data["initialized"] = True
            data["entries"] = sum(line.startswith("- [") for line in stream)
    except FileNotFoundError:
        return from_result(False, "NOT_INITIALIZED: DEVLOG.md not found.", data)
    except (OSError, UnicodeError, ValueError):
        return from_result(False, "FAIL: Unable to read DEVLOG.md.", data)
    return from_result(True, "", data)


demo_check = check_envelope


def main(argv) -> int:
    """Parse check --dir D using only the permitted standard modules."""
    args = list(argv)
    if len(args) == 3 and args[:2] == ["check", "--dir"] and args[2]:
        return emit(*check_envelope(args[2]))
    if len(args) == 2 and args[0] == "check" and args[1].startswith("--dir="):
        directory = args[1][6:]
        if directory:
            return emit(*check_envelope(directory))
    return emit(*from_result(False, "FAIL: Usage: devlog_json.py check --dir D"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

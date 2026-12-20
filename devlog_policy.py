"""Configurable devlog entry validation and optional AI note polishing."""

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path


_HINTS = {
    "NOTE_TOO_LONG": "Shorten notes to the configured character limit.",
    "REQUIRE_EVIDENCE": "Provide evidence for a GO entry.",
    "REQUIRE_NEXT": "Provide the next action for a WIP entry.",
    "REQUIRE_REASON": "Include a reason using '原因', 'reason', or 'because'.",
}

_SYSTEM_PROMPT = (
    "你是多智能体开发日志编辑：把开发者的简短中文笔记润色成一条信息密度高的 "
    "devlog note（保留事实/数字/文件名，不添加新事实，<=200字），只输出润色后文本"
)


def _print(text, file=None):
    """Preserve Unicode where supported, escaping unencodable characters."""
    stream = sys.stdout if file is None else file
    encoding = getattr(stream, "encoding", None) or "utf-8"
    safe = str(text).encode(encoding, "backslashreplace").decode(encoding)
    print(safe, file=stream)


def policy_path(project_dir) -> Path:
    return Path(project_dir) / ".devlog" / "policy.json"


def default_policy() -> dict:
    return {
        "max_note_chars": 200,
        "require_next_on_wip": True,
        "require_reason_on_blocked": True,
        "require_evidence_on_go": True,
        "enforcement": "warn",
    }


def load_policy(project_dir):
    """Return (merged_policy, warning_flag). Missing files use defaults."""
    defaults = default_policy()
    try:
        data = json.loads(policy_path(project_dir).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return defaults, False
    except (OSError, ValueError, RecursionError):
        return defaults, True
    if not isinstance(data, dict):
        return defaults, True
    policy = {**defaults, **data}
    limit = policy["max_note_chars"]
    if type(limit) is not int or limit < 0:
        return defaults, True
    if policy["enforcement"] not in ("warn", "error"):
        return defaults, True
    for key, value in defaults.items():
        if isinstance(value, bool) and not isinstance(policy[key], bool):
            return defaults, True
    return policy, False


def cmd_policy_init(project_dir, force=False) -> int:
    path = policy_path(project_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w" if force else "x", encoding="utf-8", newline="\n") as f:
            json.dump(default_policy(), f, ensure_ascii=False, indent=2)
            f.write("\n")
    except FileExistsError:
        _print("Policy already exists; use --force to overwrite.", sys.stderr)
        return 1
    except OSError as exc:
        _print("Cannot initialize policy: {}".format(exc), sys.stderr)
        return 1
    _print("Initialized {}".format(path))
    return 0


def validate_entry(entry: dict, policy: dict) -> list:
    """Return violations in deterministic order without modifying inputs."""
    cfg = {**default_policy(), **policy}
    state = (entry.get("state") or "").strip().upper()
    notes = entry.get("notes") or ""
    next_action = (entry.get("next_") or "").strip()
    evidence = entry.get("evidence") or ""
    severity = cfg["enforcement"]
    violations = []

    if len(notes) > cfg["max_note_chars"]:
        violations.append({"code": "NOTE_TOO_LONG", "severity": "warn"})
    if state == "GO" and cfg["require_evidence_on_go"]:
        if not any(item.strip() for item in evidence.split(";")):
            violations.append({"code": "REQUIRE_EVIDENCE", "severity": severity})
    if state == "WIP" and cfg["require_next_on_wip"] and not next_action:
        violations.append({"code": "REQUIRE_NEXT", "severity": severity})
    if state == "BLOCKED" and cfg["require_reason_on_blocked"]:
        if not re.search(r"原因|reason|because", notes, re.IGNORECASE):
            violations.append({"code": "REQUIRE_REASON", "severity": severity})
    return violations


def fmt_violations(vs) -> str:
    lines = []
    for violation in vs:
        code = violation["code"]
        hint = _HINTS.get(code, "Check the entry against the policy.")
        lines.append("[{}] {}: {}".format(violation["severity"], code, hint))
    return "\n".join(lines).encode("gbk", "backslashreplace").decode("gbk")


def ai_polish_notes(notes, cfg=None):
    """Return polished notes or None. cfg overrides base_url, key, and model."""
    try:
        cfg = cfg or {}
        key = cfg.get("key", os.getenv("DEVLOG_AI_KEY", "")).strip()
        if not key:
            return None
        base = cfg.get("base_url", os.getenv("DEVLOG_AI_BASE_URL",
                                             "https://api.openai.com/v1"))
        model = cfg.get("model", os.getenv("DEVLOG_AI_MODEL", "gpt-4o-mini"))
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": notes},
            ],
            "temperature": 0.2,
        }
        request = urllib.request.Request(
            base.strip().rstrip("/") + "/chat/completions",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + key,
                     "Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            data = json.loads(response.read(1048576).decode("utf-8"))
        content = data["choices"][0]["message"]["content"].strip()
        return content if 0 < len(content) <= 300 else None
    except Exception:
        return None


def cmd_ai_notes(text, project_dir=None) -> int:
    polished = ai_polish_notes(text)
    if polished is None:
        _print(text)
        _print("AI_UNAVAILABLE", sys.stderr)
    else:
        _print(polished)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init", help="Initialize the project policy.")
    init.add_argument("--dir", default=".")
    init.add_argument("--force", action="store_true")

    validate = commands.add_parser("validate", help="Validate a devlog entry.")
    validate.add_argument("--dir", default=".")
    validate.add_argument("--state", choices=("GO", "BLOCKED", "WIP", "HOLD", ""),
                          default="", type=str.upper)
    validate.add_argument("--notes", default="")
    validate.add_argument("--next", dest="next_", default="")
    validate.add_argument("--evidence", default="")

    ai = commands.add_parser("ai-notes", help="Polish notes with optional AI.")
    ai.add_argument("text")
    ai.add_argument("--dir", default=".")

    args = parser.parse_args(argv)
    if args.command == "init":
        return cmd_policy_init(args.dir, args.force)
    if args.command == "ai-notes":
        return cmd_ai_notes(args.text, args.dir)

    policy, warning = load_policy(args.dir)
    if warning:
        _print("[warn] INVALID_POLICY: Using default policy.", sys.stderr)
    violations = validate_entry(vars(args), policy)
    if violations:
        _print(fmt_violations(violations))
    return int(any(v["severity"] == "error" for v in violations))


if __name__ == "__main__":
    sys.exit(main())

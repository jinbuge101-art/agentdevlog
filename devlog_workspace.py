"""Multi-project DEVLOG workspace registry and status aggregation.
Stores project registrations in a user-local JSON registry.
Supports atomic registry updates and bounded directory discovery.
Light-parses append-only DEVLOG.md entries without full validation.
Aggregates project states, live claims, acknowledgements, and drift.
Ensures console output is safe on Windows GBK terminals.
Provides importable functions and a standalone command-line interface.
Requires Python 3.8 or newer and uses only the standard library.
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


class DevlogError(Exception):
    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = int(code)


_SKIP = {"node_modules", ".git", "__pycache__", ".venv"}
_HEAD = re.compile(r"^- \[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\]\s*\[([^\]]+)\]")
_SEQ = re.compile(r"(?:^|\|)\s*#(\d+)\s*(?=\||$)")
_STATE = re.compile(r"(?:^|\|)\s*state:\s*([^|\s]+)", re.I)


def _safe(value):
    text = str(value).encode("gbk", "backslashreplace").decode("gbk")
    enc = getattr(sys.stdout, "encoding", None) or "ascii"
    return text.encode(enc, "backslashreplace").decode(enc)


def _print(*values):
    print(*(_safe(v) for v in values))


def workspace_root():
    override = os.environ.get("DEVLOG_WORKSPACE_ROOT")
    if override:
        return Path(override).expanduser().resolve()
    return Path(os.environ.get("USERPROFILE") or Path.home()) / ".devlog"


def registry_path():
    return workspace_root() / "registry.json"


def _read_json(path, default):
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def load_registry():
    try:
        data = _read_json(registry_path(), {"projects": {}})
        projects = data["projects"]
        if not isinstance(projects, dict):
            raise ValueError("projects must be an object")
        for alias, item in projects.items():
            if not alias or not isinstance(item, dict) or not isinstance(item.get("path"), str):
                raise ValueError("invalid project record: " + alias)
        return data
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise DevlogError("Cannot load registry: " + str(exc)) from exc


def save_registry(d):
    path = registry_path()
    tmp = path.with_name(".registry.%s.%s.tmp" % (os.getpid(), time.time_ns()))
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tmp.open("x", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except (OSError, ValueError, TypeError) as exc:
        raise DevlogError("Cannot save registry: " + str(exc)) from exc
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _register(projects, path, alias):
    alias = alias.strip()
    if not alias or not alias.isprintable():
        raise DevlogError("Invalid project alias", 2)
    if alias.casefold() in {a.casefold() for a in projects}:
        raise DevlogError("Alias already registered: " + alias)
    if any(Path(p["path"]) == path for p in projects.values()):
        raise DevlogError("Path already registered: " + str(path))
    projects[alias] = {"path": str(path), "added": datetime.now(timezone.utc).isoformat()}
    return {"alias": alias, **projects[alias]}


def cmd_add(path, alias=None):
    path = Path(path).expanduser().resolve()
    if not path.is_dir():
        raise DevlogError("Directory not found: " + str(path), 2)
    if not (path / "DEVLOG.md").is_file():
        raise DevlogError("Missing DEVLOG.md: " + str(path), 2)
    data = load_registry()
    row = _register(data["projects"], path, path.name if alias is None else alias)
    save_registry(data)
    _print("Added:", row["alias"], path)
    return row


def cmd_remove(alias):
    data = load_registry()
    if alias not in data["projects"]:
        raise DevlogError("Unknown project: " + alias, 2)
    del data["projects"][alias]
    save_registry(data)
    _print("Removed:", alias)


def cmd_list():
    projects = load_registry()["projects"]
    return [{"alias": a, **projects[a]} for a in sorted(projects, key=str.casefold)]


def cmd_scan(root):
    root = Path(root).expanduser().resolve()
    if not root.is_dir():
        raise DevlogError("Directory not found: " + str(root), 2)
    data = load_registry()
    projects = data["projects"]
    known = {Path(p["path"]) for p in projects.values()}
    aliases = {a.casefold() for a in projects}
    added = []
    for current, dirs, files in os.walk(root, onerror=lambda e: _print("Warning:", e)):
        path = Path(current)
        depth = len(path.relative_to(root).parts)
        dirs[:] = sorted(d for d in dirs if depth < 3 and d.casefold() not in _SKIP)
        if "DEVLOG.md" not in files or path in known:
            continue
        base = path.name or "root"
        alias, n = base, 2
        while alias.casefold() in aliases:
            alias, n = "%s-%d" % (base, n), n + 1
        added.append(_register(projects, path, alias))
        aliases.add(alias.casefold())
        known.add(path)
    if added:
        save_registry(data)
    for row in added:
        _print("Added:", row["alias"], row["path"])
    _print("Registered:", len(added))
    return added


def _live_claims(data):
    claims = data.get("claims", data) if isinstance(data, dict) else data
    if isinstance(claims, dict):
        claims = list(claims.values())
    if not isinstance(claims, list):
        raise ValueError("Invalid claims collection")
    count = 0
    for claim in claims:
        if not isinstance(claim, dict):
            raise ValueError("Invalid claim record")
        if claim.get("released") or claim.get("released_at"):
            continue
        expiry = claim.get("expires_at", claim.get("expires", claim.get("expiry")))
        if expiry is not None:
            if isinstance(expiry, str) and not expiry.isdigit():
                expiry = datetime.fromisoformat(expiry.replace("Z", "+00:00")).timestamp()
            if float(expiry) <= time.time():
                continue
        count += 1
    return count


def project_status(path):
    try:
        path = Path(path).expanduser().resolve()
        acks = _read_json(path / "DEVLOG.acks.json", None)
        # v2.0.1: 适配真实契约 {"schema":1,"acked":{"14":{agent,ts}}}（也兼容旧假设 {"acks":[...]}）
        seen = None
        if acks is not None:
            acked = acks.get("acked")
            if isinstance(acked, dict):
                seen = {str(k) for k in acked}
            elif isinstance(acks.get("acks"), list):
                seen = {str(s2) for s2 in acks["acks"]}
            else:
                raise ValueError("Invalid acknowledgements")
        count = pending = warnings = 0
        agents, state, stamp, age = [], "NONE", None, None
        with (path / "DEVLOG.md").open("r", encoding="utf-8") as f:
            for line in f:
                if not line.startswith("- ["):
                    continue
                count += 1
                head, seq, st = _HEAD.match(line), _SEQ.search(line), _STATE.search(line)
                warnings += int(not (head and seq and st))
                pending += int(seen is not None and (not seq or seq[1] not in seen))
                state = st[1].upper() if st else "NONE"
                stamp = head[1] if head else None
                agents.append(head[2] if head else "?")
                agents = agents[-5:]
        if stamp:
            try:
                last = datetime.strptime(stamp, "%Y-%m-%d %H:%M")
                age = max(0, int((datetime.now() - last).total_seconds() // 60))
            except ValueError:
                warnings += 1
        try:
            with (path / "DEVLOG.jsonl").open("r", encoding="utf-8") as f:
                lines = sum(1 for _ in f)
        except FileNotFoundError:
            lines = 0
        claims = _live_claims(_read_json(path / "DEVLOG.claims.json", []))
        return {"alias": path.name, "path": str(path), "state": state,
                "last_entry_ts": stamp, "agents_last5": agents, "claims_live": claims,
                "ack_pending": pending, "updated_age_min": age, "drift": lines != count,
                "warn_count": warnings}
    except Exception as exc:
        return {"error": str(exc)}


def _row(*cells):
    fields = []
    for value, width in zip(cells, (24, 12, 7, 7, 16, 9, 7)):
        raw = _safe(value).encode("gbk", "backslashreplace")
        text = raw[:width].decode("gbk", "ignore")
        fields.append(text + " " * (width - len(text.encode("gbk"))))
    _print("  ".join(fields).rstrip())


def cmd_status_all(only_blocked=False):
    projects = cmd_list()
    if not projects:
        _print("No projects registered.")
        return 2
    _row("PROJECT", "STATE", "CLAIMS", "ACK", "UPDATED", "AGE", "HEALTH")
    failed = False
    for project in projects:
        s = project_status(project["path"])
        error = "error" in s
        blocked = error or s.get("state") == "BLOCKED"
        failed |= blocked
        if only_blocked and not blocked:
            continue
        age = s.get("updated_age_min")
        health = "ERR" if error else "DRIFT" if s["drift"] else "OK"
        _row(project["alias"], s.get("state", "ERROR"), s.get("claims_live", "-"),
             s.get("ack_pending", "-"), s.get("last_entry_ts") or "-",
             "-" if age is None else "%dm" % age, health)
        if error:
            _print("  Error:", s["error"])
    return int(failed)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="devlog_workspace")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add")
    add.add_argument("path")
    add.add_argument("--alias", "-a")
    sub.add_parser("remove").add_argument("alias")
    sub.add_parser("list")
    sub.add_parser("scan").add_argument("root")
    sub.add_parser("status").add_argument("--only-blocked", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "add":
            cmd_add(args.path, args.alias)
        elif args.command == "remove":
            cmd_remove(args.alias)
        elif args.command == "scan":
            cmd_scan(args.root)
        elif args.command == "status":
            return cmd_status_all(args.only_blocked)
        else:
            for row in cmd_list():
                _print(row["alias"], row["path"], row.get("added", "-"))
        return 0
    except (DevlogError, OSError, RuntimeError) as exc:
        _print("Error:", exc)
        return getattr(exc, "code", 1)


if __name__ == "__main__":
    sys.exit(main())

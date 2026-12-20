"""devlog_hooks.py - Automatic devlog lifecycle hooks and Git collision radar."""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import time

Path = pathlib.Path
TTL = 4 * 3600
UTC = datetime.timezone.utc
SESSION = "DEVLOG.session.json"


def _stamp():
    # v2.2.2: 与主 CLI TS_FMT("%Y-%m-%d %H:%M") 对齐，否则 DEVLOG parser 判坏条目
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def _stamp_iso():
    # 会话文件内部用（parser 不读会话文件），保留 ISO 精度
    return datetime.datetime.now(UTC).isoformat(timespec="seconds")


def _epoch(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        dt = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).timestamp()


def _read(path):
    try:
        with path.open("r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object: %s" % path)
    return data


def _write(path, data):
    tmp = path.with_name(path.name + ".%d.%d.tmp" % (os.getpid(), time.time_ns()))
    try:
        with tmp.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp), str(path))
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


class _Lock:
    """v2.2.3 P0 fix: 与主 CLI _DevlogLock 同一把 DEVLOG.lock 字节锁（offset 0）。
    旧 mkdir 锁与主 CLI 字节锁互不互斥，append 与 capture 并发会撕裂。"""
    PATIENCE_S = 20.0

    def __init__(self, root):
        self.path = root / "DEVLOG.lock"
        self.fh = None

    def __enter__(self):
        try:
            import msvcrt
            self._msvcrt = msvcrt
        except ImportError:
            import fcntl
            self._msvcrt = None
            self._fcntl = fcntl
        deadline = time.monotonic() + self.PATIENCE_S
        while True:
            try:
                self.fh = open(self.path, "a+b")
                if self._msvcrt:
                    self.fh.seek(0)
                    self._msvcrt.locking(self.fh.fileno(), self._msvcrt.LK_NBLCK, 1)
                else:
                    self._fcntl.flock(self.fh.fileno(), self._fcntl.LOCK_EX | self._fcntl.LOCK_NB)
                return self
            except (OSError, PermissionError):
                if self.fh:
                    try:
                        self.fh.close()
                    except OSError:
                        pass
                    self.fh = None
                if time.monotonic() >= deadline:
                    raise TimeoutError("DEVLOG.lock busy (hooks)")
                time.sleep(0.05)

    def __exit__(self, *exc):
        if self.fh:
            try:
                self.fh.seek(0)
                if self._msvcrt:
                    self._msvcrt.locking(self.fh.fileno(), self._msvcrt.LK_UNLCK, 1)
                else:
                    self._fcntl.flock(self.fh.fileno(), self._fcntl.LOCK_UN)
            except (OSError, ValueError):
                pass
            try:
                self.fh.close()
            except OSError:
                pass
            self.fh = None


def _agent(value):
    value = str(value).strip()
    if not value or re.search(r"[\[\]|\r\n]", value):
        raise ValueError("Invalid agent name")
    return value


def _clean(value):
    return " ".join(str(value or "").split()).replace("|", "/")


def _host():
    return os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME", "unknown")


def _alive(session):
    if not session or session.get("ended_ts"):
        return False
    # P2 fix #7: idle clock runs from last activity, not session start
    ref = session.get("last_active_ts") or session["started_ts"]
    if time.time() - _epoch(ref) > TTL:
        return False
    if sys.platform == "win32" or session.get("host") != _host():
        return True
    pid = int(session.get("pid", 0))
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _slot(root, agent):
    primary = root / SESSION
    key = hashlib.sha256(agent.encode("utf-8")).hexdigest()[:24]
    extra = root / ("DEVLOG.session.%s.json" % key)
    # Preserve another agent's live primary session in a shared worktree.
    for path in (primary, extra):
        old = _read(path)
        if old.get("agent") == agent and not old.get("ended_ts"):
            return path, old
    old = _read(primary)
    return (extra, _read(extra)) if _alive(old) else (primary, old)


def session_start(project_dir, agent, task=""):
    root, agent = Path(project_dir), _agent(agent)
    root.mkdir(parents=True, exist_ok=True)
    with _Lock(root):
        path, old = _slot(root, agent)
        if (old.get("agent") == agent and old.get("pid") == os.getpid()
                and old.get("host") == _host() and _alive(old)):
            return old
        if _alive(old):
            if old.get("agent") == agent:
                return old  # CLI invocations may have different process IDs.
            raise RuntimeError("Session slot occupied by another agent")
        data = {"agent": agent, "task": str(task), "started_ts": _stamp_iso(),
                "pid": os.getpid(), "host": _host()}
        _write(path, data)
        return data


def _next_seq(root):
    """v2.2.3 P0 fix: hooks 与主 CLI 共用序号空间（max+1），忽略历史脏大序号。"""
    mx = 0
    md = root / "DEVLOG.md"
    if md.exists():
        for line in md.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.search(r"#(\d+)\s*\|", line)
            if m:
                try:
                    v = int(m.group(1))
                    if 0 < v < 10**9:
                        mx = max(mx, v)
                except ValueError:
                    pass
    return mx + 1


def _append(root, agent, action, files="", notes="", state="WIP",
            next_="", evidence=""):
    # Time-based auto IDs require neither scanning nor rewriting the log.
    entry = {"ts": _stamp(), "agent": _agent(agent), "action": _clean(action),
             "files": _clean(files), "notes": _clean(notes),
             "seq": _next_seq(root),  # v2.2.3 P0 fix: 与主 CLI 同序号空间
             "state": state, "next": _clean(next_), "evidence": _clean(evidence),
             "h": "auto"}
    line = ("- [{ts}] [{agent}] {action} | {files} | {notes} | #{seq} | "
            "state:{state} | next:{next} | evidence:{evidence} | h:{h}\n")
    records = (("DEVLOG.md", line.format(**entry)),
               ("DEVLOG.jsonl", json.dumps(entry, ensure_ascii=False,
                                           separators=(",", ":")) + "\n"))
    for name, text in records:
        with (root / name).open("a", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return entry


def capture_progress(project_dir, agent, note, files_changed=""):
    root = Path(project_dir)
    root.mkdir(parents=True, exist_ok=True)
    with _Lock(root):
        # v2.2.3 P1 fix: 用 _slot() 真实路径刷新 last_active_ts（旧实现找错文件名永不生效）
        try:
            _, sess = _slot(root, agent)
            if sess.get("agent") == agent and not sess.get("ended_ts"):
                sess["last_active_ts"] = _stamp_iso()
                for cand in root.glob("DEVLOG.session.*.json"):
                    d = _read(cand)
                    if d.get("agent") == agent and not d.get("ended_ts"):
                        _write(cand, sess)
                        break
        except (OSError, ValueError, RuntimeError):
            pass
        return _append(root, agent, "[auto] " + _clean(note), files_changed)


def session_end(project_dir, agent, summary="", state="GO", next_="", evidence=""):
    root, agent = Path(project_dir), _agent(agent)
    state = str(state).upper()
    if state not in ("GO", "BLOCKED"):
        raise ValueError("State must be GO or BLOCKED")
    root.mkdir(parents=True, exist_ok=True)
    with _Lock(root):
        path, session = _slot(root, agent)
        if session.get("agent") != agent or session.get("ended_ts"):
            session = {"agent": agent, "task": "", "started_ts": _stamp_iso(),
                       "pid": os.getpid(), "host": _host()}
        entry = _append(root, agent, "[auto] end " + _clean(summary),
                        state=state, next_=next_, evidence=evidence)
        session.update(ended_ts=_stamp_iso(), state=state)
        _write(path, session)
        return entry


def _claims(root):
    """v2.2.1: 适配真实契约 {"schema":1,"claims":[{agent,files[],purpose,expires_at}]}
    （也兼容 gpt 假设的 {path: {...}} dict 形态）。返回 {norm_path: claim_dict}。"""
    raw = _read(root / "DEVLOG.claims.json").get("claims", {})
    out = {}
    if isinstance(raw, list):
        for c in raw:
            if not isinstance(c, dict):
                continue
            for f in c.get("files") or []:
                out[str(f)] = c
        return out
    if isinstance(raw, dict):
        return raw
    raise ValueError("Invalid claims mapping")


def sweep(project_dir):
    root, now, found = Path(project_dir), time.time(), []
    root.mkdir(parents=True, exist_ok=True)
    with _Lock(root):
        stale = []
        paths = [root / SESSION] + sorted(root.glob("DEVLOG.session.*.json"))
        for path in paths:
            s = _read(path)
            ref = s.get("last_active_ts") or s["started_ts"]  # v2.2.3: 与 _alive 同口径
            if s and not s.get("ended_ts") and now - _epoch(ref) > TTL:
                found.append({"type": "stale_session", "agent": s.get("agent"),
                              "started_ts": s["started_ts"], "file": path.name})
                stale.append((path, s))
        for name, c in _claims(root).items():
            exp = c.get("expires_at") or c.get("expires_ts")  # v2.2.3: 主CLI写 expires_at
            if exp and _epoch(exp) < now:
                found.append({"type": "expired_claim", "agent": c.get("agent"),
                              "file": name, "expires_ts": c["expires_ts"]})
        if found:
            _append(root, "system", "[auto] sweep",
                    notes=json.dumps(found, ensure_ascii=False, separators=(",", ":")))
            for path, s in stale:
                s.update(ended_ts=_stamp(), stale=True)
                _write(path, s)
    return found  # Claims remain owned by the existing lease manager.


def _norm(value):
    raw = str(value).replace("\\", "/")
    if not raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise ValueError("Expected project-relative path: %s" % value)
    parts = [p for p in raw.split("/") if p not in ("", ".")]
    if ".." in parts or "\0" in raw:
        raise ValueError("Unsafe project-relative path: %s" % value)
    result = "/".join(parts) or "."
    return result.casefold() if os.name == "nt" else result


def _overlap(a, b):
    return a == "." or b == "." or a == b or a.startswith(b + "/") or b.startswith(a + "/")


def _dirty(root):
    if not (root / ".git").exists():
        return set()
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain=v1", "-z", "--no-renames",
             "--untracked-files=all"], cwd=str(root), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=10,
            check=True)
        return {_norm(os.fsdecode(row[3:])) for row in proc.stdout.split(b"\0")
                if len(row) > 3}
    except (OSError, subprocess.SubprocessError, ValueError):
        return None  # scan failure != clean; radar must report UNKNOWN


def collision_radar(project_dir, agent, files):
    """Git identifies dirty paths, not authors; lease ownership is a heuristic."""
    root, agent = Path(project_dir), _agent(agent)
    if isinstance(files, (str, Path)):
        files = [files]
    wanted = {_norm(f) for f in files}
    _dirty_all = _dirty(root)
    git_ok = _dirty_all is not None
    dirty = {p for p in (_dirty_all or set()) if any(_overlap(p, w) for w in wanted)}
    now, conflicts, warnings = time.time(), [], []
    for name, claim in _claims(root).items():
        if claim.get("agent") == agent:
            continue
        path = _norm(name)
        if not any(_overlap(path, w) for w in wanted):
            continue
        expires = _epoch(claim.get("expires_at") or claim.get("expires_ts"))
        modified = sorted(p for p in dirty if _overlap(p, path))
        live = expires >= now
        if not live and (not modified or now - expires > TTL):
            continue
        hit = {"agent": claim.get("agent", ""), "file": name,
               "purpose": claim.get("purpose", ""),
               "expires_min": max(0, int(-(-(expires - now) // 60)))}
        if modified:
            hit.update(modified_uncommitted=True, modified_files=modified,
                       severity="warn")
        (conflicts if live else warnings).append(hit)
    # P1 fix #4: unowned dirty files on wanted paths are at least a WARN
    claimed_paths = {_norm(n) for n, _ in _claims(root).items()}
    unowned_dirty = sorted(p for p in dirty if not any(_overlap(p, c) for c in claimed_paths))
    if unowned_dirty:
        warnings.append({"agent": "", "file": unowned_dirty[0],
                         "purpose": "uncommitted changes, owner unknown",
                         "expires_min": 0, "severity": "warn",
                         "modified_uncommitted": True,
                         "modified_files": unowned_dirty})
    if not git_ok:
        result = {"status": "UNKNOWN", "reason": "git status scan failed"}
        result["with"] = conflicts + warnings
        return result
    result = {"status": "CONFLICT" if conflicts else "WARN" if warnings or dirty else "CLEAR"}
    if conflicts or warnings:
        result["with"] = conflicts + warnings
    if dirty:
        result.update(modified_uncommitted=True, modified_files=sorted(dirty))
    if warnings or any(h.get("modified_uncommitted") for h in conflicts):
        result["severity"] = "warn"
    return result


def hook_snippet(target="generic"):
    labels = {"claude": "Claude Code", "codex": "Codex", "generic": "Agent"}
    if target not in labels:
        raise ValueError("Unknown integration target: %s" % target)
    return "\n".join([
        "### %s coordination hooks" % labels[target],
        "Use a stable, unique agent identity throughout this session.",
        'On session start, run `devlog hooks start "task description"`.',
        "Read the latest handover and check outstanding coordination notes.",
        "Before editing any file, claim it first: `devlog claim --agent <you> --files path/to/file`.",
        "Then run `devlog hooks radar path/to/file`; edit only after a CLEAR result.",
        "On CONFLICT, stop and coordinate with the lease owner before editing.",
        "On WARN, inspect uncommitted changes and preserve other agents' work.",
        'After each significant step, run `devlog hooks capture "progress" --files "paths"`.',
        'When done, release your claims (`devlog release --agent <you> --all`) then run `devlog hooks end "summary" --state GO --evidence "checks"`.',
        'If blocked, use `devlog hooks end "reason" --state BLOCKED --next "next step"`.',
    ])


def _parser():
    p = argparse.ArgumentParser(prog="devlog hooks")
    p.add_argument("--project-dir", default=".")
    p.add_argument("--agent", default=os.environ.get("DEVLOG_AGENT", ""))
    sub = p.add_subparsers(dest="hook", required=True)
    sub.add_parser("start").add_argument("task", nargs="?", default="")
    cap = sub.add_parser("capture")
    cap.add_argument("note")
    cap.add_argument("--files", default="")
    end = sub.add_parser("end")
    end.add_argument("summary", nargs="?", default="")
    end.add_argument("--state", choices=("GO", "BLOCKED"), default="GO")
    end.add_argument("--next", default="")
    end.add_argument("--evidence", default="")
    sub.add_parser("sweep")
    sub.add_parser("radar").add_argument("files", nargs="+")
    sub.add_parser("snippet").add_argument("target", nargs="?", default="generic",
                                           choices=("claude", "codex", "generic"))
    return p


def _dispatch(a):
    root, agent = a.project_dir, a.agent
    try:
        if a.hook == "snippet":
            print(hook_snippet(a.target))
            return 0
        if a.hook != "sweep":
            agent = _agent(agent)
        calls = {
            "start": lambda: session_start(root, agent, a.task),
            "capture": lambda: capture_progress(root, agent, a.note, a.files),
            "end": lambda: session_end(root, agent, a.summary, a.state, a.next, a.evidence),
            "sweep": lambda: sweep(root),
            "radar": lambda: collision_radar(root, agent, a.files),
        }
        result = calls[a.hook]()
        print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))
        return int(isinstance(result, dict) and result.get("status") == "CONFLICT")
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, OverflowError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True, separators=(",", ":")))
        return 1


def cmd_hooks(project_dir, agent, hook, *args):
    argv = ["--project-dir", str(project_dir), "--agent", str(agent), hook]
    return _dispatch(_parser().parse_args(argv + list(map(str, args))))


def main(argv=None):
    return _dispatch(_parser().parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

KIT_VERSION = 2
MARK_BEGIN = "<!-- devlog-agent-kit:v2 BEGIN -->"
MARK_END = "<!-- devlog-agent-kit:v2 END -->"

_TARGETS = {"codex": "AGENTS.md", "claude": "CLAUDE.md", "generic": "AGENTS.md"}
_SPAN = re.compile(
    r"(?:\A|\r?\n)<!-- devlog-agent-kit:v(?P<version>[0-9]+) BEGIN -->"
    r".*?"
    r"<!-- devlog-agent-kit:v(?P=version) END -->"
    r"(?:\r?\n|\Z)",
    re.DOTALL,
)


def _print(message: str) -> None:
    """Print safely even on legacy Windows consoles."""
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(message.encode(encoding, errors="backslashreplace").decode(encoding))


def _filename(target: str) -> str:
    if target not in _TARGETS:
        raise ValueError("target must be codex, claude, or generic")
    return _TARGETS[target]


def _read(path: Path) -> str:
    with path.open("r", encoding="utf-8", newline="") as stream:
        return stream.read()


def _atomic_write(path: Path, content: str) -> None:
    """Write a unique sibling temporary file, then replace atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + "." + os.urandom(12).hex() + ".tmp")
    created = False
    try:
        with tmp.open("x", encoding="utf-8", newline="") as stream:
            created = True
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if path.exists():
            os.chmod(tmp, path.stat().st_mode)
        os.replace(tmp, path)
    finally:
        if created:
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass


def kit_text(target: str, project_name: str = "") -> str:
    """Return the managed instructions without marker lines."""
    filename = _filename(target)
    name = " ".join(project_name.split())
    name = name.replace("<!--", "&lt;!--").replace("-->", "--&gt;")
    project = " - " + name if name else ""
    return "\n".join([
        f"## Devlog Agent Kit v{KIT_VERSION} ({filename}){project}",
        "",
        "Follow this workflow using the project's devlog CLI:",
        "",
        "1. Before starting work, read `DEVLOG.md` and run `devlog check`.",
        "2. After reading entries, run `devlog ack` to acknowledge them.",
        "3. Claim files with `devlog claim` before editing them.",
        "   Respect existing claims and resolve conflicts before proceeding.",
        "4. NEVER hand-edit `DEVLOG.md` or `DEVLOG.jsonl`.",
        "   Always record entries through `devlog append`.",
        "5. Write evidence paths as project-relative POSIX paths,",
        "   e.g. `src/module.py`, never absolute paths or backslashes.",
        "6. On completion, run `devlog append` with the current state,",
        "   evidence, and next steps. Include both `state` and `next`.",
        "7. On handover, run `devlog capsule` to prepare the handoff.",
        "",
        "Use the CLI's `--help` for command arguments and options.",
    ])


def inject(path, target: str, project_name: str = "") -> tuple[str, int]:
    """Replace managed spans while preserving unmanaged file content."""
    path = Path(path)
    instructions = kit_text(target, project_name)
    exists = path.exists()
    original = _read(path) if exists else "# Agent Instructions\n"
    unmanaged, count = _SPAN.subn("", original)
    content = unmanaged + "\n" + MARK_BEGIN + "\n" + instructions + "\n" + MARK_END + "\n"
    if not exists or content != original:
        _atomic_write(path, content)
    action = "Updated" if exists else "Created"
    return (
        f"{action} {path}: devlog-agent-kit v{KIT_VERSION}; "
        f"replaced {count} managed span(s).",
        count,
    )


def check_injected(path) -> dict:
    """Inspect complete managed spans without modifying the file."""
    path = Path(path)
    exists = path.is_file()
    content = _read(path) if exists else ""
    versions = [int(m.group("version")) for m in _SPAN.finditer(content)]
    version = min(versions) if versions else None
    return {
        "present": version is not None,
        "version": version,
        "stale": version is not None and version < KIT_VERSION,
        "file_exists": exists,
    }


def cmd_integrate(project_dir, target="generic", dest=None):
    """Install the instruction kit into the requested project file."""
    root = Path(project_dir)
    filename = _filename(target)
    path = root / (Path(dest) if dest is not None else filename)
    summary, _ = inject(path, target, root.resolve().name)
    _print(summary)
    return 0


def cmd_check(project_dir, dest=None):
    """Check the default integration and return an exit status. v2.0.1: dest override."""
    path = Path(project_dir) / (dest or _filename("generic"))
    status = check_injected(path)
    if not status["file_exists"]:
        verdict = "MISSING: file does not exist"
    elif not status["present"]:
        verdict = "MISSING: no complete managed block"
    elif status["stale"]:
        verdict = f"STALE: v{status['version']} (expected v{KIT_VERSION})"
    else:
        verdict = f"OK: devlog-agent-kit v{status['version']}"
    _print(f"{path}: {verdict}")
    return 0 if status["present"] and not status["stale"] else 1


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Install or check versioned devlog agent instructions."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    install = commands.add_parser("integrate", help="Install or refresh instructions")
    install.add_argument("project_dir", nargs="?", default=".", type=Path)
    install.add_argument("--target", choices=tuple(_TARGETS), default="generic")
    install.add_argument("--dest", type=Path, help="Override the instruction file")

    check = commands.add_parser("check", help="Check the default AGENTS.md")
    check.add_argument("project_dir", nargs="?", default=".", type=Path)

    args = parser.parse_args(argv)
    try:
        if args.command == "integrate":
            return cmd_integrate(args.project_dir, args.target, args.dest)
        return cmd_check(args.project_dir)
    except (OSError, ValueError) as exc:
        _print(f"ERROR: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

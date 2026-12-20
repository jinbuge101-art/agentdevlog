"""Build AgentDevLog as a standalone, stdlib-only Python zipapp."""

import argparse
import hashlib
import shutil
import sys
import tempfile
import zipapp
from pathlib import Path

MODULES = (
    "brick_devlog_handover.py",
    "devlog_workspace.py",
    "devlog_integrate.py",
    "devlog_policy.py",
    "devlog_dashboard.py",
    "devlog_json.py",
    "devlog_capsule_ai.py",
    "devlog_hooks.py",
    "devlog_pro.py",
)

ENTRY_POINT = """\
import sys
from brick_devlog_handover import main

if __name__ == "__main__":
    sys.exit(main())
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, default=Path("."),
                        help="Source directory (default: current directory)")
    parser.add_argument("--out", type=Path, default=Path("dist"),
                        help="Output directory (default: dist)")
    args = parser.parse_args()

    src = args.src.resolve()
    out = args.out.resolve()
    target = out / "agentdevlog.pyz"

    missing = [str(src / name) for name in MODULES
               if not (src / name).is_file()]
    if missing:
        parser.error("Missing required source file(s):\n  " + "\n  ".join(missing))

    try:
        out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            root = Path(tmp)
            build = root / "app"
            build.mkdir()

            for name in MODULES:
                shutil.copy2(src / name, build / name)

            (build / "__main__.py").write_text(ENTRY_POINT, encoding="utf-8")
            archive = root / target.name
            zipapp.create_archive(build, target=archive, compressed=True)

            digest = hashlib.sha256()
            with archive.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)

            size = archive.stat().st_size
            archive.replace(target)

    except (OSError, RuntimeError, zipapp.ZipAppError) as exc:
        print("Build failed: {}".format(exc), file=sys.stderr)
        return 1

    print("Built:  {}".format(target))
    print("Size:   {:,} bytes".format(size))
    print("SHA256: {}".format(digest.hexdigest()))
    return 0


if __name__ == "__main__":
    sys.exit(main())

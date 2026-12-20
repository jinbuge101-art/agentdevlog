# -*- coding: utf-8 -*-
"""AI-assisted devlog handover capsule with deterministic fallback."""

import argparse
import json
import os
import re
import sys
import urllib.request

SYSTEM_PROMPT = (
    "你是多智能体开发交接助手：把以下开发日志压缩成给下一个接手 AI 的交接胶囊。"
    "输出格式：①当前状态(1-2句) ②已完成(≤5条,带#序号) "
    "③未决/风险(≤4条) ④下一步(≤3条,具体可执行) "
    "⑤证据指针(≤4条,引用#序号或文件)。只用日志里的事实,不新增。总长≤600字"
)


def _print(text, stream=None):
    """Print safely even on Windows consoles using GBK."""
    stream = stream if stream is not None else sys.stdout
    encoding = getattr(stream, "encoding", None) or "utf-8"
    text = str(text).encode(encoding, "backslashreplace").decode(encoding)
    print(text, file=stream)


def _text(value):
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = "; ".join(_text(v) for v in value if _text(v))
    elif isinstance(value, dict):
        value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return " ".join(str(value).split())


def _newest(entries):
    rows = [e for e in entries if isinstance(e, dict)]
    rows.reverse()
    if rows and all(_text(e.get("seq")).lstrip("#").isdigit() for e in rows):
        return sorted(rows, key=lambda e: int(_text(e["seq"]).lstrip("#")),
                      reverse=True)
    if rows and all(_text(e.get("ts")) for e in rows):
        return sorted(rows, key=lambda e: _text(e["ts"]), reverse=True)
    return rows


def _states(entries):
    counts = {}
    for entry in entries:
        state = _text(entry.get("state")) or "unknown"
        counts[state] = counts.get(state, 0) + 1
    return ", ".join("%s=%d" % (k, counts[k]) for k in sorted(counts)) or "-"


def _bullet(entry):
    parts = []
    seq = _text(entry.get("seq")).lstrip("#")
    if seq:
        parts.append("#" + seq)
    for key in ("ts", "agent", "action", "state", "notes", "next_",
                "evidence", "decision"):
        value = _text(entry.get(key))
        if value:
            parts.append("%s:%s" % (key.rstrip("_"), value))
    line = "- " + " | ".join(parts)
    return line if len(line) <= 300 else line[:299] + "…"


def build_context(entries, max_chars=12000):
    """Render a bounded, newest-first context with five metadata lines."""
    if max_chars <= 0:
        return ""
    rows = _newest(entries)
    agents = sorted({_text(e.get("agent")) for e in rows} - {""})
    dates = sorted(_text(e.get("ts")) for e in rows if _text(e.get("ts")))
    evidence = sum(bool(_text(e.get("evidence"))) for e in rows)
    lines = [
        "Total entries: %d" % len(rows),
        "States: " + _states(rows),
        "Agents: " + (", ".join(agents) or "-"),
        "Date range: " + ("%s ~ %s" % (dates[0], dates[-1]) if dates else "-"),
        "Evidence count: %d" % evidence,
    ]
    used = sum(map(len, lines)) + 4
    if used >= max_chars:
        return "\n".join(lines)[:max_chars]
    for entry in rows:
        line = _bullet(entry)
        if line == "- ":
            continue
        if used + len(line) + 1 > max_chars:
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(lines)


def ai_capsule(context, cfg=None):
    """Return a validated AI capsule, or None on any provider failure."""
    try:
        cfg = cfg or {}

        def setting(name, default=""):
            env = "DEVLOG_AI_" + name.upper()
            return cfg.get(name, cfg.get(env, os.environ.get(env, default)))

        key = (setting("key") or "").strip()
        if not key:
            return None
        base = setting("base_url", "https://api.openai.com/v1").strip().rstrip("/")
        model = setting("model", "gpt-4o-mini").strip()
        payload = {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": context},
            ],
        }
        request = urllib.request.Request(
            base + "/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + key,
                     "Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=150) as response:
            result = json.loads(response.read().decode("utf-8"))
        content = result["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            return None
        content = content.strip()
        return content if 0 < len(content) <= 1500 else None
    except Exception as exc:
        # v2.1.1: 失败原因落到 stderr（仍降级，不再静默黑盒）
        _print("AI_ERROR: %s" % exc, sys.stderr)
        return None


def _parse_devlog(path):
    entries = []
    with open(path, "r", encoding="utf-8-sig") as source:
        for line in source:
            if not line.startswith("- ["):
                continue
            fields = [s.strip() for s in line[2:].strip().split("|")]
            head = " | ".join(fields[:2])
            entry = {}
            brackets = re.findall(r"\[([^\]]+)\]", head)
            seq = re.search(r"#\s*(\d+)", head)
            if not seq:
                seq = re.search(r"\[(\d+)\]", head)
            if seq:
                entry["seq"] = int(seq.group(1))
            ts = re.search(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}"
                           r"(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?", head)
            if ts:
                entry["ts"] = ts.group()
            labels = re.compile(
                r"(?:^|[\s|;；\[])(seq|ts|agent|action|state|next_?|evidence|decision)"
                r"\s*[:=：]\s*", re.I)
            matches = list(labels.finditer(line[2:]))
            for i, match in enumerate(matches):
                end = matches[i + 1].start() if i + 1 < len(matches) else len(line)
                value = line[2:][match.end():end].split("|")[0].strip(" \t\r\n;；]")
                name = match.group(1).lower()
                if value:
                    entry["next_" if name == "next" else name] = value
            if len(fields) >= 3:
                entry["notes"] = re.split(
                    r"(?:^|\s|[;；])(?:next_?|evidence|decision)\s*[:=：]",
                    fields[2], maxsplit=1, flags=re.I)[0].strip()
            plain = [s.strip() for s in brackets
                     if not re.search(r"\d{4}-\d{2}-\d{2}|^#?\d+$|[:=：]", s)]
            rest = re.sub(r"\[[^\]]*\]|#\s*\d+", "", fields[0]).strip()
            tokens = rest.split()
            if tokens and not re.search(r"[:=：]", rest):
                plain.extend(tokens)
            if len(fields) > 1 and not labels.search(fields[1]):
                plain.extend(fields[1].split())
            for name, value in zip(("agent", "action", "state"), plain):
                entry.setdefault(name, value)
            entries.append(entry)
    return entries


def cmd_capsule_ai(entries_file=None, dir=None, out=None):
    """Generate a capsule; provider unavailability is a successful fallback."""
    if dir is not None:
        entries = _parse_devlog(os.path.join(dir, "DEVLOG.md"))
    elif entries_file is not None:
        with open(entries_file, "r", encoding="utf-8-sig") as source:
            entries = json.load(source)
        if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
            raise ValueError("Expected a JSON list of entry objects")
    else:
        raise ValueError("Specify --file or --dir")
    capsule = ai_capsule(build_context(entries))
    if capsule is None:
        _print("States: " + _states(entries))
        _print("Last 3 entries:")
        for entry in _newest(entries)[:3]:
            _print(_bullet(entry))
        _print("AI_UNAVAILABLE", sys.stderr)
        return 0
    if out is not None:
        with open(out, "w", encoding="utf-8", newline="\n") as target:
            target.write(capsule + "\n")
    _print(capsule)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", dest="entries_file", help="UTF-8 JSON entries file")
    source.add_argument("--dir", help="Directory containing DEVLOG.md")
    parser.add_argument("--out", help="Write successful AI capsule to UTF-8 file")
    args = parser.parse_args(argv)
    try:
        return cmd_capsule_ai(**vars(args))
    except (OSError, ValueError) as exc:
        _print("ERROR: %s" % exc, sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

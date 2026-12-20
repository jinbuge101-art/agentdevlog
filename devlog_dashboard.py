from __future__ import annotations

import argparse
import html
import json
import os
import sys
import webbrowser
from datetime import datetime, timezone
from pathlib import Path


def _print(value):
    text = str(value)
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(text.encode(encoding, "backslashreplace").decode(encoding))


def _escape(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def _timestamp(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
        if number > 1e11:
            number /= 1000
        return datetime.fromtimestamp(number, timezone.utc).timestamp()
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    try:
        text = str(value).strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return dt.timestamp()
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def _read_json(path):
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("{} must contain a JSON object".format(path.name))
    return data


def _parse_entry(line):
    rest = line[2:].strip()
    agent, ts, state, seq = "", "", "", None
    parts = []
    while rest:
        if rest.startswith("[") and "]" in rest:
            token, rest = rest[1:].split("]", 1)
            token, rest = token.strip(), rest.lstrip()
            if token.startswith("#") and token[1:].isdigit():
                seq = int(token[1:])
            elif not ts and _timestamp(token) is not None:
                ts = token
            elif token.upper() in ("GO", "BLOCKED", "WIP", "NONE", "ERROR"):
                state = token.upper()
            elif not agent:
                agent = token
            else:
                parts.append(token)
        else:
            token, _, rest = rest.partition(" ")
            rest = rest.lstrip()
            parts.append(token)
    text = " ".join(parts).replace("|", " | ")
    words = text.split()
    action, field = [], "action"
    for word in words:
        token = word.strip(";,")
        lower = token.lower()
        if token.startswith("#") and token[1:].isdigit() and seq is None:
            seq = int(token[1:])
        elif lower.startswith("state:"):
            state = token[6:].strip().upper()
            field = "ignore" if state else "state"
        elif lower.startswith(("next:", "evidence:")):
            field = "ignore"
        elif lower.startswith("action:"):
            field = "action"
            if token[7:]:
                action.append(token[7:])
        elif token == "|":
            continue
        elif field == "state":
            state, field = token.upper(), "ignore"
        elif field == "action":
            action.append(word)
    return {"seq": seq, "agent": agent, "action": " ".join(action).strip(" -;|"),
            "state": state, "ts": ts}


def collect(projects: list[dict]) -> list[dict]:
    results = []
    now = datetime.now(timezone.utc).timestamp()
    for project in projects:
        item = {"alias": "", "path": "", "state": "NONE", "last_ts": "",
                "agents_last5": [], "claims_live": 0, "ack_pending": 0,
                "entry_count": 0, "drift": False, "error": "", "recent": []}
        try:
            item["alias"] = str(project.get("alias") or "")
            root = Path(project["path"]).expanduser().resolve()
            item["path"] = str(root)
            item["alias"] = item["alias"] or root.name or str(root)
            log = root / "DEVLOG.md"
            if not log.is_file():
                raise FileNotFoundError("Missing DEVLOG.md: {}".format(log))
            entries = []
            with log.open("r", encoding="utf-8-sig") as stream:
                for line in stream:
                    if line.startswith("- ["):
                        entries.append(_parse_entry(line.rstrip().expandtabs()))
            item["entry_count"] = len(entries)
            item["recent"] = list(reversed(entries[-5:]))
            item["agents_last5"] = list(dict.fromkeys(
                e["agent"] for e in item["recent"] if e["agent"]))
            if entries:
                item["last_ts"] = entries[-1]["ts"]
                item["state"] = entries[-1]["state"] or "NONE"
            seqs = [e["seq"] for e in entries if e["seq"] is not None]
            # Drift indicates duplicate, missing, or out-of-order sequence numbers.
            # v2.2.4 P2: 历史脏大序号/hooks 混写时不做连续性判定（会误报）
            real = [x for x in seqs if isinstance(x, int) and 0 < x < 10**9]
            item["drift"] = bool(real) and any(b != a + 1 for a, b in zip(real, real[1:]))
            claims = _read_json(root / "DEVLOG.claims.json")
            claims = claims.get("claims", claims)
            if isinstance(claims, dict):
                for claim in claims.values():
                    if not isinstance(claim, dict):
                        continue
                    expiry = _timestamp(claim.get("expires_ts", claim.get("expires")))
                    if expiry is None or expiry > now:
                        item["claims_live"] += 1
            acks = _read_json(root / "DEVLOG.acks.json").get("acked", {})
            acknowledged = set()
            if isinstance(acks, dict):
                acknowledged = {str(key).lstrip("#") for key in acks}
            # Each distinct numbered entry requires one acknowledgement.
            item["ack_pending"] = sum(str(n) not in acknowledged for n in set(seqs))
        except Exception as exc:
            item["state"] = "ERROR"
            item["error"] = str(exc) or type(exc).__name__
        results.append(item)
    return results


_STYLE = """
:root{color-scheme:dark;--bg:#0b1018;--panel:#141c28;--line:#293548;--muted:#97a8bf}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:#e7edf6;font:14px/1.5 system-ui,"Segoe UI",sans-serif}
main{max-width:1600px;margin:auto;padding:clamp(16px,3vw,42px)}
h1,h2,p{margin:0}h1{font-size:clamp(23px,3vw,32px);letter-spacing:-.04em}
h2{font-size:18px;overflow-wrap:anywhere}
small,.muted,th{color:var(--muted)}
.summary,.grid{display:grid;gap:14px;margin:24px 0}
.summary{grid-template-columns:repeat(auto-fit,minmax(125px,1fr))}
.grid{grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));align-items:start}
.stat,article{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px}
.stat strong{display:block;font-size:28px;font-weight:650}
.toolbar,header,.meta{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header{justify-content:space-between}header h2{flex:1}
input,button{background:#192435;color:inherit;border:1px solid #35455e;border-radius:8px;
padding:10px 14px;font:inherit}
input{flex:1;min-width:140px}button{cursor:pointer}
button:hover,button[aria-pressed=true]{background:#263e60;border-color:#6599e4}
:focus-visible{outline:2px solid #85baff;outline-offset:3px}
.badge{display:inline-block;border-radius:6px;padding:3px 9px;font-size:12px;font-weight:700;
background:#344154;color:#d0d9e8;overflow-wrap:anywhere}
.GO{background:#123e32;color:#66e8ae}.BLOCKED{background:#58232c;color:#ff939e}
.WIP{background:#493718;color:#ffd078}.ERROR{background:#490f1c;color:#ffb3ba}
.path{font-size:12px;overflow-wrap:anywhere;margin-top:6px}
.meta{margin:16px 0;font-size:13px}.warn{color:#ffd078}
.error{color:#ff9ba6;overflow-wrap:anywhere;margin:12px 0}
table{width:100%;border-collapse:collapse;font-size:12px;table-layout:fixed}
th,td{text-align:left;border-top:1px solid var(--line);padding:9px 5px;vertical-align:top;
overflow-wrap:anywhere}th{font-weight:500}th:first-child{width:11%}th:nth-child(2){width:21%}
th:nth-child(4){width:19%}th:last-child{width:16%}
[hidden]{display:none!important}
"""

_SCRIPT = """
const grid=document.getElementById('grid'), cards=Array.from(grid.children);
const filter=document.getElementById('filter');
function search(){
  const q=filter.value.trim().toLowerCase();
  let visible=0;
  for(const card of cards){
    card.hidden=!card.textContent.toLowerCase().includes(q);
    if(!card.hidden) visible++;
  }
  document.getElementById('empty').hidden=visible!==0;
}
filter.addEventListener('input',search);
const rank={ERROR:0,BLOCKED:1,WIP:2,GO:3,NONE:4};
let mode='',direction=1;
document.querySelectorAll('button[data-sort]').forEach(button=>{
  button.addEventListener('click',()=>{
    const key=button.dataset.sort;
    direction=mode===key?-direction:1;
    mode=key;
    document.querySelectorAll('button[data-sort]').forEach(b=>{
      b.setAttribute('aria-pressed',String(b===button));
      b.textContent=b.dataset.label+(b===button?(direction===1?' ↑':' ↓'):'');
    });
    cards.sort((a,b)=>{
      let delta;
      if(key==='state'){
        const score=c=>Object.prototype.hasOwnProperty.call(rank,c.dataset.state)
          ?rank[c.dataset.state]:5;
        delta=score(a)-score(b);
      }else{
        if(!a.dataset.ts || !b.dataset.ts)
          return Number(!a.dataset.ts)-Number(!b.dataset.ts);
        delta=Number(b.dataset.ts)-Number(a.dataset.ts);
      }
      return direction*delta || a.dataset.name.localeCompare(b.dataset.name);
    });
    cards.forEach(card=>grid.appendChild(card));
  });
});
function updateAges(){
  document.querySelectorAll('time[data-ts]').forEach(el=>{
    if(!el.dataset.ts)return;
    const s=Math.floor(Date.now()/1000-Number(el.dataset.ts));
    el.textContent=s<0?'future':s<60?s+'s':s<3600?Math.floor(s/60)+'m':
      s<86400?Math.floor(s/3600)+'h':Math.floor(s/86400)+'d';
  });
}
updateAges();setInterval(updateAges,30000);search();
"""


def _age(value):
    ts = _timestamp(value)
    return '<time data-ts="{}" title="{}">{}</time>'.format(
        _escape(ts), _escape(value), _escape("—" if ts is None else value))


def _card(p):
    esc = _escape
    state = "ERROR" if p.get("error") else str(p.get("state") or "NONE").upper()
    css = state if state in ("GO", "BLOCKED", "WIP", "ERROR", "NONE") else "NONE"
    name = p.get("alias") or p.get("path") or "Unknown project"
    rows = []
    for e in p.get("recent", [])[:5]:
        seq = e.get("seq")
        cells = [esc("#{}".format(seq) if seq is not None else "—"),
                 esc(e.get("agent") or "—"), esc(e.get("action") or "—"),
                 esc(e.get("state") or "—"), _age(e.get("ts"))]
        rows.append("<tr><td>" + "</td><td>".join(cells) + "</td></tr>")
    return "".join([
        '<article data-name="{}" data-state="{}" data-ts="{}">'.format(
            esc(name), esc(state), esc(_timestamp(p.get("last_ts")))),
        '<header><h2>{}</h2><span class="badge {}">{}</span></header>'.format(
            esc(name), esc(css), esc(state)),
        '<p class="path muted">{}</p>'.format(esc(p.get("path"))),
        '<div class="meta"><span>Updated {}</span>'.format(_age(p.get("last_ts"))),
        '<span>Claims: {}</span><span>Pending: {}</span><span>Entries: {}</span>'.format(
            esc(p.get("claims_live", 0)), esc(p.get("ack_pending", 0)), esc(p.get("entry_count", 0))),
        '<span class="warn">Sequence drift</span>' if p.get("drift") else "",
        '</div>', '<p class="error">{}</p>'.format(esc(p["error"])) if p.get("error") else "",
        '<table><thead><tr><th>Seq</th><th>Agent</th><th>Action</th><th>State</th><th>Age</th>',
        '</tr></thead><tbody>', "".join(rows) or '<tr><td colspan="5">No entries</td></tr>',
        '</tbody></table></article>'])


def render_html(projects: list[dict], title="Agent Fleet Dashboard") -> str:
    states = ["ERROR" if p.get("error") else str(p.get("state", "NONE")).upper() for p in projects]
    stats = [("Projects", len(projects)), ("GO", states.count("GO")),
             ("BLOCKED / WIP", states.count("BLOCKED") + states.count("WIP")),
             ("Errors", states.count("ERROR")),
             ("Live claims", sum(p.get("claims_live", 0) for p in projects)),
             ("Pending acks", sum(p.get("ack_pending", 0) for p in projects))]
    summary = "".join('<div class="stat"><small>{}</small><strong>{}</strong></div>'.format(
        _escape(label), _escape(value)) for label, value in stats)
    return "".join(['<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1"><title>',
        _escape(title), '</title><style>', _STYLE, '</style></head><body><main><h1>',
        _escape(title), '</h1><small>Generated ', _escape(datetime.now().astimezone().isoformat(timespec="seconds")),
        '</small><section class="summary">', summary, '</section><div class="toolbar">',
        '<input id="filter" type="search" placeholder="Filter projects…" aria-label="Filter projects">',
        '<button data-sort="state" data-label="Sort by state" aria-pressed="false">Sort by state</button>',
        '<button data-sort="age" data-label="Sort by age" aria-pressed="false">Sort by age</button></div>',
        '<section id="grid" class="grid">', "".join(_card(p) for p in projects),
        '</section><p id="empty" class="muted" hidden>No matching projects.</p></main><script>',
        _SCRIPT, '</script></body></html>'])


def cmd_dashboard(project_dirs_or_aliases, out_path=None, title=None, open_after=False):
    projects = [p if isinstance(p, dict) else {"path": str(p), "alias": Path(p).name}
                for p in project_dirs_or_aliases]
    if not projects:
        return 2
    try:
        target = Path(out_path) if out_path else Path(projects[0]["path"]) / "DEVLOG.dashboard.html"
        target = target.expanduser().resolve()
        content = render_html(collect(projects), title or "Agent Fleet Dashboard")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        _print("Written: {}".format(target))
        if open_after:
            if sys.platform == "win32":
                os.startfile(str(target))
            else:
                webbrowser.open(target.as_uri())
    except Exception as exc:
        _print("Dashboard error: {}".format(exc))
        return 1  # P1 fix: write/open failure must not report success


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate a self-contained DEVLOG fleet dashboard.")
    parser.add_argument("--out", help="Output HTML path")
    parser.add_argument("--title", help="Dashboard title")
    parser.add_argument("--open", action="store_true", dest="open_after", help="Open after writing")
    parser.add_argument("projects", nargs="+", metavar="DIR", help="Project directory")
    args = parser.parse_args(argv)
    return cmd_dashboard(args.projects, args.out, args.title, args.open_after)


if __name__ == "__main__":
    sys.exit(main())

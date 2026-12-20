#!/usr/bin/env python3
# brick_devlog_handover.py
# 功能：多智能体协作开发协调日志(DEVLOG)工具
#       init 初始化 / append 追加条目 / check 验收门禁 / query 检索条目
# 用法：
#   python brick_devlog_handover.py init    --dir <项目目录> [--name 项目名]
#   python brick_devlog_handover.py append  --dir <项目目录> --agent <智能体名> --action "做了什么" \
#          [--files "文件1,文件2"] [--notes "复用/注意"] [--next "断点/下一步"] \
#          [--state GO|BLOCKED|WIP|HOLD] [--commit <hash>] [--strict-agent] [--registry <登记表.json>]
#   python brick_devlog_handover.py check   --dir <项目目录> [--tail N] [--full] [--onboard] [--json]
#   python brick_devlog_handover.py query   --dir <项目目录> [--agent 名] [--state S] [--since 3d|2026-11-01]
#          [--grep 关键词] [--limit N] [--full] [--json]
#   python brick_devlog_handover.py version
# 退出码：0=通过/成功  1=失败/拒绝  2=未建档(先跑 init)
# v1.1：append 改 OS 追加模式（并发不丢条目）；新增 next/state/commit 断点字段；check 输出断点摘要 + --tail；管道符自动清洗
# v1.3：①append 兼容 0 字节空 DEVLOG（stat 判空 + OSError 兜底，不再 seek 崩溃）②init/check 先判目录存在，友好 REFUSED/FAIL（不再抛原始 traceback）③前置依赖声明见 BRICK.md
# v1.4：①空文件契约闭环：append 对 0 字节报 EMPTY 引导 init，init 允许接管 0 字节（append 与 check 门禁不再产出/放过残缺 DEVLOG）②check 断点 next 向上回溯（最后一条没标断点时引自最近带 next 条目并标注序号；state 仍只看最后一条）③agent/commit 过 clean 防管道破解析；state 格式校验（大写字母/数字/_/-）④前置依赖表修正 safe_patch.py 实际路径
# v1.5：①换行注入防御：clean() 压平 \r\n（原只处理管道符，换行会让条目裂行且 check 仍 PASS）②check 升级为格式门禁：逐条正则解析 + 续行/垃圾行检出，表头改精确匹配 ③退出码语义化：新增 2=未建档 ④append 署名对照智能体目录登记表（不在册给 WARN，--strict-agent 才拒绝）⑤check 汇总"近 10 条非 GO 状态"，防流水条目顶掉阻塞状态 ⑥新增 query 子命令（--agent/--state/--since/--grep/--limit）⑦check --onboard 自动列主源（DEVLOG/project.md/README/交接文档）⑧长条目告警 + --tail 截断（--full 取全文）⑨--json 机器可读输出
# v1.6：吸收开源实践（AHP intent/landmine、LangGraph agent_trace、Agent Comms Capsule）①append 新增 --intent（计划未验证）/--hazard（雷区）/--parent #N（交接因果链）②条目自动写入序号 #N（parse_entry 解析 + _next_seq 计算）③check 摘要新增 intent/hazard 展示与"近窗雷区"聚合 ④query --json 含 seq/intent/hazard/parent
# v1.7：在 v1.6 之上再吸收五条开源实践（不覆盖 v1.6，纯增量）
#       ①claim/release 开工前占用（TICK.md「先 claim 再干活」+.tick.lock）：DEVLOG.claims.json + TTL，
#         同文件被两个 agent 占用→CONFLICT；check 常显活跃占用与冲突（防两个 agent 撞改同一文件）
#       ②DEVLOG.jsonl 双写索引（Basic Memory「markdown 是源、索引可重建」+ beads JSON 输出）：
#         append 同步追加一行 JSON；check 校验索引与日志条数一致，drift/corrupt 提示 --rebuild-index
#       ③check --brief（Cline Memory Bank 的 activeContext）：≤900 字交接摘要，可直接粘给下一个 agent
#       ④check --agents-snippet（AGENTS.md 跨工具标准）：输出可粘进项目 AGENTS.md 的接手协议片段
#       ⑤--evidence 证据指针（SpecStory「会话/记录落盘可回溯」）+ STALE 停摆告警（beads stale/decay）
#         + --commit auto 自动取 git HEAD（Backlog.md autoCommit）
# v1.7：①check 新增"未标注 state"统计——未显式标 state 的条目不再被'进行中'当 GO 静默吞掉，显式列数提醒接手者人工确认收口 ②修复 BRICK 完工协议标题（三步→四步）③回归测试固化至 tests/test_devlog_regression.py
# v1.10：新增 capsule 子命令（吸收 Agent Comms Context Capsule / AHP handoff.start）：一键把最后条目+近窗雷区+未收口聚合成可直接粘给 incoming agent 的 markdown 块，对方拿到即续、不必翻全程历史。纯增量，不动并发锁/索引。
# v1.12（zcode 锁补丁）：①锁获取 LK_LOCK(1Hz×10 次封顶)→LK_NBLCK+50ms 自旋（30 进程排队时队尾 10s 拿不到节拍即抛异常→降级裸写=丢条根因，双写测试耗时 10.044s 即命中上限的指纹）②锁最终失败由"WARN+无锁裸写"改为显式拒绝（CONFLICT exit 1，丢条是静默的、拒绝是可重试的）。claim：DEVLOG.claims.json zcode 至 06:52；验证：双写测试 4/4 + 30 进程压测
# v1.16（第二轮开源吸收 · 定稿轮）：4 个 agent 并行调研 GitHub 四方向，去重后落地 5 项真遗漏——
#   ①决策层 ADR-lite：--decision（为什么这么选）+ --supersedes #N（取代链，吸收 joelparkerhenderson/architecture-decision-record、Kadence）
#   ②验收标准 --accept（design-by-contract，吸收 MetaGPT/Swarm 的交接包契约）③雷区风险分级 --severity P0/P1/P2（capsule 按严重度排序）
#   ④应急预案 --contingency（SBAR contingency，若 X 坏则做 Y）⑤防循环交接检测（parent 链超 6 跳/成环→WARN，吸收 Swarm/AutoGen 终止条件）
#   已核对"无遗漏"项（v1.9/v1.14 已覆盖，不重复吸收）：claim 的 TTL 自动失效、ack 签收=接收确认闭环、自旋文件锁、hash 链、state-map、ready 依赖感知；
#   评估为过度设计/架构不适用故不吸收：fencing token（append 不强制 claim 所有权）、CRDT、filelock timeout（已有 NBLCK 自旋）
# v1.17（定稿后小补丁，纯增量）：①capsule 加 `--decision-only` 视图——只聚焦决策层（decision+取代链+验收+应急+intent），砍掉路线图/雷区/未收口状态噪音 ②check 防循环交接检测新增结构化 `ring_risk` 字段（has_ring/over_limit/max_depth/ring_entries/long_chains/risk_level），文本 WARN 之外给机器消费
# v1.19（交接身份五要素 · 用户批 2026-11-26）：append 新增 --session（线程ID：ses_*/chat_id/sid/conversation_id）与 --instance（多开实例 PID/数据目录）可选字段，渲染在条目尾部；--files 帮助文案改为绝对路径优先。背景：多开并行下「在哪个对话框/哪个实例/哪个线程」重探成本最高，交接必须显式记录（主 SOP v1.32 §12 交接身份五要素配套）。
# 依赖：标准库，零外部依赖
# 契约：DEVLOG.md 追加式，禁止改写历史条目；本工具绝不覆盖已存在的 DEVLOG.md
import argparse
import json
import os
import time
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

HEADER_MARK = "# DEVLOG"
ENTRY_PREFIX = "- ["
# 一条合法条目：- [YYYY-MM-DD HH:MM] [agent] 动作 | 文件 | 备注 [| key:value ...]
HEAD_RE = re.compile(r"^- \[([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2})\] \[([^\[\]]+)\] (.+)$")
TS_FMT = "%Y-%m-%d %H:%M"
LONG_FIELD_WARN = 200      # 单字段超此长度告警（DEVLOG 不是日报）
TAIL_TRUNC = 240           # --tail 默认单行截断长度
IN_PROGRESS_WINDOW = 10    # check 汇总"近 N 条非 GO 状态"
OK_STATES = ("", "GO")
STALE_DAYS = 7             # v1.7：最近条目超过 N 天 → STALE 停摆告警（吸收 beads 的 stale/decay）
DEFAULT_CLAIM_TTL = 120    # v1.7：占用有效期（分钟）
SCHEMA = 1                 # v1.7：JSONL 索引的 schema 号
LONG_NOTES_SPILL = 4000    # v1.12：notes 超此长度强制落 DEVLOG.notes/，条目只留指针（吸收 agent-work-mem ≤4KB）
DEFAULT_REGISTRY = "D:/2016AI/one-ai-brain/99-META/凭证台账/智能体目录登记表.json"
TOOL_PATH = str(Path(__file__).resolve())   # v1.7：--agents-snippet 里写绝对路径，粘到 AGENTS.md 即可复制执行

EXIT_OK, EXIT_FAIL, EXIT_NOT_INIT = 0, 1, 2


def devlog_path(project_dir):
    return Path(project_dir) / "DEVLOG.md"


def index_path(project_dir):
    """v1.9 机器索引：每行一个 JSON 条目，和 DEVLOG.md 同步追加（OS 追加模式）。"""
    return Path(project_dir) / "DEVLOG.jsonl"


def claims_path(project_dir):
    """v1.9 占用登记：谁此刻声明了哪些文件（TTL 到期自动失效）。"""
    return Path(project_dir) / "DEVLOG.claims.json"


def _read_text(p, path_label=""):
    """读取文本（容 BOM）。失败返回 (None, 错误说明)，绝不吞错装成功。"""
    try:
        return p.read_text(encoding="utf-8-sig"), ""
    except UnicodeDecodeError as e:
        return None, f"编码不是 UTF-8，无法解析：{e}"
    except OSError as e:
        return None, f"读取失败：{e}"


def _split_list(s):
    """逗号/分号/顿号分隔的清单（files/evidence 共用），去空白项。"""
    if not s:
        return []
    return [x.strip() for x in re.split(r"[,;、]", str(s)) if x.strip()]


def parse_entry(line):
    """把一行条目解析成 dict；不合格式返回 None（check 据此当门禁）。
    分段用 ' | '，至少 3 段（动作/文件/备注）；后续段按 key:value 自描述。"""
    if not line.startswith(ENTRY_PREFIX):
        return None
    segs = line.split(" | ")
    if len(segs) < 3:
        return None
    m = HEAD_RE.match(segs[0])
    if not m:
        return None
    ts_s, agent, action = m.group(1), m.group(2).strip(), m.group(3).strip()
    if not ts_s or not agent or not action:
        return None
    try:
        datetime.strptime(ts_s, TS_FMT)
    except ValueError:
        return None
    extras = {}
    seq = None
    for seg in segs[3:]:
        seg = seg.strip()
        if not seg:
            continue
        mseq = re.fullmatch(r"#(\d+)", seg)   # 独立序号段 #N（v1.6 起自动写入）
        if mseq:
            seq = int(mseq.group(1))
            continue
        k, sep, v = seg.partition(":")
        if sep and k.strip().lower() in ("commit", "state", "next", "intent", "hazard", "parent",
                                          "evidence", "id", "override", "diff", "rationale",
                                          "blocked-on", "blocked_on", "h", "decision",
                                          "supersedes", "accept", "contingency"):
            extras[k.strip().lower()] = v.strip()
    parent = extras.get("parent", "")
    if parent:
        parent = parent[1:] if parent.startswith("#") else parent
        parent = parent if parent.isdigit() else ""
    haz_raw = extras.get("hazard", "")
    msev = re.match(r"^\[(P[0-2])\]\s*(.*)$", haz_raw.strip())
    severity = msev.group(1) if msev else ""
    ov = extras.get("override", "").lstrip("#")
    sup = extras.get("supersedes", "").lstrip("#")
    return {
        "ts": ts_s, "agent": agent, "action": action,
        "files": segs[1].strip(), "notes": segs[2].strip(),
        "state": extras.get("state", ""), "next": extras.get("next", ""),
        "commit": extras.get("commit", ""), "seq": seq,
        "intent": extras.get("intent", ""), "hazard": haz_raw, "severity": severity,
        "parent": parent, "raw": line,
        "evidence": _split_list(extras.get("evidence", "")),
        "override": ov if ov.isdigit() else "",
        "diff": extras.get("diff", ""), "rationale": extras.get("rationale", ""),
        "blocked_on": (extras.get("blocked-on") or extras.get("blocked_on") or "").strip().lower(),
        "decision": extras.get("decision", ""), "supersedes": sup if sup.isdigit() else "",
        "accept": extras.get("accept", ""), "contingency": extras.get("contingency", ""),
        "h": extras.get("h", ""),
        "age": _age_days(ts_s),
    }


def _age_days(ts_s):
    try:
        return round((datetime.now() - datetime.strptime(ts_s, TS_FMT)).total_seconds() / 86400, 1)
    except ValueError:
        return None


def _collect(p):
    """读文件并解析：返回 (entries, malformed_lines, orphan_lines, error)
    orphan = 日志区里既不是表头/说明、也不是合法条目的非空行（多是换行注入留下的续行）。"""
    text, err = _read_text(p)
    if text is None:
        return [], [], [], err
    lines = text.splitlines()
    entries, malformed, orphans = [], [], []
    in_log = False
    for ln in lines:
        s = ln.strip()
        if s.startswith("## 日志"):
            in_log = True
            continue
        if not s:
            continue
        if s.startswith(ENTRY_PREFIX):
            e = parse_entry(ln)
            if e:
                entries.append(e)
            else:
                malformed.append(ln)
            continue
        if not in_log:
            continue
        if s.startswith("#") or s.startswith(">") or s.startswith("条目格式"):
            continue
        orphans.append(ln)
    return entries, malformed, orphans, ""


# ---------------------------------------------------------------- init

def devlog_init(project_dir, project_name=None):
    """初始化 DEVLOG.md（v2.2.4 P2: 全流程持 DEVLOG.lock，防并发 init 双写覆盖）。"""
    d = Path(project_dir)
    if not d.is_dir():
        return False, f"REFUSED: 项目目录不存在或不是目录：{d}（先建好项目目录再 init）"
    with _DevlogLock(project_dir):
        return _devlog_init_locked(project_dir, project_name)


def _devlog_init_locked(project_dir, project_name=None):
    d = Path(project_dir)
    if not d.is_dir():
        return False, f"REFUSED: 项目目录不存在或不是目录：{d}（先建好项目目录再 init）"
    p = devlog_path(project_dir)
    took_over_empty = False
    if p.exists():
        if p.stat().st_size == 0:
            took_over_empty = True
        else:
            return False, f"REFUSED: {p} 已存在（追加式日志绝不覆盖，直接用 append）"
    name = project_name or Path(project_dir).name
    content = f"""# DEVLOG — {name} 开发协调日志

> 多智能体协作契约：接手先读本文件与 README，再做只读体检，报计划后动手；完工必追加条目。
> 本日志追加式：只许追加，禁止改写/删除历史条目。密钥/私钥/助记词永不写入本文件。

条目格式：`- [YYYY-MM-DD HH:MM] [agent] 做了什么 | 改动文件(逗号分隔) | 复用方式/注意事项`（append 工具自动生成）

## 日志
"""
    try:
        p.write_text(content, encoding="utf-8")
    except OSError as e:
        return False, f"FAIL: 写入失败：{e}"
    extra = "（接管原 0 字节空文件）" if took_over_empty else ""
    return True, f"OK: 已创建 {p}{extra}"


def _next_seq(entries):
    """下一跳序号：取已解析条目里最大的 #N + 1。

    历史日志（v1.6 之前）没有 #N，此时按"条目总数 + 1"续号，不能从 1 重来——
    否则新条目会跟老日志里隐含的"第 1 条"撞号，`--parent #N` 的引用链就指错人。"""
    mx = 0
    for e in entries:
        s = e.get("seq")
        if isinstance(s, int):
            mx = max(mx, s)
    if mx == 0:
        return len(entries) + 1
    return mx + 1


# ---------------------------------------------------------------- append

_PROC_LOCK = None


def _get_proc_lock():
    """进程内线程锁（懒初始化，避免 import 顺序问题）。"""
    global _PROC_LOCK
    if _PROC_LOCK is None:
        import threading
        _PROC_LOCK = threading.Lock()
    return _PROC_LOCK


class _DevlogLock:
    """追加写锁（跨进程 + 跨线程，标准库实现：Windows msvcrt.locking / POSIX fcntl.flock）。

    为什么必须有：`open(p,"a")` 在 Windows 上是"定位到末尾再写"的模拟追加，30 个线程同时写会
    撞同一偏移，实测丢行 + 序号集体重号（30 条日志全是 #1/#2）。锁必须锁**固定偏移**（第 0 字节）：
    锁在 EOF 偏移上等于各进程各占一段，完全没有互斥效果（第一版就踩了这个坑）。"""

    PATIENCE_S = 20.0   # 锁获取耐心上限：超过后宁可显式拒绝，也不降级无锁裸写（丢条是静默的，拒绝是可重试的）

    def __init__(self, project_dir):
        self.path = Path(project_dir) / "DEVLOG.lock"
        self.fh = None
        self.locked = False

    def __enter__(self):
        self._lk = _get_proc_lock()
        self._lk.acquire()
        try:
            self.fh = open(self.path, "a+b")
            if self.fh.tell() == 0:
                self.fh.write(b"0")
            self.fh.seek(0)                      # 固定偏移：所有写者锁同 1 字节
            if os.name == "nt":
                # LK_LOCK 内部 1 秒 1 次、10 次封顶：30 进程排队时队尾进程 10s 内等不到节拍
                # 就抛异常 → 降级裸写=丢条根因（test_concurrent_append_dual_write 耗时
                # 10.044s 正是命中该上限的指纹）。改 NBLCK+50ms 自旋：同等耐心下重试密度×20。
                import msvcrt
                import time as _t
                _deadline = _t.monotonic() + self.PATIENCE_S
                while True:
                    try:
                        msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        if _t.monotonic() >= _deadline:
                            raise
                        _t.sleep(0.05)
            else:
                import fcntl
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX)
            self.locked = True
        except (OSError, ImportError):
            self.locked = False
        return self

    def __exit__(self, *exc):
        try:
            if self.fh:
                if self.locked:
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
                self.fh.close()
        except OSError:
            pass
        finally:
            self._lk.release()
        return False


def _ends_with_newline(p):
    """尾部是否有换行（手工编辑残留要补，否则新条目会黏在上一行上）。"""
    try:
        with open(p, "rb") as rf:
            rf.seek(-1, 2)
            return rf.read(1) == b"\n"
    except OSError:
        return True


def clean(s):
    """写入前清洗：管道符是分段符、换行会裂行。两者都会让条目不可解析，统一压平。"""
    s = str(s).replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("|", "／")
    if "\n" in s:
        s = " ⏎ ".join(part.strip() for part in s.split("\n") if part.strip() != "" )
    return s.strip()


def load_registry(path=None):
    """读智能体目录登记表的 agent 名单；不可用返回 None（不阻断写入）。"""
    p = Path(path or os.environ.get("DEVLOG_AGENT_REGISTRY") or DEFAULT_REGISTRY)
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    agents = data.get("agents")
    if not isinstance(agents, dict):
        return None
    return [str(k) for k in agents.keys()]


def agent_known(name, names):
    """true=在册（含 doubao01→doubao 这类序号后缀）；false=不在册；None=无登记表可判。"""
    if not names:
        return None
    n = name.strip().casefold()
    pool = {k.casefold() for k in names}
    if n in pool:
        return True
    base = re.sub(r"[_\-. ]?0*\d+$", "", n)  # doubao01 / qwenwork-1 → 去后缀
    return base in pool if base else False


def devlog_append(project_dir, agent, action, files, notes="", next_="", state="", commit="",
                  registry=None, strict_agent=False, intent="", hazard="", parent="",
                  evidence="", with_index=True, allow_secret=False,
                  override="", diff="", rationale="", blocked_on="",
                  decision="", supersedes="", accept="", contingency="", severity="",
                  session="", instance=""):
    """追加一条标准条目。OS 追加模式写入：不读全文、不覆写，多智能体并发时绝不丢他人条目
    （read-modify-write 全量覆写是并发丢条目的根因，v1.1 起弃用）。
    DEVLOG 不存在报 NOT_INITIALIZED、0 字节报 EMPTY（均应先 init）。
    返回 (ok, msg)；msg 可能含多行 WARN。"""
    p = devlog_path(project_dir)
    if not p.exists():
        return False, f"NOT_INITIALIZED: {p} 不存在，先跑 init 再 append"
    if p.stat().st_size == 0:
        return False, (f"NOT_INITIALIZED: {p} 是 0 字节空文件（未初始化），"
                       "先跑 init 建档结构再 append")
    # #N 必须在写锁内重新计算（并发时先算后写会全员撞同一个序号）
    ts = datetime.now().strftime(TS_FMT)
    warns = []

    agent_c = clean(agent)
    action_c = clean(action)
    files_c = clean(files)
    notes_c = clean(notes)
    next_c = clean(next_)

    for label, val in (("action", action), ("notes", notes), ("intent", intent), ("hazard", hazard),
                       ("decision", decision), ("accept", accept), ("contingency", contingency)):
        if str(val).count("\n") or "\r" in str(val):
            warns.append(f"WARN: --{label} 含换行，已压成单行（⏎）以免条目裂行")
        if len(str(val)) > LONG_FIELD_WARN:
            warns.append(f"WARN: --{label} 长度 {len(str(val))} > {LONG_FIELD_WARN} 字，"
                         "建议长内容落文件、条目里只给路径（DEVLOG 不是日报）")

    if not agent_c:
        return False, "REFUSED: --agent 不能为空（署名=谁动的，缺了就没法按人过滤）"

    # v2.0: 先规范化（反斜杠/项目内绝对路径/Git Bash 污染），再校验
    evidence = _norm_evidence_paths(evidence, project_dir)
    # v1.19③evidence 应为可复核路径（实测把描述文字当 evidence："矩阵 §1 两行已更新可 grep…"被当路径校验必然不存在）
    for ev in _split_list(evidence):
        ev_s = (ev or "").strip()
        if ev_s and " " in ev_s and len(ev_s) > 25 and not any(c in ev_s for c in (os.sep, "/", ".")):
            return False, (f"REFUSED: --evidence «{ev_s[:40]}» 不像文件路径（含空格、无路径分隔符与扩展名）。"
                           "evidence 只放可复核的落盘产物路径；过程描述请挪 --notes")
    # v1.12：写入前密钥过滤（吸收 mem0）。日志会被所有接手 agent 读到，密钥写进来等于外泄
    hits = _secret_scan(action, notes, next_, intent, hazard, evidence, diff, rationale, decision, accept, contingency, files, session, instance)  # v2.2.3 P1: 全字段覆盖
    if hits:
        label = "、".join(hits)
        if not allow_secret:
            return False, (f"REFUSED: 疑似凭证/密钥写入日志（命中：{label}）。"
                           "凭据唯一真相源是 99-META/凭证台账/，别写进 DEVLOG；"
                           "确属脱敏示例/占位符请改写后再写，或加 --allow-secret 强行放行")
        warns.append(f"WARN: 仍含疑似凭证（{label}），已按 --allow-secret 放行，请确认不是真值")

    if len(notes_c) > LONG_NOTES_SPILL:
        ref = _spill_note(project_dir, notes_c)
        warns.append(f"WARN: --notes {len(notes_c)} 字 > {LONG_NOTES_SPILL}，正文已落 {ref}，条目只留指针")
        notes_c = notes_c[:80].replace("|", "／") + f"…（全文 {ref}）"

    names = load_registry(registry)
    known = agent_known(agent, names)
    if known is False:
        warn = (f"WARN: 署名 '{agent}' 不在智能体目录登记表（{len(names)} 个在册），"
                "按 agent 过滤会失效；请先补登记表或改用规范名")
        if strict_agent:
            return False, (f"REFUSED: --strict-agent 已开启，署名 '{agent}' 不在登记表；"
                           f"在册：{', '.join(sorted(names))}")
        warns.append(warn)

    if commit == "auto":
        commit = _git_head(project_dir)
        if not commit:
            warns.append("WARN: --commit auto 未取到 git HEAD（非 git 仓库或 git 不可用），本字段留空")

    entry = f"- [{ts}] [{agent_c}] {action_c} | {files_c} | {notes_c} | #%SEQ%"
    if commit:
        entry += f" | commit:{clean(commit)}"
    if state:
        st = state.strip().upper()
        if not re.fullmatch(r"[A-Z0-9_\-]+", st):
            return False, (f"REFUSED: --state 值 '{state}' 非法：只允许大写字母/数字/下划线/连字符"
                           "（GO/BLOCKED/WIP/HOLD 等单词记号，禁管道与空格）")
        entry += f" | state:{st}"
        if st not in OK_STATES and not next_c:
            warns.append(f"WARN: state={st} 但没给 --next，接手者看不到卡在哪；"
                         "受阻/未完条目务必写断点")
    if next_c:
        entry += f" | next:{next_c}"
    if intent:
        entry += f" | intent:{clean(intent)}"
    if hazard:
        sev = f"[{severity}] " if severity else ""
        entry += f" | hazard:{sev}{clean(hazard)}"
    if decision:
        entry += f" | decision:{clean(decision)}"
    if supersedes:
        sn = str(supersedes).strip().lstrip("#")
        if sn.isdigit():
            entry += f" | supersedes:#{sn}"
        else:
            warns.append(f"WARN: --supersedes '{supersedes}' 非法（需 #N 或纯数字），已忽略")
    if accept:
        entry += f" | accept:{clean(accept)}"
    if contingency:
        entry += f" | contingency:{clean(contingency)}"
    if parent:
        pn = parent.strip().lstrip("#")
        if pn.isdigit():
            entry += f" | parent:#{pn}"
        else:
            warns.append(f"WARN: --parent '{parent}' 非法（需 #N 或纯数字），已忽略")
    if evidence:
        entry += f" | evidence:{clean(evidence)}"
    # v1.19 交接身份五要素：实例/线程身份优先记录（多开场景 ID 才是锚，标题会漂移）
    if instance:
        entry += f" | instance:{clean(instance)}"
    if session:
        entry += f" | session:{clean(session)}"

    # v1.13：override 信封（吸收 chap 的 approve/override 审计）——人改 agent 产出必须留 diff+理由
    if override:
        on = str(override).strip().lstrip("#")
        if not on.isdigit():
            return False, f"REFUSED: --override '{override}' 非法（需 #N 或纯数字，指向被改的那条）"
        if not str(diff).strip() or not str(rationale).strip():
            return False, ("REFUSED: --override 必须同时给 --diff（改了什么）和 --rationale（为什么改）——"
                           "只记'我改过'等于没审计")
        entry += (f" | override:#{on} | diff:{clean(diff)[:LONG_FIELD_WARN]}"
                  f" | rationale:{clean(rationale)[:LONG_FIELD_WARN]}")
        if not any(e.get("seq") == int(on) for e in _collect(p)[0]):
            warns.append(f"WARN: --override #{on} 在日志里找不到（可能已被并行走号），请核对被改条目")

    # v1.13：显式声明"卡在谁身上"（吸收 agent-work-mem 的"缺能力主动声明，不静默失败"）
    if blocked_on:
        bo = str(blocked_on).strip().lower()
        if bo not in ("user", "external"):
            return False, f"REFUSED: --blocked-on 只接受 user（等人点头/答案）或 external（等外部资源），收到 '{blocked_on}'"
        if state.strip().upper() != "BLOCKED":
            warns.append("WARN: --blocked-on 一般配 --state BLOCKED 用；当前 state 不是 BLOCKED，映射时仍以 blocked-on 为准")
        entry += f" | blocked-on:{bo}"

    # v2.2.3 P1 fix: 补换行已移入锁内（_ends_with_newline 分支），锁外裸写是并发撕裂窗口
    try:
        with _DevlogLock(project_dir) as lk:
            if not lk.locked:
                # 无锁写的丢条是静默的，显式拒绝是调用方可重试的：并发安全优先于便利
                return False, ("CONFLICT: 未拿到 DEVLOG.lock（锁竞争异常或文件系统不支持字节锁），"
                               "已拒绝无锁写入；请稍后重试 append，或检查 DEVLOG.lock 是否被残留进程占用")
            prev_entries = _collect(p)[0]
            seq = _next_seq(prev_entries)
            entry = entry.replace("%SEQ%", str(seq))
            # v1.14 吸收 chap 的 hash 链：h = sha1(上一条 h + 本条全文)，锁内算，篡改断链即报
            # v2.2.4 P2 fix: 链头跳过 hooks 的 h:auto（无签名条目），取最近一个 16-hex 签名条目
            _chain_head = ""
            for _pe in reversed(prev_entries):
                _ph = _pe.get("h") or ""
                if _ph and _ph != "auto" and re.fullmatch(r"[0-9a-f]{16}", _ph):
                    _chain_head = _ph
                    break
            entry += f" | h:{_chain_hash(_chain_head, entry)}"
            # 一次 write 落盘（含可能需要的补换行）：分两次写会给并发留出"黏行"窗口
            data = entry + "\n"
            if not _ends_with_newline(p):
                data = "\n" + data
            with open(p, "a", encoding="utf-8") as f:
                f.write(data)
            if with_index:
                rec = {"schema": SCHEMA, "seq": seq, "ts": ts, "agent": agent_c, "action": action_c,
                       "files": _split_list(files_c) if files_c != "-" else [],
                       "notes": notes_c, "state": state.strip().upper() if state else "",
                       "next": next_c, "intent": clean(intent),
                       "hazard": (f"[{severity}] {clean(hazard)}" if severity else clean(hazard)),
                       "severity": severity,
                       "parent": (parent.strip().lstrip("#") if parent else ""),
                       "commit": clean(commit), "evidence": _split_list(evidence),
                       "decision": clean(decision), "supersedes": (str(supersedes).strip().lstrip('#') if supersedes else ""),
                       "accept": clean(accept), "contingency": clean(contingency)}
                ok_i, msg_i = append_index(project_dir, rec)
                if not ok_i:
                    warns.append("WARN: " + msg_i)
    except OSError as e:
        return False, f"FAIL: 写入失败：{e}"

    head = f"OK: 已追加条目到 {p}"
    return True, "\n".join([head] + warns)


# ---------------------------------------------------------------- v1.9 机器索引（吸收 Basic Memory「markdown 是源、索引可重建」）

def append_index(project_dir, record):
    """与 DEVLOG.md 同一次操作追加一行 JSON（OS 追加模式，并发不丢）。
    索引写失败不阻断主日志，但必须告警——否则机器侧读到的是旧视图。"""
    try:
        with open(index_path(project_dir), "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        return True, ""
    except OSError as e:
        return False, f"JSONL 索引写入失败：{e}（日志已写，索引不一致，跑 check --rebuild-index 修补）"


def load_index(project_dir):
    """读索引：不存在→None；损坏→(None, 错误说明)。"""
    p = index_path(project_dir)
    if not p.exists():
        return None
    try:
        return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except (OSError, ValueError) as e:
        return None, str(e)


def rebuild_index(project_dir):
    # v2.2.3 P0: rebuild 是全量 RMW+replace，必须持锁
    with _DevlogLock(project_dir):
        return _rebuild_index_locked(project_dir)


def _rebuild_index_locked(project_dir):
    """用 DEVLOG.md（唯一真相）重建索引，原子替换：坏的日志不允许被固化成索引。"""
    p = devlog_path(project_dir)
    if not p.exists():
        return False, f"NOT_INITIALIZED: {p} 不存在"
    entries, malformed, orphan_ls, err = _collect(p)
    if err:
        return False, f"FAIL: {err}"
    if malformed or orphan_ls:
        return False, (f"REFUSED: 日志有 {len(malformed)} 条不合格式、{len(orphan_ls)} 行续行，"
                       "先修日志再重建索引（否则索引会把坏行也固化）")
    tmp = index_path(project_dir).with_suffix(".jsonl.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps({
                    "schema": SCHEMA, "seq": e.get("seq"), "ts": e["ts"], "agent": e["agent"],
                    "action": e["action"], "files": _split_list(e["files"]) if e["files"] != "-" else [],
                    "notes": e["notes"], "state": e["state"], "next": e["next"],
                    "intent": e.get("intent", ""), "hazard": e.get("hazard", ""),
                    "severity": e.get("severity", ""), "parent": e.get("parent", ""),
                    "commit": e["commit"], "evidence": e.get("evidence", []),
                    "decision": e.get("decision", ""), "supersedes": e.get("supersedes", ""),
                    "accept": e.get("accept", ""), "contingency": e.get("contingency", ""),
                }, ensure_ascii=False) + "\n")
        os.replace(tmp, index_path(project_dir))
    except OSError as e:
        return False, f"FAIL: 重建索引失败：{e}"
    return True, f"OK: 已用 {len(entries)} 条日志重建索引 {index_path(project_dir)}"


def _git_head(project_dir):
    """v1.9：--commit auto 用；取不到返回空串（不报错，只告警）。"""
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(project_dir),
                           capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


# ---------------------------------------------------------------- v1.9 占用登记（吸收 TICK.md「先 claim 再干活」）

def _load_claims(project_dir):
    p = claims_path(project_dir)
    if not p.exists():
        return {"schema": SCHEMA, "claims": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {"schema": SCHEMA, "claims": [], "_corrupt": True}
    if not isinstance(data, dict) or not isinstance(data.get("claims"), list):
        return {"schema": SCHEMA, "claims": [], "_corrupt": True}
    return data


def _save_claims(project_dir, data):
    """原子写（临时文件 + os.replace）：并发时不会读到半截 JSON。"""
    p = claims_path(project_dir)
    tmp = p.with_suffix(f".json.tmp.{os.getpid()}.{time.time_ns()}")  # v2.2.3 P0: 唯一tmp防并发互装
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
        return True, ""
    except OSError as e:
        return False, f"FAIL: 写占用登记失败：{e}"


def _norm_one(f):
    n = str(f or "").strip().replace("\\", "/").lower()
    return n.rstrip("/")


def _norm_evidence_paths(evidence_str, project_dir):
    """v2.2.4: evidence 路径规范化。
    ①反斜杠→正斜杠 ②项目内绝对路径→项目相对 POSIX ③Git Bash/MSYS 污染修复。
    P2 修正：污染判定收紧——只有"1-2字符纯盘符段 + 下一段含 Program Files/Git 或盘符路径"
    才算污染；合法的 "a;b"（两个单字符文件名）不再被误并。"""
    raw = str(evidence_str or "").replace("\\", "/").strip()
    if not raw:
        return ""

    segs = raw.split(";")
    repaired, i = [], 0
    while i < len(segs):
        sg = segs[i].strip()
        nxt = segs[i + 1].strip() if i + 1 < len(segs) else ""
        is_drive_junk = bool(re.fullmatch(r"[A-Za-z]", sg))
        next_looks_msys = bool(re.match(r"^/?(?:[A-Za-z]:/Program Files/Git/|[A-Za-z]:/)", nxt))
        if is_drive_junk and next_looks_msys:
            rest = nxt
            m_msys = re.match(r"^/?(?:[A-Za-z]:)/Program Files/Git/(.*)$", rest)
            if m_msys:
                rest = m_msys.group(1)
            repaired.append(rest)
            i += 2  # 消费污染段与其后的真实路径
            continue
        repaired.append(sg)
        i += 1
    raw = ";".join(x for x in repaired if x)

    proj = os.path.abspath(str(project_dir or "")).replace("\\", "/").lower().rstrip("/")
    out = []
    for ev in raw.split(";"):
        e = ev.strip()
        if not e:
            continue
        try:
            if os.path.isabs(e):
                ep = os.path.abspath(e).replace("\\", "/").lower().rstrip("/")
                if proj and ep.startswith(proj + "/"):
                    e = os.path.relpath(e, project_dir).replace("\\", "/")
        except (ValueError, OSError):
            pass
        out.append(e)
    return ";".join(out)



def _live_claims(data):
    now = datetime.now()
    live, expired = [], []
    for c in data.get("claims", []):
        try:
            exp = datetime.strptime(c.get("expires_at", ""), TS_FMT)
        except ValueError:
            expired.append(c)
            continue
        (live if exp > now else expired).append(c)
    return live, expired


def _overlap(fa, fb):
    a, b = _norm_one(fa), _norm_one(fb)
    if not a or not b:
        return False
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def do_claim(project_dir, agent, files, purpose="", ttl_min=DEFAULT_CLAIM_TTL, force=False):
    d = Path(project_dir)
    if not d.is_dir():
        return False, f"REFUSED: 项目目录不存在：{d}"
    if not devlog_path(project_dir).exists():
        return False, f"NOT_INITIALIZED: {devlog_path(project_dir)} 不存在，先跑 init 再 claim"
    wants = [_norm_one(f) for f in files if _norm_one(f)]
    if not wants:
        return False, "REFUSED: --files 不能为空（占用必须有明确文件/目录，否则等于全局锁）"
    _with_lock = _DevlogLock(project_dir)  # v2.2.3 P0: claim RMW 必须持锁
    with _with_lock:
        return _do_claim_locked(project_dir, agent, files, purpose, ttl_min, force)


def _do_claim_locked(project_dir, agent, files, purpose="", ttl_min=DEFAULT_CLAIM_TTL, force=False):
    wants = [_norm_one(f) for f in files if _norm_one(f)]
    data = _load_claims(project_dir)
    live, _ = _live_claims(data)
    conflicts = []
    for c in live:
        if c.get("agent", "").lower() == agent.strip().lower():
            continue
        for f in c.get("files", []):
            if any(_overlap(f, w) for w in wants):
                conflicts.append((c.get("agent"), f, c.get("expires_at")))
    if conflicts and not force:
        detail = "；".join(f"{a} 占用 {f}（至 {e}）" for a, f, e in conflicts)
        return False, (f"CONFLICT: 目标已被占用 → {detail}\n"
                       "换文件 / 等对方 release / 或 --force 强行占用（风险自负）")
    own = [c for c in live if c.get("agent", "").lower() == agent.strip().lower()]
    now = datetime.now()
    exp = (now + timedelta(minutes=ttl_min)).strftime(TS_FMT)
    merged = sorted({f for c in own for f in c.get("files", [])} | set(wants))
    data["claims"] = [c for c in data.get("claims", []) if c not in own]
    data["claims"].append({"agent": agent.strip(), "files": merged, "purpose": purpose,
                           "created_at": now.strftime(TS_FMT), "expires_at": exp, "ttl_min": ttl_min})
    ok, msg = _save_claims(project_dir, data)
    if not ok:
        return False, msg
    tail = ""
    if conflicts:
        tail = f"\nWARN: 强行覆盖了 {len(conflicts)} 处他人占用（{', '.join(a for a, _f, _e in conflicts)}）"
    return True, (f"OK: {agent} 已占用 {', '.join(merged)}（至 {exp}，TTL {ttl_min} 分钟）"
                  "\n提醒：完工后 release，否则 TTL 到期前别人会一直被挡" + tail)


def do_release(project_dir, agent, files=None, all_=False):
    if not claims_path(project_dir).exists():
        return True, "OK: 无占用登记，无需释放"
    data = _load_claims(project_dir)
    own = [c for c in data.get("claims", []) if c.get("agent", "").lower() == agent.strip().lower()]
    if not own:
        return True, f"OK: {agent} 当前无占用"
    if all_ or not files:
        data["claims"] = [c for c in data.get("claims", []) if c not in own]
        ok, msg = _save_claims(project_dir, data)
        return (True, f"OK: 已释放 {agent} 的全部占用（{len(own)} 条）") if ok else (False, msg)
    drop = {_norm_one(f) for f in files if _norm_one(f)}
    kept = []
    for c in data.get("claims", []):
        if c.get("agent", "").lower() == agent.strip().lower():
            remain = [f for f in c.get("files", []) if _norm_one(f) not in drop]
            if remain:
                c["files"] = remain
                kept.append(c)
            continue
        kept.append(c)
    data["claims"] = kept
    ok, msg = _save_claims(project_dir, data)
    return (True, f"OK: 已释放 {agent} 的 {', '.join(sorted(drop))}") if ok else (False, msg)


def _claims_summary(project_dir):
    data = _load_claims(project_dir)
    live, expired = _live_claims(data)
    conflicts = []
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            if a.get("agent", "").lower() == b.get("agent", "").lower():
                continue
            for fa in a.get("files", []):
                for fb in b.get("files", []):
                    if _overlap(fa, fb):
                        conflicts.append((a.get("agent"), b.get("agent"), fa, fb))
    return {"live": live, "expired": len(expired), "conflicts": conflicts,
            "corrupt": bool(data.get("_corrupt"))}


# ---------------------------------------------------------------- check

def _onboard(project_dir):
    """接手者"找主源"的自动化：列 DEVLOG/README/project.md/交接文档 的存在与新旧。"""
    d = Path(project_dir)
    info = {}

    def stamp(f):
        try:
            st = f.stat()
            return {"path": str(f), "size": st.st_size,
                    "mtime": datetime.fromtimestamp(st.st_mtime).strftime(TS_FMT)}
        except OSError:
            return None

    dl = devlog_path(project_dir)
    info["devlog"] = stamp(dl)
    for key, name in (("readme", "README.md"), ("project_md", "project.md")):
        info[key] = stamp(d / name) if (d / name).exists() else None
    handovers = sorted(d.glob("*交接文档*.md"), key=lambda x: x.stat().st_mtime, reverse=True)
    info["handover_docs"] = [stamp(f) for f in handovers[:5]]
    return info


def _superseded_map(entries):
    """v1.15 吸收 getzep/graphiti bi-temporal：被后续 supersedes:#N 推翻的条目映射（失效不删除，指针盖过）。"""
    m = {}
    for e in entries:
        s = e.get("supersedes")
        if s and str(s).isdigit():
            k = int(s)
            cur = e.get("seq") or 0
            if k not in m or cur > m[k]:
                m[k] = cur
    return m


def _format_entry_line(e, full=False, superseded_by=None):
    s = e["raw"]
    sq = e.get("seq")
    if superseded_by and sq in superseded_by:
        s += "  ←【已被 #%s 推翻，以新条目为准】" % superseded_by[sq]
    return s if full or len(s) <= TAIL_TRUNC else s[:TAIL_TRUNC] + f" …(+{len(s) - TAIL_TRUNC}字)"


def _brief(project_dir, entries, last, state_v, next_v, in_progress, claims, onboard, hazards):
    """v1.7 交接摘要（吸收 Cline Memory Bank 的 activeContext：一屏说清'现在在哪、下一步做什么'）。
    限制 900 字：粘给下一个 agent 时不占它的上下文预算。"""
    now = datetime.now().strftime(TS_FMT)
    name = Path(project_dir).name
    lines = [f"# 交接摘要 · {name} · {now}",
             f"- 日志：{len(entries)} 条，最近 {last['ts']} [{last['agent']}] #{last.get('seq') or '无序号'}",
             f"- 断点：state={state_v} | next={next_v[:150]}"]
    if last.get("intent"):
        lines.append(f"- 意图(intent)：{last['intent'][:120]}")
    if hazards:
        lines.append(f"- ⚠ 雷区 {len(hazards)} 条：" + "；".join(h["hazard"][:50] for h in hazards[:3]))
    if in_progress:
        lines.append(f"- 未收口：{len(in_progress)} 条")
        for e in in_progress[:4]:
            lines.append(f"  · #{e.get('seq') or '-'} {e['ts']} [{e['agent']}] {e['state'] or '未标注'}"
                         f" → {e['next'][:70] or '无断点'}")
    else:
        lines.append("- 未收口：无")
    if claims["live"]:
        lines.append(f"- 占用：{len(claims['live'])} 条")
        for c in claims["live"][:4]:
            lines.append(f"  · {c['agent']} → {', '.join(c['files'])[:70]}（至 {c['expires_at']}）")
    else:
        lines.append("- 占用：无")
    src = []
    if onboard.get("handover_docs"):
        h = onboard["handover_docs"][0]
        src.append(f"交接文档 {Path(h['path']).name}（{h['mtime']}）")
    if onboard.get("project_md"):
        src.append("project.md")
    if onboard.get("readme"):
        src.append("README.md")
    lines.append("- 主源：" + ("；".join(src) if src else "仅 DEVLOG（无交接文档/README/project.md）"))
    if claims["conflicts"]:
        nxt = "先解决占用冲突（同一文件两个 agent 在改），再动代码"
    elif in_progress:
        nxt = "先确认未收口条目是否仍需处理，再按断点推进"
    elif claims["live"]:
        nxt = "避开他人占用文件，按断点推进"
    else:
        nxt = "无阻塞，按断点 next 继续"
    lines.append(f"- 建议：{nxt}")
    text = "\n".join(lines)
    return text if len(text) <= 900 else text[:880] + "\n…（已截断，跑 check --tail 3 看原文）"


def _agents_snippet(project_dir):
    """v1.7：吸收 AGENTS.md 跨工具标准——把接手协议写成一段可粘贴文本。
    作用：分发不靠广播（广播没人签收），靠每个 agent 必读的 AGENTS.md 入口。"""
    d = str(Path(project_dir).resolve()).replace("\\", "/")
    return f"""## 接手 / 协作协议（DEVLOG）—— 粘进本项目 AGENTS.md 即可跨工具生效

本项目用 `DEVLOG.md` 做多智能体协作黑板（追加式，只许追加不许改写）。

**动手前（必做）**
1. `python "{TOOL_PATH}" check --dir "{d}" --onboard --brief` —— 拿断点/未收口/占用/主源（exit 2=还没建档，先 init）
2. 要改别人可能也在改的文件：`python "{TOOL_PATH}" claim --dir "{d}" --agent <你的名> --files "要改的文件" --purpose "做什么"`
3. 查历史：`python "{TOOL_PATH}" query --dir "{d}" --agent <名> --since 7d --grep <关键词>`

**完工后（必做）**
4. `python "{TOOL_PATH}" append --dir "{d}" --agent <你的名> --action "做了什么" --files "改动文件" --notes "复用/注意" --next "下一步" --state GO --evidence "证据文件"`
5. `python "{TOOL_PATH}" release --dir "{d}" --agent <你的名>`
6. 改了可复用的能力：同步 README 能力清单 + 走治理串行（governance_check → 能力广播 → 台账）

**铁律**：引用用 `#N` 序号或时间戳（别写"最后一条"）；密钥/私钥绝不入日志；state 取值 GO/BLOCKED/WIP/HOLD。
"""


def devlog_check(project_dir, tail=None, as_json=False, full=False, onboard=False,
                 brief=False, agents_snippet=False, rebuild=False, milestones=False,
                 state_map=False, ready_detail=False):
    """验收门禁：目录在 + 文件在 + 表头协议在 + 每条都可解析 + 无续行/垃圾行。exit 0 = 通过。
    退出码：0 PASS / 1 FAIL（损坏）/ 2 NOT_INITIALIZED（未建档，先 init）。
    v1.7 增量：--brief 交接摘要 / --agents-snippet 粘进 AGENTS.md / --rebuild-index 重建 JSONL。"""
    d = Path(project_dir)
    if not d.is_dir():
        return _emit({"status": "FAIL", "reason": "项目目录不存在",
                      "path": str(d)}, as_json, EXIT_FAIL,
                     f"FAIL: 项目目录不存在或不是目录：{d}")
    p = devlog_path(project_dir)
    if not p.exists():
        return _emit({"status": "NOT_INITIALIZED", "path": str(p)}, as_json, EXIT_NOT_INIT,
                     f"NOT_INITIALIZED: {p} 不存在（先跑 init 建档）")
    if p.stat().st_size == 0:
        return _emit({"status": "NOT_INITIALIZED", "path": str(p)}, as_json, EXIT_NOT_INIT,
                     f"NOT_INITIALIZED: {p} 是 0 字节空文件（先跑 init 建档，append 会拒绝写入）")

    warns = []
    if rebuild:
        ok_rb, msg_rb = rebuild_index(project_dir)
        if not ok_rb:
            # 重建失败就地返回：否则后面的格式门禁会先 FAIL，把 REFUSED 的真因吞掉
            return _emit({"status": "FAIL", "path": str(p), "reason": msg_rb}, as_json, EXIT_FAIL, msg_rb)
        warns.append(msg_rb)

    text, err = _read_text(p)
    if text is None:
        return _emit({"status": "FAIL", "path": str(p), "reason": err}, as_json, EXIT_FAIL,
                     f"FAIL: {p} {err}")
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    if not first.startswith(HEADER_MARK):
        return _emit({"status": "FAIL", "path": str(p), "reason": "缺表头协议"}, as_json,
                     EXIT_FAIL, f"FAIL: {p} 首行不是 '{HEADER_MARK}' 表头（疑似非本工具生成）")

    entries, malformed, orphans, err = _collect(p)
    if err:
        return _emit({"status": "FAIL", "path": str(p), "reason": err}, as_json, EXIT_FAIL, f"FAIL: {err}")
    # 先报格式问题再报"没有条目"：否则一个手工写的坏条目只会得到"无任何条目"这种误导性结论
    if malformed or orphans:
        detail = []
        for ln in malformed[:3]:
            detail.append(f"  坏条目: {ln[:180]}")
        for ln in orphans[:3]:
            detail.append(f"  续行/垃圾行(无条目三段式): {ln[:180]}")
        return _emit({"status": "FAIL", "path": str(p), "entries": len(entries),
                      "malformed": malformed[:5], "orphans": orphans[:5],
                      "reason": f"格式不合规条目 {len(malformed)} 条 / 续行垃圾行 {len(orphans)} 行"},
                     as_json, EXIT_FAIL,
                     f"FAIL: {p} 有 {len(malformed)} 条不合格式、{len(orphans)} 行续行/垃圾行"
                     f"（已解析出 {len(entries)} 条合规条目；多为换行注入或手工编辑所致）\n"
                     + "\n".join(detail))
    if not entries:
        return _emit({"status": "FAIL", "path": str(p), "reason": "无任何日志条目"}, as_json,
                     EXIT_FAIL, f"FAIL: {p} 无任何日志条目（完工必 append）")

    last = entries[-1]
    state_v = last["state"] or "未标注"
    next_v, next_idx = "", None
    for i in range(len(entries) - 1, -1, -1):
        if entries[i]["next"].strip():
            next_v, next_idx = entries[i]["next"].strip()[:200], i
            break
    if not next_v:
        next_v = "未标注（建议 append --next 补齐断点）"

    last_intent = (last.get("intent") or "").strip()
    last_hazard = (last.get("hazard") or "").strip()
    hazards = [e for e in entries[-IN_PROGRESS_WINDOW:] if (e.get("hazard") or "").strip()]

    # 非 GO 状态不能被后来的流水条目顶掉，两条线索取并集：
    # ①近 N 条里的非 GO（项目级，防"越写越多人以为没事"）
    # ②每个 agent 各自最新一条是非 GO（人级，防阻塞条目滑出窗口后被遗忘）
    # 未显式标注 state 的条目数：按"待人工确认"口径计数，不再被'进行中'静默当 GO（v1.9）
    unmarked = sum(1 for e in entries if not e["state"])
    window_ng = [e for e in entries[-IN_PROGRESS_WINDOW:] if e["state"].upper() not in OK_STATES]
    latest_by_agent = {}
    for e in entries:
        latest_by_agent[e["agent"]] = e
    agent_ng = [e for e in latest_by_agent.values() if e["state"].upper() not in OK_STATES]
    seen, in_progress = set(), []
    for e in window_ng + agent_ng:
        key = (e["ts"], e["agent"], e["raw"])
        if key in seen:
            continue
        seen.add(key)
        in_progress.append(e)

    # v1.9：索引一致性（markdown 是源，索引可重建；不一致必须说出来而不是假装没看见）
    idx_state = "absent"
    idx = load_index(project_dir)
    if isinstance(idx, tuple):
        idx_state = "corrupt"
        warns.append(f"WARN: DEVLOG.jsonl 索引损坏（{idx[1]}），跑 check --rebuild-index 重建")
    elif isinstance(idx, list):
        idx_state = "ok"
        if len(idx) != len(entries):
            idx_state = "drift"
            warns.append(f"WARN: 索引 {len(idx)} 条 vs 日志 {len(entries)} 条不一致"
                         "（可能：手工编辑日志/旧版工具写入/append 索引写失败——若非手工请查写入方），跑 check --rebuild-index 重建")

    # v1.9：占用（同一文件两个 agent 声明 → 冲突）
    claims = _claims_summary(project_dir)
    if claims["corrupt"]:
        warns.append("WARN: DEVLOG.claims.json 解析失败（占用登记损坏），claim 前先人工修或删除该文件")
    for a, b, fa, fb in claims["conflicts"][:3]:
        warns.append(f"WARN: 占用冲突 — {a} 与 {b} 同时声明 {fa} / {fb}（先 release 再动文件）")

    # v1.9：停摆告警（吸收 beads stale/decay：日志没人写 ≠ 项目没事）
    age = last.get("age")
    if age is not None and age > STALE_DAYS:
        warns.append(f"WARN: STALE — 最近条目在 {age} 天前（>{STALE_DAYS} 天），日志可能停摆；"
                     "接手前先确认项目是否还在推进")

    # v1.9：证据指针存在性（吸收 SpecStory：交接要能回到原始记录，不能只有一句摘要）
    missing_evidence = []
    for e in entries[-IN_PROGRESS_WINDOW:]:
        for ev in e.get("evidence", []):
            tgt = Path(ev) if os.path.isabs(ev) else (Path(project_dir) / ev)
            if not tgt.exists():
                missing_evidence.append((e.get("seq"), ev))
    for seq, ev in missing_evidence[:3]:
        warns.append(f"WARN: 证据文件不存在 #{seq or '-'} → {ev}（条目声称的证据已被删/路径写错）")

    # v1.11 吸收 sacp：声称 state=GO 但无 --evidence → 提示"可能未验证"（仅提示不 FAIL，避免误删文件就卡死门禁）
    go_no_evidence = [e for e in entries if e["state"].upper() == "GO" and not e.get("evidence")]

    # v1.19①序号撞号检测（实测 zcode01 #4×2 手写绕锁 → hash 链误报 #None 断链，root cause 显性化）
    _sc = {}
    for e in entries:
        s = e.get("seq")
        if s:
            _sc[s] = _sc.get(s, 0) + 1
    dup_seqs = sorted([s for s, c in _sc.items() if c > 1],
                      key=lambda x: int(x) if str(x).isdigit() else 0)
    for s in dup_seqs[:3]:
        warns.append(f"WARN: 序号 #{s} 出现 {_sc[s]} 次（疑似绕过 append 手写条目——撞号会破坏 hash 链与 #N 引用，请核对补序）")

    # v1.19②hash 合法性校验（实测手写假 hash e2e3qoder0k1 / 6c3a3soplaw01 非 hex16，_verify_chain 只能笼统报断链）
    bad_hash = [(e.get("seq"), e["h"]) for e in entries
                if (e.get("h") or "") and not re.fullmatch(r"[0-9a-f]{16}", e["h"])
                and e["h"] != "auto"]  # v2.2.4 P2: hooks 自动条目 h:auto 是设计内，不算伪造
    for s, h in bad_hash[:3]:
        warns.append(f"WARN: 非法 hash #{s} → h:{h}（不是 16 位十六进制，疑似手写伪造；该条不可信，请用 append 重发或 [勘误]）")

    # v1.19⑦署名归一提示（实测 teleagent/TeleAgent(星辰)/星辰 同实体三写法，query --agent 漏检）
    _bn = {}
    for e in entries:
        b = re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", (e["agent"] or "").lower())
        if b:
            _bn.setdefault(b, set()).add(e["agent"])
    _bl = sorted(_bn)
    _groups = []
    for i, a in enumerate(_bl):
        for b in _bl[i + 1:]:
            if a and b and (a in b or b in a):
                _groups.append(sorted(_bn[a] | _bn[b]))
    _seen_g = []
    for g in _groups:
        gs = set(g)
        if not any(gs <= set(x) for x in _seen_g):
            _seen_g.append(g)
    for g in _seen_g[:2]:
        warns.append(f"WARN: 疑似同一实体多署名 {g}（query --agent 会漏检，建议统一用登记表名）")

    # v1.15 吸收 multi-agent 冲突检测（alexsglife 协作 gate / gitorange 冲突溯源）：近窗内 ≥2 个 agent 改同一文件 → 提示
    # claim 锁防"同时占用"，此检测防"先后都动了同一文件"（物理锁管不住跨条目碰撞）
    _fc = {}
    for e in entries[-IN_PROGRESS_WINDOW:]:
        for f in _split_list(e.get("files")):
            if f and f != "-":
                _fc.setdefault(f, set()).add(e["agent"])
    file_conflicts = {f: sorted(ags) for f, ags in _fc.items() if len(ags) >= 2}

    # v1.13 吸收 chap：override 信封（人改 agent 产出）必须 diff+rationale 齐全，且指向存在的 #N
    overrides = [e for e in entries if e.get("override")]
    bad_override = [e for e in overrides if not e.get("diff") or not e.get("rationale")]
    seqs = {e.get("seq") for e in entries}
    dangling_override = [e for e in overrides if e.get("override")
                         and e["override"].isdigit() and int(e["override"]) not in seqs]
    for e in bad_override[:3]:
        warns.append(f"WARN: override #{e.get('seq') or '-'} 缺 diff/rationale（无法审计改了什么、为什么改）")
    for e in dangling_override[:3]:
        warns.append(f"WARN: override #{e.get('seq') or '-'} 指向的 #{e['override']} 不存在（引用已漂移）")

    # v1.14：hash 链（chap）、签收（OpenMOSS 游标 / LBT-AI lease）、依赖感知可开工清单（task-master/beads）
    signed, broken, unsigned = _verify_chain(entries)
    if broken:
        warns.append(f"WARN: hash 链断裂 {len(broken)} 处（{', '.join('#' + str(x) for x in broken[:5])}）："
                     "中间条目被改过或手工插入，只增不改的承诺已失效，请复核原文")
    if unsigned:
        warns.append(f"WARN: {len(unsigned)} 条无签名条目处于已签名段之后（{', '.join('#' + str(x) for x in unsigned[:5])}）："
                     "hash 链对这些条目不可验证，信任边界已降级，请复核来源")
    ready_list, blocked_list = _ready(entries)
    # v1.15：防循环交接检测（吸收 Swarm/AutoGen 的"显式终止条件"，防任务在 agent 间来回晃）
    _seq_ix = {e.get("seq"): e for e in entries if e.get("seq")}
    RING_LIMIT = 6
    ring_has_ring = False
    ring_over_limit = False
    ring_max_depth = 0
    ring_ring_entries = []
    ring_long_chains = []
    for e in entries:
        chain, cur, depth = [], e, 0
        while cur and str(cur.get("parent")).isdigit():
            pid = int(cur["parent"])
            if pid not in _seq_ix:
                break
            if pid in chain:
                warns.append(f"WARN: 条目 #{e.get('seq')} 的 parent 链成环（#{pid} 重复），交接链断裂，请核对")
                ring_has_ring = True
                if e.get("seq") not in ring_ring_entries:
                    ring_ring_entries.append(e.get("seq"))
                break
            chain.append(pid)
            cur = _seq_ix[pid]
            depth += 1
            if depth > ring_max_depth:
                ring_max_depth = depth
            if depth > RING_LIMIT:
                warns.append(f"WARN: 条目 #{e.get('seq')} 的 parent 链超 {RING_LIMIT} 跳（{depth}），"
                             "疑似无限交接循环，建议显式收口")
                ring_over_limit = True
                ring_long_chains.append({"seq": e.get("seq"), "depth": depth})
                break
    # v1.15：决策层汇总（吸收 ADR-lite / Kadence：已定决策 + 取代链，与"动作流"互补）
    decisions_all = [e for e in entries if (e.get("decision") or "").strip()]
    acks = load_acks(project_dir)
    seqs_all = [e.get("seq") for e in entries if e.get("seq")]
    total_seq = len(seqs_all)
    acked_n = len([s for s in seqs_all if str(s) in acks["acked"]])
    last_acked = max([int(k) for k in acks["acked"] if str(k).lstrip("-").isdigit()], default=None)

    # v1.15 吸收 getzep/graphiti bi-temporal：被后续 supersedes:#N 推翻的条目，渲染处标注"已被推翻"，
    # 防止读者把旧错误声称当真值（失效不删除，指针盖过——Graphiti invalid_at 的文件日志版）
    superseded_by = _superseded_map(entries)

    def _mark(e, text):
        sq = e.get("seq")
        if sq in superseded_by:
            return text + ("  ←【已被 #%s 推翻，以新条目为准】" % superseded_by[sq])
        return text

    payload = {
        "status": "PASS", "path": str(p), "entries": len(entries),
        "last_ts": last["ts"], "state": last["state"] or "", "next": next_v,
        "next_from_entry": None if next_idx is None else next_idx + 1,
        "unmarked_state": unmarked,
        "in_progress": [{"ts": e["ts"], "agent": e["agent"], "state": e["state"],
                         "next": e["next"], "action": e["action"][:120]} for e in in_progress],
        "agents_latest": [{"agent": a, "ts": e["ts"], "state": e["state"] or "未标注",
                           "next": e["next"][:120]} for a, e in sorted(latest_by_agent.items())],
        "onboard": _onboard(project_dir) if onboard else None,
        "tail": [_mark(e, e["raw"]) for e in (entries[-tail:] if tail else [])],
        "superseded": {str(k): v for k, v in sorted(superseded_by.items())},
        "last_intent": last_intent, "last_hazard": last_hazard,
        "hazards": [{"ts": e["ts"], "agent": e["agent"], "seq": e.get("seq"),
                     "hazard": e["hazard"]} for e in hazards],
        "index": {"state": idx_state, "path": str(index_path(project_dir))},
        "claims": {"count": len(claims["live"]), "live": claims["live"],
                   "conflicts": claims["conflicts"]},
        "warns": warns, "stale_days": age, "missing_evidence": missing_evidence,
        "go_no_evidence": [{"ts": e["ts"], "agent": e["agent"], "seq": e.get("seq"),
                            "action": e["action"][:80]} for e in go_no_evidence],
        "overrides": {"count": len(overrides), "missing_envelope": len(bad_override),
                      "dangling": len(dangling_override)},
        "file_conflicts": file_conflicts,
        "dup_seqs": dup_seqs, "bad_hash": bad_hash,
        "chain": {"signed": signed, "broken": broken, "unsigned": unsigned},
        "acks": {"acked": acked_n, "total_with_seq": total_seq,
                 "last_acked": last_acked, "latest_seq": (last.get("seq") if last else None)},
        "ready": {"ready": [{"seq": e.get("seq"), "agent": e["agent"], "action": e["action"][:80],
                             "next": e["next"][:80]} for e in ready_list],
                  "blocked": [{"seq": e.get("seq"), "agent": e["agent"], "action": e["action"][:80],
                               "why": why} for e, why in blocked_list]},
        "a2a": _a2a_summary(entries),
        "decisions": [{"seq": e.get("seq"), "agent": e["agent"],
                       "decision": e["decision"][:160], "supersedes": e.get("supersedes") or ""}
                      for e in decisions_all],
        # v1.17：防循环交接的结构化信号（文本 WARN 之外，给机器消费的 ring_risk）
        "ring_risk": {
            "has_ring": ring_has_ring,
            "over_limit": ring_over_limit,
            "max_depth": ring_max_depth,
            "ring_entries": ring_ring_entries,
            "long_chains": ring_long_chains,
            "risk_level": "critical" if ring_has_ring else ("warn" if ring_over_limit else "none"),
        },
    }

    if milestones:
        ms = _milestones(entries)
        payload["milestones"] = ms
        out = [f"# 里程碑草稿 · {Path(project_dir).name}",
               "> 工具只给骨架：压缩是判断题，请复核后自己 append（工具不改日志，回滚成本=0）"]
        for m in ms:
            out.append(f"- {m['from']} → {m['to']}｜{m['entries']} 条｜{m['done']} 条 GO"
                       f"｜agent: {', '.join(m['agents'])}")
            if m["hazards"]:
                out.append("  雷区：" + "；".join(h[:60] for h in m["hazards"]))
            out.append(f"  断点：{m['last_next'] or '无'}")
        return _emit(payload, as_json, EXIT_OK, "\n".join(out))
    if agents_snippet:
        return _emit(payload, as_json, EXIT_OK, _agents_snippet(project_dir))
    if brief:
        return _emit(payload, as_json, EXIT_OK,
                     _brief(project_dir, entries, last, state_v, next_v, in_progress, claims,
                            _onboard(project_dir), hazards))

    lines = [f"PASS: {p} | 条目数 {len(entries)} | 最近 {last['ts']}"]
    nxt_note = "" if next_idx is None or next_idx == len(entries) - 1 else \
        f"（引自条目#{next_idx + 1}，其后 {len(entries) - 1 - next_idx} 条未标断点）"
    lines.append(f"断点: state={state_v} | next={next_v}{nxt_note}")
    if last_intent:
        lines.append(f"意图(intent): {last_intent[:200]}")
    if last_hazard:
        lines.append(f"⚠ 雷区(hazard): {last_hazard[:200]}")
    if hazards:
        lines.append(f"⚠ 近 {IN_PROGRESS_WINDOW} 条内标注 {len(hazards)} 处雷区：")
        for e in hazards:
            seqtag = f"#{e.get('seq')} " if e.get('seq') else ""
            lines.append(f"  - {e['ts']} [{e['agent']}] {seqtag}{e['hazard'][:120]}")
    if unmarked:
        lines.append(f"未标注 state: {unmarked} 条（未显式标 GO/BLOCKED/WIP，请人工确认是否收口；不计入'进行中'）")
    if go_no_evidence:
        lines.append(f"GO 但无证据: {len(go_no_evidence)} 条（claim=GO 却未附 --evidence，吸收 sacp 视为可能未验证；如刚验证请补证据链）")
        lines.append("  补法：append 追一条补证条目（--parent #N --state GO --evidence <改动文件/测试输出>）；纯文档改动直接把改动文件当 evidence 即可")
    if overrides:
        lines.append(f"override 信封: {len(overrides)} 条（人改 agent 产出，含 diff+rationale；"
                     f"缺信封 {len(bad_override)} / 悬空 {len(dangling_override)}）")
    if file_conflicts:
        fc_s = "；".join(f"{f}({','.join(ags)})" for f, ags in list(file_conflicts.items())[:5])
        lines.append(f"⚠ 文件冲突: {len(file_conflicts)} 个文件被多个 agent 改动（{fc_s}，近 {IN_PROGRESS_WINDOW} 条内；请人工复核合入顺序）")
    if dup_seqs:
        lines.append(f"序号撞号: {len(dup_seqs)} 个（{','.join('#' + str(s) for s in dup_seqs[:5])}）——手写条目绕过了工具的锁与 hash，请改走 append")
    if bad_hash:
        lines.append(f"非法 hash: {len(bad_hash)} 条（{','.join('#' + str(s) for s, _ in bad_hash[:5])}）——非 16 位 hex，疑似手写伪造，链验证对该条无效")
    if signed:
        lines.append(f"链: {signed} 条已签名" + ("，断链 0 处（只增不改可验证）" if not broken else f"，⚠ 断链 {len(broken)} 处：{', '.join('#' + str(x) for x in broken[:5])}") + (f"；⚠ {len(unsigned)} 条无签名（已降级为不可验证）" if unsigned else ""))
    lines.append(f"签收: {acked_n}/{total_seq} 条" + (
        f"；末条 #{payload['acks']['latest_seq']} 尚未签收（分发≠送达，接手后请跑：ack --dir {p.parent} --agent <你的名> --seq {payload['acks']['latest_seq']}）"
        if payload["acks"]["latest_seq"] and not payload["acks"]["latest_seq"] == last_acked else ""))
    lines.append(f"可开工: {len(ready_list)} 条 / 阻塞: {len(blocked_list)} 条"
                 + ("（--ready 看清单）" if not ready_detail else ""))
    if ready_detail:
        for e, why in blocked_list:
            lines.append(f"  ⛔ #{e.get('seq') or '-'} {e['agent']}：{e['action'][:60]}｜{why}")
        for e in ready_list:
            lines.append(f"  ▶ #{e.get('seq') or '-'} {e['agent']}：{e['action'][:60]}"
                         + (f"｜断点 {e['next'][:40]}" if e.get('next') else ""))
    if state_map:
        a2a = payload["a2a"]
        lines.append("state → A2A 映射（别的框架/席位读本日志时按这张表互译，v1.13 机读落地）：")
        for k, v in a2a["mapping"].items():
            lines.append(f"  {k} → {v}")
        lines.append("  本日志分布：" + "、".join(f"{k}:{v}" for k, v in sorted(a2a["counts"].items()))
                     + f"｜最后一条 = {a2a['last']}")
    if in_progress:
        lines.append(f"进行中: {len(in_progress)} 条未收口"
                     f"（近 {IN_PROGRESS_WINDOW} 条内非 GO + 各 agent 最新一条非 GO；流水条目顶不掉）")
        for e in in_progress:
            src = "近窗" if e in window_ng else "agent最新"
            lines.append(f"  - [{src}] {e['ts']} [{e['agent']}] state={e['state'] or '未标注'}"
                         f" | next={e['next'][:120] or '未标注'}")
    else:
        lines.append(f"进行中: 近 {IN_PROGRESS_WINDOW} 条内及各 agent 最新一条均为 GO")
    if onboard:
        ob = payload["onboard"]
        lines.append("主源清单（接手第2步不用手工找）：")
        lines.append("  DEVLOG.md      " + ((f"{ob['devlog']['size']}B  {ob['devlog']['mtime']}") if ob["devlog"] else "无"))
        for key, label in (("readme", "README.md"), ("project_md", "project.md")):
            lines.append(f"  {label:<14} " + ((f"{ob[key]['size']}B  {ob[key]['mtime']}") if ob[key] else "无"))
        if ob["handover_docs"]:
            for hd in ob["handover_docs"]:
                lines.append(f"  交接文档       {hd['size']}B  {hd['mtime']}  {Path(hd['path']).name}")
        else:
            lines.append("  交接文档       无（主源以 DEVLOG / project.md 为准）")
        lines.append("  冲突判定：带【已验证】的较新实测 > 旧声称（一手实查优先）")
    if claims["live"]:
        lines.append(f"占用: {len(claims['live'])} 条（claim 后 TTL 到期自动失效，完工请 release）")
        for c in claims["live"]:
            lines.append(f"  - {c['agent']} → {', '.join(c['files'])[:100]}（至 {c['expires_at']}）")
    if idx_state != "absent":
        lines.append(f"索引: DEVLOG.jsonl = {idx_state}")
    for w in warns:
        lines.append(w)
    if tail:
        _sb = _superseded_map(entries)
        for e in entries[-tail:]:
            lines.append(_format_entry_line(e, full, _sb))
    return _emit(payload, as_json, EXIT_OK, "\n".join(lines))


def _emit(payload, as_json, code, text):
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif text:
        print(text)
    return code


# ---------------------------------------------------------------- query

def parse_since(s):
    """支持 3d / 24h / 90m 或 YYYY-MM-DD[ HH:MM]；解析失败返回 None。"""
    s = (s or "").strip()
    m = re.fullmatch(r"([0-9]+)([dhm])", s, re.I)
    if m:
        n, unit = int(m.group(1)), m.group(2).lower()
        delta = {"d": timedelta(days=n), "h": timedelta(hours=n), "m": timedelta(minutes=n)}[unit]
        return datetime.now() - delta
    for fmt in (TS_FMT, "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def devlog_query(project_dir, agent=None, state=None, since=None, grep=None,
                 limit=None, as_json=False, full=False):
    p = devlog_path(project_dir)
    if not p.exists() or p.stat().st_size == 0:
        return _emit({"status": "NOT_INITIALIZED", "path": str(p)}, as_json, EXIT_NOT_INIT,
                     f"NOT_INITIALIZED: {p} 不存在或为空（先跑 init）")
    entries, malformed, orphans, err = _collect(p)
    if err:
        return _emit({"status": "FAIL", "reason": err}, as_json, EXIT_FAIL, f"FAIL: {err}")
    cutoff = None
    if since:
        cutoff = parse_since(since)
        if cutoff is None:
            return _emit({"status": "FAIL", "reason": f"--since 无法解析: {since}"}, as_json,
                         EXIT_FAIL, f"FAIL: --since '{since}' 无法解析（支持 3d/24h/90m 或 2026-11-01）")
    hits = []
    for e in entries:
        if agent and agent.strip().lower() not in e["agent"].lower():
            continue
        if state and e["state"].upper() != state.strip().upper():
            continue
        if cutoff:
            try:
                if datetime.strptime(e["ts"], TS_FMT) < cutoff:
                    continue
            except ValueError:
                continue
        if grep and grep.strip().lower() not in e["raw"].lower():
            continue
        hits.append(e)
    total = len(hits)
    if limit:
        hits = hits[-limit:]
    lines = [f"命中 {total} 条 / 全量 {len(entries)} 条"
             + (f"（未合格式 {len(malformed)} 条、续行 {len(orphans)} 行未参与检索）" if malformed or orphans else "")]
    _sb = _superseded_map(entries)
    for e in hits:
        lines.append(_format_entry_line(e, full, _sb))
    return _emit({"status": "OK", "path": str(p), "total": len(entries), "matched": total,
                  "malformed": len(malformed), "orphans": len(orphans),
                  "entries": [{"ts": e["ts"], "agent": e["agent"], "state": e["state"],
                               "next": e["next"], "seq": e.get("seq"), "intent": e.get("intent"),
                               "hazard": e.get("hazard"), "severity": e.get("severity", ""),
                               "parent": e.get("parent"), "decision": e.get("decision", ""),
                               "supersedes": e.get("supersedes", ""), "accept": e.get("accept", ""),
                               "contingency": e.get("contingency", ""),
                               "raw": e["raw"]} for e in hits]},
                 as_json, EXIT_OK, "\n".join(lines))


# ---------------------------------------------------------------- v1.10 交接胶囊（吸收 Agent Comms Context Capsule / AHP handoff.start）

def devlog_capsule(project_dir, as_json=False, decision_only=False):
    """一键输出"交接胶囊"：把最后一条 + 近窗雷区 + 未收口聚合成一个可直接粘给
    incoming agent 的 markdown 块，对方拿到即能续，不必翻全程历史。
    吸收自 Agent Comms 的 Context Capsule（任务路线图 + 试错决策 + diff 干净 patch
    + 省 token 简报）与 AHP 的 handoff.start。exit 0=OK 2=未建档 1=无条目/损坏。"""
    p = devlog_path(project_dir)
    if not p.exists() or p.stat().st_size == 0:
        return _emit({"status": "NOT_INITIALIZED", "path": str(p)}, as_json, EXIT_NOT_INIT,
                     f"NOT_INITIALIZED: {p} 不存在或为空（先跑 init）")
    entries, malformed, orphans, err = _collect(p)
    if err:
        return _emit({"status": "FAIL", "reason": err}, as_json, EXIT_FAIL, f"FAIL: {err}")
    if not entries:
        return _emit({"status": "FAIL", "reason": "无日志条目"}, as_json, EXIT_FAIL,
                     "FAIL: 无日志条目，无法生成胶囊（先 append 再交接）")

    last = entries[-1]
    hazards = [e for e in entries[-IN_PROGRESS_WINDOW:] if (e.get("hazard") or "").strip()]
    unmarked = sum(1 for e in entries if not e["state"])
    window_ng = [e for e in entries[-IN_PROGRESS_WINDOW:] if e["state"].upper() not in OK_STATES]
    latest_by_agent = {}
    for e in entries:
        latest_by_agent[e["agent"]] = e
    agent_ng = [e for e in latest_by_agent.values() if e["state"].upper() not in OK_STATES]
    seen, in_progress = set(), []
    for e in window_ng + agent_ng:
        key = (e["ts"], e["agent"], e["raw"])
        if key in seen:
            continue
        seen.add(key)
        in_progress.append(e)

    name = Path(project_dir).name
    now = datetime.now().strftime(TS_FMT)
    seqtag = f"#{last.get('seq')} " if last.get("seq") else ""
    road_state = last["state"] or "未标注"
    road_next = last.get("next") or "未标注"
    files = last["files"] if last["files"] != "-" else "（无）"
    # 当前 diff 指针指向"日志里最新的那条 commit"（即代码当前状态），
    # 而不是最后一条有没有写 commit——中途某条带 commit、后续条不带时也要能找到。
    last_commit = ""
    for e in reversed(entries):
        if e.get("commit"):
            last_commit = e["commit"]
            break
    commit_s = f" | commit: {last_commit}（git show 复核）" if last_commit else ""
    sev_rank = {"P0": 0, "P1": 1, "P2": 2, "": 3}
    hazards_sorted = sorted(hazards, key=lambda e: sev_rank.get((e.get("severity") or ""), 3))
    hazard_lines = "\n".join(
        f"- {e['ts']} [{e['agent']}] {('#'+str(e['seq'])+' ') if e.get('seq') else ''}{e['hazard']}"
        for e in hazards_sorted) or "（近窗无雷区）"
    # 决策层（吸收 ADR-lite / Kadence：已定决策 + 取代链，与"动作流"互补）
    decisions = [e for e in entries if (e.get("decision") or "").strip()]
    decisions_lines = "\n".join(
        f"- #{e.get('seq')} [{e['agent']}] {e['decision']}"
        f"{(' （已取代 #' + str(e['supersedes']) + '）') if e.get('supersedes') else ''}"
        for e in decisions) or "无"
    accept_s = (last.get("accept") or
                next((e.get("accept") for e in reversed(entries) if e.get("accept")), "") or "无")
    contingency_s = (last.get("contingency") or
                     next((e.get("contingency") for e in reversed(entries) if e.get("contingency")), "")
                     or "无")
    if decision_only:
        # v1.17：决策层专用视图——只聚焦"为什么这么选/怎么算好"（decision + 取代链 + 验收 + 应急 + intent），
        # 砍掉路线图/雷区/未收口等"状态类"噪音，接手者只想看选型判断时用。
        block = (
            f"## 决策层视图 · {name}（生成于 {now}）\n\n"
            f"**已定决策（decision）**：\n{decisions_lines}\n\n"
            f"**验收标准（accept）**：{accept_s}\n\n"
            f"**应急预案（contingency）**：{contingency_s}\n\n"
            f"**计划未验证（intent）**：{last.get('intent') or '无'}\n"
        )
    else:
        block = (
            f"## 交接胶囊 · {name}（生成于 {now}）\n\n"
            f"**① 任务路线图**（state={road_state} · next={road_next}）\n"
            f"- 最近动作：{seqtag}{last['action']}\n"
            f"- 改动文件：{files}{commit_s}\n\n"
            f"**② 决策 / 试错**（避免重蹈覆辙）\n"
            f"- 已定决策（decision）：\n{decisions_lines}\n"
            f"- 验收标准（accept）：{accept_s}\n"
            f"- 应急预案（contingency）：{contingency_s}\n"
            f"- intent（计划未验证）：{last.get('intent') or '无'}\n"
            f"- notes（复用/注意）：{last['notes'] or '无'}\n\n"
            f"**③ 当前 diff 指针**：改动见上述文件{commit_s or '（无 commit，按文件人工 git diff）'}\n\n"
            f"**④ ⚠ 雷区（近窗 {len(hazards)} 条，按严重度 P0>P1>P2 排序）**：\n{hazard_lines}\n\n"
            f"**未收口**：{len(in_progress)} 条（未标注 state: {unmarked} 条，请人工确认是否仍需处理）\n"
        )
    payload = {"status": "OK", "capsule": block, "last_seq": last.get("seq"),
               "hazards": len(hazards), "in_progress": len(in_progress),
               "decisions": len(decisions),
               "accept": accept_s if accept_s != "无" else "",
               "contingency": contingency_s if contingency_s != "无" else "",
               "unmarked_state": unmarked, "decision_only": decision_only}
    return _emit(payload, as_json, EXIT_OK, block)


# ---------------------------------------------------------------- v1.12 增量（把"只写在文档里"的四条协议代码化）

A2A_STATE_MAP = {"GO": "COMPLETED", "WIP": "WORKING", "BLOCKED": "INPUT_REQUIRED",
                 "HOLD": "WORKING", "": "UNKNOWN"}
_INTERACTIVE_HINT = re.compile(r"(等用户|等阿进|点头|确认|批准|选择|拍板|回复|answer|approve)", re.I)
_SECRET_PAT = [
    (re.compile(r"sk-[A-Za-z0-9]{16,}"), "OpenAI/DeepSeek 风格 Key(sk-…)"),
    (re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"), "GitHub token(ghp_/github_pat_)"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS AccessKey(AKIA…)"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "私钥块(PEM)"),
    (re.compile(r"Bearer\s+eyJ[A-Za-z0-9._\-]{10,}", re.I), "JWT Bearer token"),
    (re.compile(r"(password|passwd|secret|api_key|apikey)\s*[:=]\s*[^\s|]{8,}", re.I), "疑似口令/密钥赋值"),
]


def _secret_scan(*fields):
    """写入前密钥模式过滤（吸收 mem0 的"写入前拦截"）：DEVLOG 会被所有接手 agent 读到。"""
    hits = []
    for f in fields:
        s = str(f or "")
        for pat, label in _SECRET_PAT:
            if pat.search(s):
                hits.append(label)
                break
    return sorted(set(hits))


def _a2a_of(entry):
    """条目 state → A2A 任务状态（把 BRICK 里的映射表变成机读实现）。
    BLOCKED 分两种语义：等用户点头/答案 = INPUT_REQUIRED（回人机环），等外部资源 = FAILED。"""
    if str(entry.get("action", "")).startswith("[勘误]"):
        return "CANCELED"
    st = (entry.get("state") or "").strip().upper()
    # v1.13：条目自己声明过的 blocked-on 优先于关键词猜测（声明 > 推断）
    bo = (entry.get("blocked_on") or "").strip().lower()
    if bo == "user":
        return "INPUT_REQUIRED"
    if bo == "external":
        return "FAILED"
    if st == "BLOCKED":
        return "INPUT_REQUIRED" if _INTERACTIVE_HINT.search(entry.get("next") or "") else "FAILED"
    return A2A_STATE_MAP.get(st, "UNKNOWN")


def _a2a_summary(entries):
    counts = {}
    for e in entries:
        k = _a2a_of(e)
        counts[k] = counts.get(k, 0) + 1
    return {"last": _a2a_of(entries[-1]) if entries else None, "counts": counts,
            "mapping": {"GO": "COMPLETED", "WIP": "WORKING", "BLOCKED(等外部资源)": "FAILED",
                        "BLOCKED(等用户/答案)": "INPUT_REQUIRED", "[勘误]": "CANCELED",
                        "未标注": "UNKNOWN"}}


def _milestones(entries, gap_days=14):
    """按时间空档切段，聚合"里程碑摘要"骨架（吸收 Letta/mem0 定期压缩 + Cline progress.md）。
    只读：工具不改日志——压缩是判断题，草稿交给人/agent 复核后自己 append。"""
    if not entries:
        return []
    segs, cur = [], [entries[0]]
    for prev, e in zip(entries, entries[1:]):
        try:
            gap = (datetime.strptime(e["ts"], TS_FMT) - datetime.strptime(prev["ts"], TS_FMT)).days
        except (ValueError, TypeError):
            gap = 0
        if gap >= gap_days:
            segs.append(cur)
            cur = [e]
        else:
            cur.append(e)
    if cur:
        segs.append(cur)
    out = []
    for seg in segs:
        done = [e for e in seg if (e["state"] or "").upper() == "GO"]
        out.append({"from": seg[0]["ts"], "to": seg[-1]["ts"], "entries": len(seg),
                    "agents": sorted({e["agent"] for e in seg}), "done": len(done),
                    "hazards": [e["hazard"] for e in seg if e.get("hazard")][-3:],
                    "last_next": seg[-1]["next"][:120]})
    return out


def _spill_note(project_dir, body):
    """超长 notes 落文件、条目只留指针（吸收 agent-work-mem 的"超长必须落盘"）。"""
    import hashlib
    d = Path(project_dir) / "DEVLOG.notes"
    d.mkdir(exist_ok=True)
    name = (datetime.now().strftime("%Y%m%d_%H%M%S")
            + "_" + hashlib.sha1(body.encode("utf-8")).hexdigest()[:8] + ".md")
    path = d / name
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, path)
    return f"DEVLOG.notes/{name}"


_H_SUFFIX = re.compile(r" \| h:[0-9a-f]{6,40}$")


def _chain_hash(prev_h, content):
    """v1.14 吸收 chap 的 hash 链：h = sha1(上一条 h + 本条全文)，只增不改可验证。"""
    import hashlib
    return hashlib.sha1((prev_h + "\n" + content).encode("utf-8")).hexdigest()[:16]


def _verify_chain(entries):
    """校验 hash 链：返回 (带 h 的条数, 断链条目 seq 列表, 无签名条目 seq 列表)。
    v2.2.4: h:auto（hooks 自动条目）是设计内无签名——跳过不计断链也不计入 unsigned。"""
    prev, bad, signed, unsigned = "", [], 0, []
    for e in entries:
        h = (e.get("h") or "").strip()
        if h == "auto":
            continue  # hooks 条目：不参与链，不报错
        if h:
            signed += 1
            body = _H_SUFFIX.sub("", e["raw"])
            if _chain_hash(prev, body) != h:
                bad.append(e.get("seq"))
            prev = h
        else:
            if prev and e.get("raw"):
                unsigned.append(e.get("seq"))
    return signed, bad, unsigned

def _ready(entries):
    """依赖感知的"下一个可开工"（吸收 task-master/taskgraph-ai 的 first-unblocked + beads ready-work）：
    未 GO 的条目按 (agent, 首个文件) 取最新一条，前序 #N 未 GO 或显式受阻的归 blocked，其余归 ready。"""
    seqs = {e.get("seq"): e for e in entries if e.get("seq")}
    latest = {}
    for e in entries:
        if (e.get("action") or "").startswith("[勘误]"):
            continue
        st = (e.get("state") or "").strip().upper()
        if st in OK_STATES:
            continue
        key = (e.get("agent"), (e.get("files") or "").split(",")[0].strip().casefold())
        latest[key] = e
    ready, blocked = [], []
    for e in latest.values():
        par = (e.get("parent") or "").strip()
        if par.isdigit() and int(par) in seqs:
            if (seqs[int(par)].get("state") or "").strip().upper() not in OK_STATES:
                blocked.append((e, f"前序 #{par} 还没收口（{seqs[int(par)].get('state') or '未标注'}）"))
                continue
        if (e.get("state") or "").strip().upper() == "BLOCKED":
            why = {"user": "等人点头/答案", "external": "等外部资源"}.get(e.get("blocked_on") or "", "未声明原因")
            blocked.append((e, f"受阻（{why}）"))
            continue
        ready.append(e)
    return ready, blocked


def _acks_path(project_dir):
    return Path(project_dir) / "DEVLOG.acks.json"


def load_acks(project_dir):
    p = _acks_path(project_dir)
    if not p.exists():
        return {"schema": 1, "acked": {}}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data.get("acked"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"schema": 1, "acked": {}}


def do_ack(project_dir, agent, seq):
    """签收某条。v2.2.3 P0: ack 是 RMW，必须持锁。"""
    with _DevlogLock(project_dir):
        return _do_ack_locked(project_dir, agent, seq)


def _do_ack_locked(project_dir, agent, seq):
    p = devlog_path(project_dir)
    if not p.exists():
        return False, f"NOT_INITIALIZED: {p} 不存在，先跑 init"
    entries = _collect(p)[0]
    if not str(seq).strip().lstrip("#").isdigit():
        return False, f"REFUSED: --seq 需要 #N 或纯数字，收到 '{seq}'"
    n = int(str(seq).strip().lstrip("#"))
    if n not in {e.get("seq") for e in entries}:
        return False, f"REFUSED: #{n} 不存在（当前共 {len(entries)} 条，序号见 check --tail）"
    data = load_acks(project_dir)
    data["acked"][str(n)] = {"agent": clean(agent), "ts": datetime.now().strftime(TS_FMT)}
    tmp = _acks_path(project_dir).with_suffix(f".json.tmp.{os.getpid()}.{time.time_ns()}")  # v2.2.3 P0
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, _acks_path(project_dir))
    except OSError as e:
        return False, f"FAIL: 写签收记录失败：{e}"
    return True, f"OK: 已签收 #{n}（{len(data['acked'])} 条已签收）"


# ---------------------------------------------------------------- cli

def main():
    ap = argparse.ArgumentParser(description="DEVLOG 协作开发日志工具（init/append/check/query/claim/release）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("init", help="初始化 DEVLOG.md（已存在非空则拒绝）")
    p1.add_argument("--dir", required=True)
    p1.add_argument("--name", default=None)

    p2 = sub.add_parser("append", help="追加一条标准条目")
    p2.add_argument("--dir", required=True)
    p2.add_argument("--agent", required=True)
    p2.add_argument("--action", required=True)
    p2.add_argument("--files", default="-")
    p2.add_argument("--notes", default="")
    p2.add_argument("--next", dest="next_", default="", help="断点/下一步（强烈建议每次完工必填）")
    p2.add_argument("--state", default="", help="状态标记：GO/BLOCKED/WIP/HOLD")
    p2.add_argument("--commit", default="", help="git 仓库项目的对应 commit hash（auto=自动取当前 HEAD）")
    p2.add_argument("--intent", default="", help="计划但未验证的意图/待办（接手者可见，类似 AHP intent）")
    p2.add_argument("--hazard", default="", help="已知雷区/陷阱/捷径（接手者必看，类似 AHP landmine）")
    p2.add_argument("--parent", default="", help="本条目接手自哪条：#N 或纯数字（交接因果链）")
    p2.add_argument("--evidence", default="", help="证据文件/日志路径（逗号分隔），check 会校验存在性（v1.9）")
    p2.add_argument("--registry", default=None, help="智能体目录登记表路径（默认 99-META/凭证台账/）")
    p2.add_argument("--strict-agent", action="store_true", help="署名不在登记表时拒绝写入")
    p2.add_argument("--no-index", action="store_true", help="不写 DEVLOG.jsonl 索引（仅调试用，v1.7）")
    p2.add_argument("--allow-secret", action="store_true", dest="allow_secret",
                    help="放行疑似密钥内容（默认拒绝，v1.13；只用于脱敏示例）")
    p2.add_argument("--override", default="", help="本条是人改 agent 产出的 override #N（须同时给 --diff/--rationale，v1.13）")
    p2.add_argument("--diff", default="", help="override 改了什么（v1.13）")
    p2.add_argument("--rationale", default="", help="override 为什么改（v1.13）")
    p2.add_argument("--blocked-on", default="", dest="blocked_on",
                    help="显式声明卡在谁身上：user（等人点头/答案）/ external（等外部资源），v1.13")
    p2.add_argument("--decision", default="", help="已定决策/选型理由（ADR-lite，v1.15；接手者看'为什么这么选'）")
    p2.add_argument("--supersedes", default="", help="本条决策取代了哪条：#N 或纯数字（决策取代链，v1.15）")
    p2.add_argument("--accept", default="", help="验收标准：怎么算做完（v1.15，吸收 design-by-contract）")
    p2.add_argument("--session", default="", help="操作所在线程 ID：ses_*/chat_id/sid/conversation_id（交接身份五要素，v1.19；名只辅助、ID 才是锚）")
    p2.add_argument("--instance", default="", help="客户端实例身份：PID 或数据目录（多开必填、单实例可省，v1.19）")
    p2.add_argument("--contingency", default="", help="应急预案：若 X 坏则做 Y（v1.15，吸收 SBAR contingency）")
    p2.add_argument("--severity", default="", help="雷区严重度：P0/P1/P2（写入 hazard 前缀，v1.15）")

    p3 = sub.add_parser("check", help="验收门禁（0=PASS 1=FAIL 2=未建档）")
    p3.add_argument("--dir", required=True)
    p3.add_argument("--tail", type=int, default=None, help="额外输出最后 N 条全文")
    p3.add_argument("--full", action="store_true", help="--tail 不打截断标记，输出整行")
    p3.add_argument("--onboard", action="store_true", help="附带主源清单（DEVLOG/README/project.md/交接文档）")
    p3.add_argument("--brief", action="store_true", help="只输出 ≤900 字交接摘要（可直接粘给下一个 agent，v1.7）")
    p3.add_argument("--agents-snippet", action="store_true", dest="agents_snippet",
                    help="输出可粘进项目 AGENTS.md 的接手协议片段（v1.9，跨工具分发）")
    p3.add_argument("--rebuild-index", action="store_true", dest="rebuild",
                    help="用 DEVLOG.md 重建 DEVLOG.jsonl 索引（v1.9）")
    p3.add_argument("--milestones", action="store_true",
                    help="输出里程碑摘要骨架（按时间空档分段，v1.13；只读不改日志）")
    p3.add_argument("--state-map", action="store_true", dest="state_map",
                    help="输出 state→A2A 映射表与本日志分布（v1.13）")
    p3.add_argument("--ready", action="store_true", dest="ready_detail",
                    help="列出可开工/被阻塞的未收口条目（依赖感知，v1.14）")
    p3.add_argument("--json", action="store_true", dest="as_json", help="机器可读 JSON 输出")

    p4 = sub.add_parser("query", help="检索条目（按 agent/state/时间/关键词）")
    p4.add_argument("--dir", required=True)
    p4.add_argument("--agent", default=None)
    p4.add_argument("--state", default=None)
    p4.add_argument("--since", default=None, help="3d / 24h / 90m / 2026-11-01")
    p4.add_argument("--grep", default=None)
    p4.add_argument("--limit", type=int, default=None, help="只输出最近 N 条命中")
    p4.add_argument("--full", action="store_true")
    p4.add_argument("--json", action="store_true", dest="as_json")

    # ---- v2.0 productization subcommands (sidecar modules) ----
    pw = sub.add_parser("workspace", help="多项目注册+全局状态（v2.0；子命令 add/remove/list/scan/status）")
    pw.add_argument("ws_cmd", choices=["add", "remove", "list", "scan", "status"])
    pw.add_argument("ws_path", nargs="?", default=None, help="add/scan 的路径")
    pw.add_argument("--alias", default=None)
    pw.add_argument("--root", default=None, help="scan 根目录")
    pw.add_argument("--blocked", action="store_true", help="status 只看 BLOCKED/error 项目")
    pw.add_argument("--json", action="store_true", dest="as_json")

    pi = sub.add_parser("integrate", help="生成 agent 接手协议块注入 AGENTS.md/CLAUDE.md（v2.0）")
    pi.add_argument("--dir", required=True)
    pi.add_argument("--target", choices=["codex", "claude", "generic"], default="generic")
    pi.add_argument("--dest", default=None, help="目标文件（默认 AGENTS.md / claude=CLAUDE.md）")
    pi.add_argument("--check", action="store_true", help="只检查是否已注入（exit 0=已注入且最新）")

    pp = sub.add_parser("policy", help="条目校验策略 + AI 润色（v2.0；子命令 init/validate/ai-notes）")
    pp.add_argument("pol_cmd", choices=["init", "validate", "ai-notes"])
    pp.add_argument("--dir", default=None)
    pp.add_argument("--force", action="store_true")
    pp.add_argument("--state", default="")
    pp.add_argument("--notes", default="")
    pp.add_argument("--next", dest="next_", default="")
    pp.add_argument("--evidence", default="")
    pp.add_argument("--text", default="", help="ai-notes 输入（缺省读 stdin）")

    pd = sub.add_parser("dashboard", help="生成自包含 HTML 舰队看板（v2.1）")
    pd.add_argument("dirs", nargs="+", help="项目目录（一个或多个）")
    pd.add_argument("--out", default=None)
    pd.add_argument("--title", default=None)
    pd.add_argument("--open", action="store_true", dest="open_after")

    ph = sub.add_parser("hooks", help="零触碰生命周期 hooks + 冲突雷达（v2.2；start/capture/end/sweep/radar/snippet）")
    ph.add_argument("--dir", required=True)
    ph.add_argument("--agent", required=True)
    ph.add_argument("hook", choices=["start", "capture", "end", "sweep", "radar", "snippet"])
    ph.add_argument("hook_args", nargs="*", default=[])
    ph.add_argument("--task", default="")
    ph.add_argument("--files", default="")
    ph.add_argument("--summary", default="")
    ph.add_argument("--state", default="GO")
    ph.add_argument("--next", dest="next_", default="")
    ph.add_argument("--evidence", default="")
    ph.add_argument("--target", default="generic")

    ppro = sub.add_parser("pro", help="Pro 功能（radar-scan/analytics/watch/license，需 license；v2.3.0）")
    ppro.add_argument("rest", nargs=argparse.REMAINDER, help="转发给 devlog_pro: radar-scan|analytics|watch|license ...")

    p5 = sub.add_parser("version")
    p5.add_argument("--json", action="store_true", dest="as_json")

    p6 = sub.add_parser("claim", help="开工前占用文件，防两个 agent 撞改（v1.9，吸收 TICK.md）")
    p6.add_argument("--dir", required=True)
    p6.add_argument("--agent", required=True)
    p6.add_argument("--files", required=True, help="要占用的文件/目录（逗号分隔）")
    p6.add_argument("--purpose", default="", help="占用理由/在做的事")
    p6.add_argument("--ttl", type=int, default=DEFAULT_CLAIM_TTL,
                    help=f"占用有效期（分钟，默认 {DEFAULT_CLAIM_TTL}；到期自动失效）")
    p6.add_argument("--force", action="store_true", help="他人占用时强行占用（风险自负）")

    p7 = sub.add_parser("release", help="释放占用（v1.9）")
    p7.add_argument("--dir", required=True)
    p7.add_argument("--agent", required=True)
    p7.add_argument("--files", default=None, help="只释放指定文件（不填=全部）")
    p7.add_argument("--all", action="store_true", dest="all_")

    p8 = sub.add_parser("capsule", help="一键输出交接胶囊（v1.10，吸收 Agent Comms Context Capsule）")
    p8.add_argument("--dir", required=True)
    p8.add_argument("--json", action="store_true", dest="as_json")
    p8.add_argument("--decision-only", action="store_true", dest="decision_only",
                    help="只输出决策层视图（decision+取代链+验收+应急+intent），v1.17")

    p9 = sub.add_parser("ack", help="签收某条（v1.14，吸收 OpenMOSS 游标 / LBT-AI lease）")
    p9.add_argument("--dir", required=True)
    p9.add_argument("--agent", required=True, help="谁接手了这条")
    p9.add_argument("--seq", required=True, help="签收哪条：#N 或纯数字")

    a = ap.parse_args()
    # v1.19 接入使用统计（SSOT：bricks/brick_usage.jsonl，格式兼容 brick_reaper.load_usage_log；
    # 写入失败静默不影响主流程——统计是旁路不是门槛）
    # v2.2.4 P2 fix: 可关闭（DEVLOG_USAGE_LOG=0）+ 写入前 scrub（邮箱脱敏、路径截断）
    try:
        if os.getenv("DEVLOG_USAGE_LOG", "1") != "0":
            _ul = Path(os.getenv("BRICKS_DIR", os.path.expanduser("~/.devlog"))) / "brick_usage.jsonl"
            _ul.parent.mkdir(parents=True, exist_ok=True)
            def _safe_usage(v):
                t = str(v or "").replace(os.sep, "/")[:200]
                return re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "***@***", t)
            _rec = {"brick_id": "brick_devlog_handover", "timestamp": time.time(),
                    "datetime": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "caller": os.environ.get("TELEAGENT_AGENT", os.environ.get("USERNAME", "unknown")),
                    "event": a.cmd, "version": "v2.3.0", "cwd": _safe_usage(os.getcwd()),
                    "target": _safe_usage(getattr(a, "dir", "")), "agent": _safe_usage(getattr(a, "agent", ""))}
            with open(_ul, "a", encoding="utf-8") as _f:
                _f.write(json.dumps(_rec, ensure_ascii=False) + "\n")
    except Exception:
        pass
    if a.cmd == "init":
        ok, msg = devlog_init(a.dir, a.name)
        print(msg)
        return EXIT_OK if ok else EXIT_FAIL
    if a.cmd == "append":
        ok, msg = devlog_append(a.dir, a.agent, a.action, a.files, a.notes,
                                a.next_, a.state, a.commit, a.registry, a.strict_agent,
                                a.intent, a.hazard, a.parent, a.evidence, not a.no_index,
                                allow_secret=a.allow_secret, override=a.override,
                                diff=a.diff, rationale=a.rationale, blocked_on=a.blocked_on,
                                decision=a.decision, supersedes=a.supersedes,
                                accept=a.accept, contingency=a.contingency, severity=a.severity,
                                session=a.session, instance=a.instance)
        print(msg)
        return EXIT_OK if ok else EXIT_FAIL
    if a.cmd == "check":
        return devlog_check(a.dir, a.tail, a.as_json, a.full, a.onboard,
                            a.brief, a.agents_snippet, a.rebuild,
                            milestones=a.milestones, state_map=a.state_map,
                            ready_detail=a.ready_detail)
    if a.cmd == "query":
        return devlog_query(a.dir, a.agent, a.state, a.since, a.grep, a.limit, a.as_json, a.full)
    if a.cmd == "claim":
        ok, msg = do_claim(a.dir, a.agent, _split_list(a.files), a.purpose, a.ttl, a.force)
        print(msg)
        return EXIT_OK if ok else EXIT_FAIL
    if a.cmd == "release":
        ok, msg = do_release(a.dir, a.agent, _split_list(a.files) if a.files else None, a.all_)
        print(msg)
        return EXIT_OK if ok else EXIT_FAIL
    if a.cmd == "capsule":
        return devlog_capsule(a.dir, a.as_json, a.decision_only)
    if a.cmd == "ack":
        ok, msg = do_ack(a.dir, a.agent, a.seq)
        print(msg)
        return EXIT_OK if ok else EXIT_FAIL
    if a.cmd == "workspace":
        try:
            import devlog_workspace as WS
        except ImportError:
            print("FAIL: devlog_workspace.py 不在本目录（sidecar 模块缺失）")
            return EXIT_FAIL
        try:
            if a.ws_cmd == "add":
                WS.cmd_add(a.ws_path, a.alias)
                return EXIT_OK
            if a.ws_cmd == "remove":
                WS.cmd_remove(a.alias or os.path.basename((a.ws_path or "").rstrip("/\\")))
                return EXIT_OK
            if a.ws_cmd == "list":
                for r in WS.cmd_list():
                    print(f"{r['alias']}	{r['path']}")
                return EXIT_OK
            if a.ws_cmd == "scan":
                n = WS.cmd_scan(a.root or a.ws_path or ".")
                print(f"scan 完成，新注册 {n} 个项目")
                return EXIT_OK
            if a.ws_cmd == "status":
                return WS.cmd_status_all(only_blocked=a.blocked)
        except WS.DevlogError as e:
            print(f"FAIL({e.code}): {e}")
            return e.code if e.code in (EXIT_OK, EXIT_FAIL, EXIT_NOT_INIT) else EXIT_FAIL
        return EXIT_FAIL

    if a.cmd == "integrate":
        try:
            import devlog_integrate as IG
        except ImportError:
            print("FAIL: devlog_integrate.py 不在本目录（sidecar 模块缺失）")
            return EXIT_FAIL
        if a.check:
            dest = a.dest or IG._filename(a.target)
            return IG.cmd_check(a.dir, dest=dest)
        IG.cmd_integrate(a.dir, target=a.target, dest=a.dest)
        return EXIT_OK

    if a.cmd == "policy":
        try:
            import devlog_policy as PL
        except ImportError:
            print("FAIL: devlog_policy.py 不在本目录（sidecar 模块缺失）")
            return EXIT_FAIL
        if a.pol_cmd == "init":
            return PL.cmd_policy_init(a.dir, force=a.force)
        if a.pol_cmd == "validate":
            if not a.dir:
                print("FAIL: policy validate 需要 --dir")
                return EXIT_FAIL
            pol, pol_warn = PL.load_policy(a.dir)
            if pol_warn:
                print("WARN: policy.json 读取失败，用默认策略")
            vs = PL.validate_entry({"state": a.state, "notes": a.notes,
                                    "next_": a.next_, "evidence": a.evidence}, pol)
            print(PL.fmt_violations(vs) or "OK: 无违规")
            return EXIT_FAIL if any(v.get("severity") == "error" for v in vs) else EXIT_OK
        if a.pol_cmd == "ai-notes":
            text = a.text or sys.stdin.read().strip()
            if not text:
                print("FAIL: ai-notes 需要 --text 或 stdin")
                return EXIT_FAIL
            return PL.cmd_ai_notes(text, a.dir)
        return EXIT_FAIL

    if a.cmd == "dashboard":
        try:
            import devlog_dashboard as DB
        except ImportError:
            print("FAIL: devlog_dashboard.py 不在本目录（sidecar 模块缺失）")
            return EXIT_FAIL
        return DB.cmd_dashboard([{"alias": os.path.basename(d.rstrip("\/")) or d, "path": d} for d in a.dirs],
                                out_path=a.out, title=a.title, open_after=a.open_after)

    if a.cmd == "hooks":
        try:
            import devlog_hooks as HK
        except ImportError:
            print("FAIL: devlog_hooks.py 不在本目录（sidecar 模块缺失）")
            return EXIT_FAIL
        if a.hook == "snippet":
            print(HK.hook_snippet(a.target))
            return EXIT_OK
        if a.hook == "start":
            print("session:", HK.session_start(a.dir, a.agent, a.task))
            return EXIT_OK
        if a.hook == "capture":
            HK.capture_progress(a.dir, a.agent, " ".join(a.hook_args) or a.task, a.files)
            print("captured")
            return EXIT_OK
        if a.hook == "end":
            HK.session_end(a.dir, a.agent, a.summary or " ".join(a.hook_args), a.state, a.next_, a.evidence)
            print("ended")
            return EXIT_OK
        if a.hook == "sweep":
            stale = HK.sweep(a.dir)
            print("stale items:", len(stale))
            return EXIT_OK
        if a.hook == "radar":
            files = [f for f in (a.files or "").replace(";", ",").split(",") if f.strip()]
            if not files:
                files = [" ".join(a.hook_args)] if a.hook_args else []
            files = [f for f in files if f.strip()]
            if not files:
                print("FAIL: radar 需要 --files 或位置参数给文件路径")
                return EXIT_FAIL
            r = HK.collision_radar(a.dir, a.agent, files)
            print(json.dumps(r, ensure_ascii=False))
            return EXIT_OK if r.get("status") == "CLEAR" else EXIT_FAIL

    if a.cmd == "pro":
        try:
            import devlog_pro as PRO
        except ImportError:
            print("FAIL: devlog_pro.py 不在本目录（sidecar 模块缺失）")
            return EXIT_FAIL
        return PRO.main(a.rest)

    if a.cmd == "version":
        info = {"brick": "brick_devlog_handover", "version": "v2.3.0", "schema": SCHEMA,
                "commands": ["init", "append", "check", "query", "claim", "release", "capsule", "ack",
                             "workspace", "integrate", "policy", "dashboard", "hooks", "pro", "version"],
                "exit_codes": {"0": "PASS/OK", "1": "FAIL/REFUSED/CONFLICT", "2": "NOT_INITIALIZED"},
                "artifacts": ["DEVLOG.md", "DEVLOG.jsonl", "DEVLOG.claims.json", "DEVLOG.lock",
                              "DEVLOG.notes/", "DEVLOG.acks.json"],
                "check_flags_extra": ["--brief", "--agents-snippet", "--rebuild-index",
                                      "--milestones", "--state-map", "--ready"]}
        print(json.dumps(info, ensure_ascii=False) if a.as_json else
              "brick_devlog_handover v2.3.0 | init/append/check/query/claim/release/capsule/ack/workspace/integrate/policy/dashboard/hooks/pro | "
              "exit 0=PASS 1=FAIL或CONFLICT 2=未建档")
        return EXIT_OK
    return EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())

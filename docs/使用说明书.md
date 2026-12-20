# AgentDevLog 使用说明书（业务方视角）

> 给谁看：想让多个 AI 编程智能体安全并行干活的人。不看代码也能用。

## 一、它能帮我解决什么

| 你的烦恼 | 它的解法 | 你要做的 |
|---|---|---|
| 两个智能体改同一个文件互相覆盖 | 冲突雷达：改前一查，有人占用就停手 | 让每个智能体改文件前跑一条命令 |
| 智能体干完活不留记录 | 自动捕获：开工/进度/收工自动写日志 | 让智能体用 hooks 三条命令 |
| 接手的人/智能体不知从哪开始 | 交接摘要：一条命令出可粘的摘要 | `check --brief` |
| 项目多了看不过来 | 舰队看板：所有项目健康度一屏 | `dashboard <项目...>` |

## 二、安装（三选一）

1. **最快**：下载 `agentdevlog.pyz`（61KB 单文件），`python agentdevlog.pyz --help`
2. **pip**：clone 仓库后 `pip install .`，得到 `agentdevlog` 命令
3. **本机已有**：直接用 `D:/2016AI/积木库/bricks/brick_devlog_handover/brick_devlog_handover.py`（46+ 项目在用的主 CLI）

## 三、五分钟上手

```
第1步 装上：     agentdevlog init --dir ./我的项目
第2步 立规矩：   agentdevlog integrate --dir ./我的项目 --target claude
                 （往 CLAUDE.md/AGENTS.md 注入接手协议，Claude Code / Codex 下次自动遵守）
第3步 干活：     智能体开工跑 hooks start，改文件前跑 radar，收工跑 hooks end
第4步 看板：     agentdevlog dashboard ./我的项目
第5步 交接：     agentdevlog check --dir ./我的项目 --brief
```

## 四、常见问题

**Q: 数据会上传吗？** 不会。全部本地文件（Markdown/JSONL），git 可管，人可读。

**Q: 智能体崩了租约会永远锁住吗？** 不会。租约带 TTL（默认 120 分钟），到期自动失效；超过 4 小时无活动的会话会被 sweep 清理。

**Q: 两个人类也能用吗？** 能。命令里的 `--agent` 就是署名，人和智能体混用没问题。

**Q: AI 功能必须配 API 吗？** 不必须。不配 `DEVLOG_AI_*` 环境变量，交接摘要/润色自动降级为确定性输出，功能不缺、只是没有 AI 压缩。

**Q: 怎么看所有项目的总体情况？** `agentdevlog workspace status`（表格）或 `dashboard`（网页）。

## 五、红线（务必转告所有智能体）

1. 永远不要手动编辑 DEVLOG.md / DEVLOG.jsonl —— 只能用命令追加
2. 雷达报 CONFLICT 必须停手协调，不许强行占用（--force 是风险自负）
3. 密钥、token、密码永不写进日志（内置扫描会拒绝写入）

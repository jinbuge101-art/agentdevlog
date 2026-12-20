# AgentDevLog — Coordination & handover for fleets of AI coding agents

**10 agents. reduced context loss and fewer file collisions. No file collisions. Handover in minutes.**

Give your AI coding agents a shared memory, coordinated workspace, and
a structured way to hand work over to the next agent.

Local-first · Zero runtime dependencies · Python 3.8+ · Windows-friendly


> 90-second demo: [docs/demo_90s.mp4](docs/demo_90s.mp4)

## 30-second quickstart

Run these commands from your project directory in PowerShell or a terminal.

**Install from source (PyPI release planned)**

```bash
git clone https://github.com/jinbuge101-art/agentdevlog.git
cd agentdevlog
pip install .          # or run without installing: python brick_devlog_handover.py --help
```

**Initialize and connect your agents**

Use `agentdevlog --help` to explore available commands.

## Features

| Feature | What you get |
|---|---|
| Shared devlog | Human-readable project history in `DEVLOG.md` |
| Structured events | Machine-readable JSONL activity records |
| Workspace coordination | Track ownership and reduce overlapping edits |
| Agent integration | Connect CLI-based coding agents |
| Hooks | Capture activity as agents work |
| Policy controls | Define shared coordination rules |
| Dashboard | Review agent activity and project progress |
| Handover capsules | Package essential context for the next agent |

## How it works

Agents record work locally. The shared log preserves decisions, progress,
and outstanding tasks across sessions and agent changes.

## Pricing

The Community edition (basic `hooks radar`, lifecycle hooks, dashboard) is free.
The Pro layer is now **implemented and shipped** in this repository
(`agentdevlog pro …`, offline signed license); the payment channel is not open
yet — ask the maintainer for an evaluation license.

| Plan | Price | Includes |
|---|---|---|
| Community | Free | Apache-2.0 core, local coordination and handover |
| Pro | $9/mo (available, payment channel pending) | `pro radar-scan` claim×git×overlap matrix, `pro analytics` fleet report, `pro watch` automation — offline RSA-signed license |
| Founding Pro | ¥199 lifetime (available, payment channel pending) | Lifetime Pro for the first 100 customers |

## FAQ

**Is my code uploaded?**
No. AgentDevLog operates locally and does not upload your code.

**How does the Pro license work?**
Offline RSA-FDH signed key (`ADL2.…`), verified locally with an embedded public key;
the signing key never ships, so keys cannot be self-issued. Set `DEVLOG_LICENSE`
or write the key to `~/.devlog/license.txt`. Free commands never require it.

**Which agents are supported?**
Any CLI-based coding agent that can run commands or use hooks.

**What is the license?**
The Community edition is open source under Apache-2.0.

---

## 中文版

# AgentDevLog — AI 编程智能体集群的协作与交接工具

**10 个智能体，减少上下文丢失，降低文件冲突，几分钟完成交接。**

让多个 AI 编程智能体共享项目记忆、协调工作空间、结构化交接任务。

本地优先 · 零运行时依赖 · Python 3.8+ · Windows 友好

### 30 秒快速开始

在项目目录打开 PowerShell，执行：

目前从源码安装（PyPI 发布规划中）：克隆本仓后 `pip install .`，
或免安装直接运行 `python brick_devlog_handover.py --help`。

### 核心功能

共享开发日志 · JSONL 结构化事件 · 工作空间协调 · 智能体集成
· 自动化钩子 · 协作策略 · 可视化看板 · 上下文交接胶囊

### 工作原理

本地记录项目决策、工作进度和待办事项，让下一个智能体快速接手。

### 价格

社区版（基础 `hooks radar`、生命周期钩子、看板）免费。Pro 层已在**本仓库实现并发布**（`agentdevlog pro …`，离线签名 license 激活）；付费通道尚未开通——如需试用 license 请联系作者。

| 版本 | 价格 | 内容 |
|---|---|---|
| Community 社区版 | 免费 | Apache-2.0 开源核心、本地协作与交接 |
| Pro 专业版 | $9/月（已实现，付费通道待开通） | `pro radar-scan` 三维冲突矩阵、`pro analytics` 舰队报表、`pro watch` 自动化工作流——离线 RSA 签名 license |
| Founding Pro 创始版 | ¥199 终身（已实现，付费通道待开通） | 前 100 名用户享终身 Pro 权益 |

### 常见问题

- **会上传我的代码吗？** 不会。AgentDevLog 仅在本地运行，不上传代码。
- **Pro license 怎么用？** 离线 RSA-FDH 签名 key（`ADL2.…`），本机用内置公钥校验，签发私钥不随产品分发（无法自签）。设置 `DEVLOG_LICENSE` 或写入 `~/.devlog/license.txt`；免费命令永不要求 license。
- **支持哪些智能体？** 任何能执行命令或使用钩子的 CLI 编程智能体。
- **采用什么许可证？** 社区版采用 Apache-2.0 开源许可证。


### 中文 · 快速开始

```bash
git clone https://github.com/jinbuge101-art/agentdevlog.git && cd agentdevlog && pip install .
agentdevlog init --dir ./my-project
agentdevlog integrate --dir ./my-project --target claude
agentdevlog dashboard ./my-project
```

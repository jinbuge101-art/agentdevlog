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

Everything in this repository today is the free Community edition,
including the basic collision radar (`hooks radar`), lifecycle hooks,
and the dashboard. Pro below is a roadmap, not a purchasable tier yet.

| Plan | Price | Includes |
|---|---|---|
| Community | Free | Apache-2.0 core, local coordination and handover |
| Pro | $9/mo (planned) | Roadmap: advanced conflict radar, fleet analytics, automation — not yet available, no payment channel open |
| Founding Pro | ¥199 lifetime (planned) | Roadmap: lifetime Pro for the first 100 customers once Pro ships |

## FAQ

**Is my code uploaded?**
No. AgentDevLog operates locally and does not upload your code.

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

本仓当前全部为免费社区版，含基础冲突雷达（`hooks radar`）、生命周期钩子与看板。以下 Pro 为路线图，尚不可购买。

| 版本 | 价格 | 内容 |
|---|---|---|
| Community 社区版 | 免费 | Apache-2.0 开源核心、本地协作与交接 |
| Pro 专业版 | $9/月（规划中） | 路线图：高级冲突雷达、集群分析、自动化——尚未上线，未开通付费 |
| Founding Pro 创始版 | ¥199 终身（规划中） | 路线图：Pro 上线后前 100 名用户享终身权益 |

### 常见问题

- **会上传我的代码吗？** 不会。AgentDevLog 仅在本地运行，不上传代码。
- **支持哪些智能体？** 任何能执行命令或使用钩子的 CLI 编程智能体。
- **采用什么许可证？** 社区版采用 Apache-2.0 开源许可证。


### 中文 · 快速开始

```bash
git clone https://github.com/jinbuge101-art/agentdevlog.git && cd agentdevlog && pip install .
agentdevlog init --dir ./my-project
agentdevlog integrate --dir ./my-project --target claude
agentdevlog dashboard ./my-project
```

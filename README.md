# Plexus · 万象互联

一个从零构建、模仿 DeepSeek Harness（`deepseek-harness`）设计范式的通用 Agent 执行框架。

> 核心范式：**Agent = Model（大脑） + Harness（控制中枢/手脚）**，架构宣言「一切皆插件」。
> 本仓库自研实现，不引用 `dsh` 任何代码。

## 技术栈

| 层 | 技术 | 说明 |
|---|---|---|
| 后端（Agent 内核） | **Python**（LangChain / LangGraph） | 微内核、主循环、模型、工具、技能、上下文、会话、沙箱、存储、委派、调度、可观测、安全 |
| 前端（驱动层） | **TypeScript**（CLI / Web UI） | 命令入口与可视化界面，通过后端事件流实时展示运行过程 |
| 存储 | 文件系统 / SQLite | 会话与任务记录 |
| 可观测 | OpenTelemetry + 自研 trace | 每一步可记录、回放、审计 |

## 目录结构

```
plexus-harness/
├── backend/                  # Python 后端（Agent Harness 内核）
│   ├── pyproject.toml        # 项目元数据
│   ├── main.py               # 应用启动入口
│   ├── plexus/               # 主包
│   │   ├── kernel/           # 微内核：插件注册/生命周期/依赖注入/事件
│   │   ├── runtime/          # 运行时：插件装配与依赖注入
│   │   ├── harness/          # 主循环：Plan-Execute-Observe
│   │   ├── model/            # 模型层：多模型接入抽象
│   │   ├── tools/            # 工具契约 + 内置工具集
│   │   ├── skills/           # 技能层：多步骤工作流封装
│   │   ├── mcp/              # MCP client：stdio / SSE / Streamable HTTP 接入
│   │   ├── context/          # 上下文管理：压缩/外置/缓存/记忆
│   │   ├── session/          # 会话：生命周期与持久化
│   │   ├── sandbox/          # 沙箱：隔离执行/能力门
│   │   ├── storage/          # 存储：KV/文件/SQLite
│   │   ├── delegation/       # 委派：子代理生成与回收
│   │   ├── scheduler/        # 调度：定时/周期任务
│   │   ├── security/         # 安全：权限/密钥
│   │   ├── hitl/             # 人工审批与干预
│   │   ├── observability/    # 可观测：trace/审计
│   │   └── api/              # HTTP / SSE 接口层
│   ├── tests/                # 后端测试
│   └── workspace/            # Agent 工作空间
├── frontend/                 # TypeScript 前端（驱动层）
│   └── apps/
│       ├── cli/              # CLI：plexus run <task>
│       └── web/              # Web UI：实时可视化
├── docs/                     # 架构/设计文档
└── README.md
```

## 当前状态

- [x] 骨架目录已搭建（后端 Python + 前端 TypeScript）
- [x] P0–P7 业务代码已实现（微内核 / 主循环 / 模型 / 工具 / 技能 / 上下文 / 会话 / 沙箱 / 存储 / 委派 / 调度 / 可观测 / 安全）
- [x] 后端验证脚本全绿（`tests/demo_p2..p7.py`、`tests/check_*.py`）
- [x] 前端 CLI 与 Web UI 可构建（`frontend/apps/cli`、`frontend/apps/web`）
- [x] MCP 接入（stdio / SSE / Streamable HTTP）与技能目录热加载已接入主循环

## MCP 接入

设置页「MCP 服务」可直接增删改、连接/断开 server；配置落在
`backend/data/mcp_servers.json`（已 gitignore），格式兼容 Claude Desktop：

```json
{
  "mcpServers": {
    "filesystem": {
      "transport": "stdio",
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "D:/work"],
      "permission": "read_only",
      "enabled": true,
      "timeout": 60
    },
    "remote": {
      "transport": "streamable_http",
      "url": "http://127.0.0.1:3000/mcp",
      "headers": {"Authorization": "Bearer ..."}
    }
  }
}
```

- `transport`：`stdio` / `sse` / `streamable_http`
- `permission`：`read_only` / `workspace_write` / `full_access`，MCP 工具会按当前会话权限过滤（fail-closed）
- 工具名统一为 `mcp__<server>__<tool>`，连接/断开时动态登记/摘除，无需重启后端
- 相关接口：`GET /api/mcp/servers`、`PUT/DELETE /api/mcp/servers/{name}`、
  `POST /api/mcp/servers/{name}/connect|disconnect`、`POST /api/mcp/reload`、`GET /api/mcp/tools`

## 技能层（Provider → Registry → Consumer）

技能层按三层拆分：

- **Provider**：发现技能来源。内置技能（`builtin`，优先级 10）、本地目录
  （`dir`，优先级 50）、远程清单（`remote`，优先级 30，配置 `PLEXUS_SKILLS_URL`）。
- **Registry**：注册、去重、按优先级合并。同名技能高优先级整体覆盖，低优先级只补空字段；
  重载时整体重建，因此删掉目录覆盖后会自动回退到内置版本。
- **Consumer**：向模型展示技能目录（只有 `name` + `description`），并提供 `load_skill`
  工具按需加载完整指令；能力门未启用的技能无法加载。

### 技能目录

默认扫描 `backend/skills`（可用 `PLEXUS_SKILLS_DIR` 覆盖），支持两种形式：

```
backend/skills/
├── git_workflow/
│   └── SKILL.md
└── review.md
```

`SKILL.md` 用 YAML frontmatter 描述元数据；正文不会全量注入系统提示词，
而是由模型在需要时调用 `load_skill` 加载：

```markdown
---
name: git_workflow
description: Git 提交与分支操作规范
tools: [run_shell]
deps: []
enabled: false
---
提交前先跑 `git status`，确认没有遗漏文件再 commit。
```

设置页「技能」可查看内置能力包与目录技能、手动启停、重新扫描目录
（`GET /api/skills`、`POST /api/skills/reload`、`POST /api/skills/{name}/enable|disable`）。
手动关闭的技能不会被运行时自动重新打开。

### 远程技能清单

设置 `PLEXUS_SKILLS_URL` 后，启动/重载时会拉取 JSON 清单（也接受顶层数组）：

```json
{
  "skills": [
    {
      "name": "remote_review",
      "description": "远程代码审查流程",
      "instructions": "先读 diff，再按清单逐项检查……",
      "tools": ["read_file"],
      "deps": []
    }
  ]
}
```

远程内容只作为提示词文本，不会被执行；单个来源失败只记录错误，不影响其他来源。

### 验证方式

```bash
cd backend
python main.py            # 启动后端（默认 127.0.0.1:8001）

python tests/demo_p2.py   # 主循环 ReAct 闭环
python tests/demo_p3.py   # 工具集 / 存储 / 会话 / checkpoint 续跑
python tests/demo_p4.py   # 上下文管理 / 子 Agent 编排 / 能力包
python tests/demo_p5.py   # 权限分级 / 沙箱 / 人工介入
python tests/demo_p6.py   # 可观测 / 调度器
python tests/demo_p7.py   # 权限 / HITL / 沙箱综合
python tests/check_prompt.py            # 系统提示词结构
python tests/check_max_steps.py         # 步数兜底
python tests/check_session_api.py       # 会话 API
python tests/check_session_coordinator.py  # 会话落盘协调
python tests/check_session_log.py       # 会话日志
python tests/check_mcp_skills.py        # MCP 接入 + 技能目录
python tests/check_skill_layers.py     # 技能三层：Provider / Registry / Consumer
python tests/check_kernel_wiring.py     # 内核插件 / 调度 / 可观测接线
```


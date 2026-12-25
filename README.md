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
- [x] MCP 接入（stdio / SSE / Streamable HTTP）、工具桥接、Resources、断线重连与技能目录热加载已接入主循环
- [x] 访问控制：可选 Bearer Token 鉴权 + CORS 白名单（上线前安全加固）


## 访问控制

默认开箱即用（本地开发免鉴权）。要上线时按需配置：

| 环境变量 | 作用 | 默认 |
| --- | --- | --- |
| `PLEXUS_AUTH_TOKEN` | 开启 Bearer 鉴权；除 `/api/health` 外所有 `/api` 接口都要求 `Authorization: Bearer <token>` | 空（不启用） |
| `PLEXUS_CORS_ORIGINS` | 允许的跨域来源，逗号分隔 | `http://localhost:5173`、`http://127.0.0.1:5173`、`http://localhost:8001`、`http://127.0.0.1:8001` |

- 鉴权用纯 ASGI 中间件实现（不是 `BaseHTTPMiddleware`），避免缓冲 SSE 响应导致 `/api/run` 流式输出失效
- Token 比较走 `hmac.compare_digest`，避免时序侧信道；`OPTIONS` 预检与 `/api/health` 豁免
- CORS 不再使用 `"*"`，且 `allow_credentials=False`（鉴权走请求头而非 Cookie）
- 前端在「设置 → 通用设置 → 后端访问令牌」填入同一 token，所有请求会自动带 `Authorization` 头

## 沙箱（对齐 DeepSeek Harness 的 OS 级隔离）

沙箱**只管控文件系统效果**，网络访问与进程可见性不在管辖范围内。三档模式：

| 模式 | 含义 |
| --- | --- |
| `read-only` | 读允许，写一律拒绝 |
| `workspace-write` | 只允许在工作区（及额外授权目录、临时区）内写 |
| `danger-full-access` | 绕过隔离，直接 spawn 原始 argv |

三档由平台后端在 spawn 之前落地：

| 平台 | 后端 |
| --- | --- |
| Linux | bwrap（`--ro-bind / /` + 可写根 bind 回来），不可用时退到 Landlock |
| macOS | Seatbelt（`sandbox-exec`，`(allow default) (deny file-write*)` + 放回可写根） |
| Windows | ACL restricted-token runner；普通进程无法构造受限令牌时如实报告「部分强制执行」 |

- 权限下拉三档与沙箱三档一一对应（`read_only` / `workspace_write` / `full_access`）
- `PLEXUS_SANDBOX_MODE` 可覆盖默认模式（`read-only` / `workspace-write` / `danger-full-access`）
- **不做命令白名单**：DSH 的沙箱不检查命令名，命令级策略属于审批层（allow/deny/ask）。
  这里同样只做 OS 级隔离，叠加三层兜底约束：不经 shell 解释（控制符源头拒绝）、
  危险片段黑名单（不可逆操作）、进程树清理 + 环境变量脱敏
- `probe_backends()` 返回当前机器上各后端可用性，启动日志里也会打印

## 工具策略门（对齐 DSH 的 tools/pre-execute）

沙箱管「进程能碰到哪些文件」，策略门管「这一次调用要不要放行」，两者分层、互不替代。

DSH 的工具水线顺序：

```
tools/pre-execute（可扩展 allow/deny/ask 门）
  → 单调守卫（不可重排）
  → tools/execute（超时 / 重试 / metrics 环绕包装）
  → tools/post-execute（检查 / 替换结果）
  → finalizeContent → tools/result（只观察的通知）
```

本项目的 `tools/execute` 由 `ToolExecutor` 承担；`tools/pre-execute` 由
`plexus/tools/policy.py` 的 `PreExecuteChain` 承担；单调守卫由
`plexus/tools/guards.py` 的 `GuardChain` 承担（见下节「单调守卫」）。

### 决策模型

| 决策 | 含义 | 后续行为 |
| --- | --- | --- |
| `allow` | 本层没有拒绝 | 继续交给下一个监听器 / 进入执行水线 |
| `deny(reason)` | 拒绝这次调用 | 工具主体跳过，把原因作为 ToolMessage 回给模型 |
| `ask(reason?)` | 需要外部决定 | 转人工审批；批准才执行，拒绝或超时都不执行 |

- 监听器返回 `None` 等价于 DSH 的 `next()`：我没意见，交给下一个
- 监听器抛异常按 `deny` 处理——策略出错宁可拒绝，也不能误放行
- **`ask` 在没有审批服务时降级为 `deny`**（对齐 DSH 的
  *missing approval support turns `ask` into denial*），绝不静默放行
- 链是可重排的：监听器带 `order`，小的先跑；同 order 按注册顺序

### 配置

| 环境变量 | 作用 | 默认 |
| --- | --- | --- |
| `PLEXUS_HITL` | 设为 `0` 关闭审批监听器 | `1`（启用） |
| `PLEXUS_HITL_TOOLS` | 需要人工审批的工具名，逗号分隔 | `run_shell,write_file` |
| `PLEXUS_DENY_TOOLS` | 强制禁用的工具名，逗号分隔 | 空 |
| `PLEXUS_HITL_TIMEOUT` | 审批等待秒数，超时按拒绝处理 | `300` |

`deny` 监听器 `order=0` 先于 `approval` 监听器 `order=1`，所以禁用优先于审批。

### 扩展方式

```python
from plexus.tools.policy import PreExecuteChain, PreToolDecision

def my_policy(ctx):
    if ctx.tool == "web_fetch" and ctx.permission != "Full access":
        return PreToolDecision.deny("低权限下不允许联网抓取")
    return None                      # 交给下一个监听器

chain = PreExecuteChain()
chain.add(my_policy, name="my_policy", order=5)
```

`ctx` 里带 `tool` / `args` / `session_id` / `permission`，可按权限、按参数、按会话
差异化决策。传给 `create_harness(pre_execute=chain)` 即生效。

## 单调守卫（对齐 DSH 的 monotonic guard）

策略链和守卫解决的是同一问题的两个层面，不能混为一谈：

| | `tools/pre-execute` | 单调守卫 |
| --- | --- | --- |
| 能否重排 | 能，`order` 小的先跑 | **不能**，只有注册顺序 |
| 能否被推翻 | 能，后注册者可改掉前者决策 | **不能**，一旦拒绝无人能撤销 |
| 有没有 `allow` | 有 | **没有** |
| 失败语义 | 抛异常按拒绝 | 抛异常按拒绝 |
| 适合 | 按上下文灵活判断 | 绝对不能放松的系统不变式 |

DSH 的类型签名是：

```ts
type ToolGuard = (execution: Readonly<ToolExecution>) => string | undefined
```

注意**没有 allow**：返回字符串 = 拒绝（字符串即原因），返回 `undefined` = 弃权。
这种非对称设计是刻意的——守卫只该有「收紧」的权限。如果守卫能返回 `allow`，
它就能被用来推翻前序拒绝，单调性立刻失效。

本项目对应 `plexus/tools/guards.py` 的 `GuardChain` / `GuardContext`。

### 为什么需要它

waterfall 的固有缺点是后注册的监听器可以推翻前面监听器的决策。这在需要灵活
判断时是优点，但在「上线环境禁网」「只读模式禁写」这类不变式上是灾难。
守卫就是给这类不变式准备的、不可撤销的兜底。

### 水线位置

```
pre-execute -> approval -> monotonic guards -> body -> post-execute
```

守卫排在**审批之后**。这意味着：用户点了「批准」也推翻不了守卫的拒绝。
审批是「这一次要不要做」的一次性许可，不是「解除系统不变式」的通行证。
同理，策略链里的 `allow` 也解不开守卫。

### 不短路

策略链一旦有结论就短路，守卫则**跑完所有守卫再汇总**：

```python
denials = guard_chain.check(GuardContext(tool="write_file", permission="只读"))
# -> ["只读权限下不允许调用 write_file", "部署策略禁止执行 shell 命令"]
```

短路能省一点 CPU，但会让模型只看到第一个错误，反复试探、多跑几轮。
把全部原因一次性回传，模型更容易一次改对。

### 内置守卫

| 守卫 | 作用 |
| --- | --- |
| `readonly_guard()` | 只读权限下拒绝 `write_file` / `edit_file` / `apply_patch` / `run_shell` |
| `no_network_guard(tools)` | 拒绝指定的联网工具 |
| `path_guard(checker)` | 把路径校验交给 `checker`，只对带 `path` 参数的工具生效 |
| `env_guard(allow_shell=False)` | 部署侧不变式：禁掉执行类工具 |

`permission` 是文案（如「只读」「Read only」），`readonly_guard` 做包含匹配，
避免前端文案微调导致守卫失效。

### 配置

| 环境变量 | 作用 | 默认 |
| --- | --- | --- |
| `PLEXUS_GUARD_NO_SHELL` | 设为 `1` 禁掉所有执行类工具 | `0` |
| `PLEXUS_GUARD_NO_NETWORK` | 禁止的联网工具名，逗号分隔 | 空 |

默认链始终包含 `readonly`；其余按环境变量按需挂载。

### 扩展方式

```python
from plexus.tools.guards import GuardChain

def no_prod_write(ctx):
    if "prod" in str(ctx.args.get("path", "")):
        return "生产目录禁止写入"
    return None                      # 弃权

chain = GuardChain()
chain.add(no_prod_write, name="no_prod_write")   # 注意：没有 order
```

传给 `create_harness(guards=chain)` 即生效。

## 工具结果水线（对齐 DSH 的 tools/post-execute / finalizeContent / tools/result）

策略门管「要不要执行」，结果水线管「执行完了怎么收敛成一个结果」。

DSH 的硬约束是 **一次调用、一个权威结果**：参数非法、策略拒绝、审批未通过、
超时、包装失败、工具主体失败、后置策略失败、归一化失败——全部收敛成唯一一个
model-facing 结果，不允许出现两个，也不允许某条分支自己拼字符串。

本项目用 `plexus/tools/outcome.py` 的 `ToolOutcome` 承载这个权威结果：

| 状态 | 含义 |
| --- | --- |
| `ok` | 执行成功 |
| `error` | 工具主体失败 / 未知工具 / 加载失败 |
| `denied` | 策略门拒绝、或需要审批但没有审批服务 |
| `aborted` | 审批被拒绝 / 审批超时 |
| `timeout` | 执行水线超时熔断 |

`ToolOutcome` 是 frozen dataclass，只能通过 `with_content()` / `replace()` 产出新实例，
观察者拿不到可改写入口——这样「权威结果只发布一次」才成立。

### 三段后置处理

```
tools/pre-execute → 审批 → 单调守卫 → tools/execute → tools/post-execute
  → finalizeContent → tools/result
```

1. **`tools/post-execute`**（`PostExecuteChain`，可重排）
   可以替换展示内容、附带上下文；监听器返回 `None` = `next()`。
   后置阶段出错不会把成功结果变成失败（与前置相反：前置出错宁可拒绝）。
2. **`finalizeContent`**（`FinalizerRegistry`，工具级可选函数）
   内容层最后一道不变式，同时覆盖正常结果与失败结果。默认实现保证内容非空，
   避免模型收到空 `ToolMessage` 后无从判断。
3. **`tools/result`**（`on_result` 钩子）
   只观察，拿到的是不可变结果，不能改写。

> 注意：内容替换不是保密边界。真要挡住程序化消费方，应该拒绝这次调用
> 或替换 canonical 值本身，而不是只改展示文本。

### 配置

| 环境变量 | 作用 | 默认 |
| --- | --- | --- |
| `PLEXUS_TOOL_RESULT_CHARS` | 结果截断上限（字符） | `4000` |
| `PLEXUS_TOOL_TIMEOUT` | 单次工具执行超时（秒） | `180` |
| `PLEXUS_TOOL_RETRIES` | 幂等工具重试次数 | `1` |
| `PLEXUS_TOOL_RETRY_TOOLS` | 允许重试的工具名 | `read_file,list_dir,web_fetch` |

有副作用的工具（`run_shell` / `write_file` / `edit_file` / `apply_patch`）即使在
`PLEXUS_TOOL_RETRY_TOOLS` 里配了也会被强制剔除，防止重复执行。

### 扩展方式

```python
from plexus.tools.post_execute import PostExecuteChain, FinalizerRegistry

def mask_secret(outcome):
    if "sk-" in outcome.content:
        return outcome.with_content("[已脱敏]")
    return None                       # 不修改

chain = PostExecuteChain()
chain.add(mask_secret, name="mask", order=0)

reg = FinalizerRegistry()
reg.register("run_shell", lambda o: o.content.strip() or "(命令无输出)")

create_harness(..., post_execute=chain, finalizers=reg)
```

`tool_result` 流式事件现在带 `status` 与 `tool` 等元数据，前端可据此区分
成功 / 拒绝 / 超时 / 失败，不必再猜内容字符串。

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

- `transport`：`stdio` / `sse` / `streamable_http`；兼容 `streamable-http`、
  `http` 以及 Claude Desktop 风格的 `type` 字段
- `permission`：`read_only` / `workspace_write` / `full_access`，MCP 工具会按当前会话权限过滤（fail-closed）
- 工具名统一为 `mcp__<server>__<tool>`；特殊字符会做确定性规范化并追加原始名哈希，
  避免 `a-b` / `a_b` 这类名称碰撞。调用时仍使用 MCP server 的原始工具名
- 工具同步采用原子替换：新一轮发现完整成功后才替换旧工具，失败时保留上一代可用工具
- 连接断开后由 Supervisor 指数退避重连（2s → 60s）；手动断开、删除配置或禁用 server 后停止重连
- 工具结果最多保留 64,000 字符；图片、音频和二进制资源只给占位说明，不把 base64 塞进模型上下文
- 相关接口：`GET /api/mcp/servers`、`PUT/DELETE /api/mcp/servers/{name}`、
  `POST /api/mcp/servers/{name}/connect|disconnect`、`POST /api/mcp/reload`、`GET /api/mcp/tools`

### 安全配置

- HTTP / SSE / Streamable HTTP 的 `url` 只允许 `http://` 或 `https://`，且必须带主机名；
  不允许在 URL 中内嵌用户名/密码，凭证请放到 `headers`
- `PLEXUS_MCP_ALLOWED_HOSTS`：可选 host 白名单，逗号分隔，支持 `*.example.com`。
  未设置时只校验协议和 URL 合法性（兼容本机 MCP）；对外网 server 建议显式配置
- `PLEXUS_MCP_ALLOWED_COMMANDS`：可选 stdio 命令白名单（按可执行文件 basename 匹配），
  用于阻止模型/配置启动任意本地进程
- MCP 配置中的 `env` 只传给对应 stdio 子进程；`headers` 中的 Token 不会进入模型提示词

### MCP Resources

Resources 是独立于 Tools 的能力。连接成功后会自动发现 server 的
`resources` 和 `resource_templates`；发现失败不会影响工具连接。

- 模型侧工具：`mcp_list_resources(server)` 列出资源与模板，
  `mcp_read_resource(server, uri)` 读取资源。读取时必须显式指定 server，不能只靠 URI 猜来源
- 只有存在资源或模板的已连接 server 才会登记这两个工具；全部断开后自动摘除
- 文本资源带 URI / MIME 头；二进制资源只返回大小占位；单次读取最多 64,000 字符
- API：`GET /api/mcp/servers/{name}/resources` 列出资源，
  `POST /api/mcp/servers/{name}/resources/read` 读取指定 `uri`
- 设置页「MCP 服务」卡片会显示资源数量，连接后可展开资源列表并预览内容

MCP Prompts 暂未实现；当前版本按设计优先完成 Tools、Resources、权限、超时和重连。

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
python tests/check_mcp_resources.py     # MCP 名称规范化 / 安全校验 / Resources
python tests/check_skill_layers.py     # 技能三层：Provider / Registry / Consumer
python tests/check_kernel_wiring.py     # 内核插件 / 调度 / 可观测接线
```


# Content Crew 技术架构分析

## 一、产品概述

Content Crew 是一个基于多 Agent 协作的内容创作系统，通过 4 个专职 AI Agent（策划、写作、审稿、优化）组成流水线，将一个主题自动生成为高质量文章。

提供两种使用方式：
- **CLI 模式**（`main.py`）：全自动流水线，一行命令出稿
- **Web UI 模式**（`app.py`）：分步可控，用户可审阅每个阶段的输出并决定下一步

---

## 二、系统架构

```
┌─────────────────────────────────────────────────┐
│                  Frontend (SPA)                  │
│            templates/index.html                  │
│     SSE 实时事件流 + fetch API 调用              │
└─────────────────┬───────────────────────────────┘
                  │ HTTP / SSE
┌─────────────────▼───────────────────────────────┐
│              Flask Web Server                    │
│                  app.py                          │
│  ┌─────────────────────────────────────────┐    │
│  │          State Machine                  │    │
│  │  planning → plan_done → writing →       │    │
│  │  draft_done → reviewing → review_done → │    │
│  │  optimizing → complete                  │    │
│  └─────────────────────────────────────────┘    │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐      │
│  │ Thread 1 │  │ Thread 2 │  │ Thread N │      │
│  │ (Runner) │  │ (Runner) │  │ (Runner) │      │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘      │
│       │ Queue        │ Queue       │ Queue       │
└───────┼──────────────┼─────────────┼────────────┘
        │              │             │
┌───────▼──────────────▼─────────────▼────────────┐
│              Agent Layer                         │
│   agents/base.py  (BaseAgent 基类)               │
│   ┌──────────┐ ┌──────────┐ ┌──────────┐       │
│   │ Planner  │ │  Writer  │ │ Reviewer │       │
│   │  Agent   │ │  Agent   │ │  Agent   │       │
│   └──────────┘ └──────────┘ └──────────┘       │
│   ┌──────────┐                                   │
│   │Optimizer │   prompts/*.txt (System Prompts)  │
│   │  Agent   │                                   │
│   └──────────┘                                   │
└─────────────────────┬───────────────────────────┘
                      │ OpenAI-Compatible API
┌─────────────────────▼───────────────────────────┐
│         阿里百炼 DashScope (qwen-plus)           │
│    https://dashscope.aliyuncs.com/compatible-mode│
└─────────────────────────────────────────────────┘
```

---

## 三、核心模块分析

### 3.1 Agent 层（agents/）

| 文件 | 职责 | 输入 | 输出 |
|------|------|------|------|
| `base.py` | 基类：封装 LLM 调用、加载 prompt | user_message | LLM 文本响应 |
| `planner.py` | 分析主题，生成结构化大纲 | topic, requirements | Markdown 大纲 |
| `writer.py` | 撰写/修改文章 | outline, style / draft, feedback | Markdown 文章 |
| `reviewer.py` | 审查文章质量，输出评分和意见 | draft, outline | JSON（verdict/score/feedback） |
| `optimizer.py` | 最终润色优化 | article | Markdown 成品 |

**设计模式**：模板方法 + 继承。`BaseAgent.run()` 统一处理 LLM 调用，子类只定义业务方法和 prompt 文件。

### 3.2 Web 服务层（app.py）

- **状态机驱动**：任务有明确的状态流转（planning → plan_done → writing → ...）
- **线程模型**：每个 Agent 步骤在独立 daemon 线程中执行
- **SSE 推送**：通过 `queue.Queue` 将线程内事件实时推给前端
- **分步控制**：`/api/task/<id>/action` 接受用户指令（write/review/revise/optimize/replan 等）

### 3.3 前端（templates/index.html）

- 单文件 SPA，无构建工具依赖
- 左右分栏布局：左侧输入 + 流水线状态 + 日志，右侧 Agent 输出面板
- SSE（EventSource）实时接收后端事件
- 每个 Agent 完成后动态渲染操作按钮

### 3.4 CLI 模式（main.py）

- `Orchestrator` 类编排完整流水线
- 内置审稿反馈循环（最多 2 轮修改）
- 终端彩色输出

---

## 四、优点分析

### ✅ 1. Agent 抽象设计简洁有效

`BaseAgent` 只做两件事：加载 prompt、调 LLM。子类只需声明 `prompt_file` 和业务方法。扩展新 Agent 只需：新建 `agents/xxx.py` + `prompts/xxx.txt`，零模板代码。

### ✅ 2. Prompt 与代码分离

System Prompt 放在独立的 `.txt` 文件中，非开发人员也能调整 Agent 行为，无需改 Python 代码。便于 A/B 测试不同 prompt 策略。

### ✅ 3. 分步可控的交互设计

Web UI 不是一键自动跑完，而是每步暂停等用户确认。用户可以：
- 不满意大纲 → 重新生成
- 跳过审稿 → 直接优化
- 审稿不通过 → 手动决定修改还是强行继续

这比全自动流水线更实用，给了用户对内容质量的掌控权。

### ✅ 4. 双入口复用 Agent 层

CLI（`main.py`）和 Web UI（`app.py`）共享同一套 Agent 实现，避免逻辑分叉。

### ✅ 5. SSE 实时反馈

使用 Server-Sent Events 而非轮询，用户能实时看到 Agent 的工作状态，体验流畅。SSE 相比 WebSocket 更简单，适合单向推送场景。

### ✅ 6. 状态机清晰

任务状态流转明确（`planning → plan_done → writing → draft_done → ...`），`api_action()` 中每个操作都校验当前状态是否允许，不会出现跳步乱序。

### ✅ 7. LLM 供应商可替换

使用 OpenAI-compatible API 格式，通过 `.env` 配置 `AI_API_BASE` 和 `AI_MODEL`，可以无代码改动切换到任意兼容供应商（OpenAI、阿里百炼、DeepSeek、Ollama 等）。

---

## 五、问题分析

### 🔴 安全问题

#### 5.1 路径穿越漏洞

**文件**：`app.py` — `api_article()`

```python
filepath = Path(__file__).parent / "output" / filename
```

`filename` 直接来自 URL 参数，攻击者可传入 `../../.env` 读取 API Key。仅校验了后缀是 `.md`，未校验路径是否在 `output/` 目录内。

**修复建议**：使用 `Path(filename).name` 去除路径分隔符，并用 `resolve().relative_to()` 二次验证。

#### 5.2 XSS 风险

**文件**：`templates/index.html` — `renderReview()`

审稿 Agent 返回的 `strengths`、`issues`、`feedback` 字段直接通过模板字符串拼入 HTML（`innerHTML`），未做转义。如果被审查的文章中包含 `<script>` 或 `<img onerror=...>`，LLM 可能将其原样回显在审稿结果中，导致 XSS。

**修复建议**：所有 LLM 输出在 `innerHTML` 前必须经过 HTML 转义。

#### 5.3 Reviewer 解析失败时默认 "pass"

**文件**：`agents/reviewer.py`

当 LLM 返回的 JSON 解析失败时，fallback 是 `{"verdict": "pass", "score": 7}`。这是 fail-open 设计，意味着任何解析错误都会跳过审稿。

**修复建议**：fallback 改为 `"verdict": "revise"`（fail-safe）。

---

### 🟠 代码复用问题

#### 5.4 五个 Runner 函数高度重复

**文件**：`app.py` — `run_plan`、`run_write`、`run_review`、`run_revise`、`run_optimize`

五个函数共享完全相同的骨架：

```python
task = task_store[task_id]
try:
    emit(log...)
    client, model = get_client(...)
    agent = XxxAgent(client, model)
    result = agent.xxx(...)
    task[key] = result
    task["state"] = new_state
    emit(result...)
except Exception as e:
    emit(error...)
task["queue"].put("STEP_DONE")
```

只有 Agent 类型、调用方法、存储 key 不同。应抽取为一个通用 `run_step()` 函数。

#### 5.5 `save_output` 逻辑重复

同样的文件保存逻辑（创建目录、时间戳、安全文件名、写入）分别在 `app.py` 的 `run_optimize` 和 `main.py` 的 `save_output` 中各写了一遍。

#### 5.6 OpenAI 客户端创建逻辑重复 3 处

`app.py` 的 `get_client()`、`main.py` 的 `Orchestrator.__init__`、以及默认 model 字符串 `"qwen-plus"` 分散在 `app.py`、`main.py`、`agents/base.py` 三个文件中。

---

### 🟠 效率问题

#### 5.7 `task_store` 内存泄漏

任务只进不出。每个任务持有大量文本（大纲、初稿、终稿）和 Queue 对象。长期运行后内存无限增长。

**修复建议**：添加 `created_at` 时间戳，定期清理过期任务（如 1 小时 TTL）。

#### 5.8 每个步骤都重新创建 OpenAI 客户端

`get_client()` 在每个 Runner 中被调用，每次创建新的 `OpenAI()` 实例。OpenAI SDK 内部维护 HTTP 连接池，重复创建会浪费 TCP+TLS 握手。

**修复建议**：每个任务创建一次 client，缓存在 task dict 中。

#### 5.9 Prompt 文件每次实例化都从磁盘读取

`BaseAgent._load_prompt()` 在每次 `__init__` 时读文件。Web 模式下每个步骤都创建新 Agent 实例，导致同一个 prompt 文件被反复读取。

**修复建议**：添加类级别的 prompt 缓存（dict 或 `lru_cache`）。

#### 5.10 `addLog()` 使用 `innerHTML +=`

前端日志追加使用 `innerHTML +=`，浏览器会将整个日志 DOM 序列化为字符串、拼接新内容、再重新解析。随着日志条数增长，性能从 O(n) 退化到 O(n²)。

**修复建议**：改用 `insertAdjacentHTML('beforeend', ...)` 或 `appendChild()`。

#### 5.11 Queue 替换引发竞态

`start_step()` 直接替换 `task["queue"] = queue.Queue()`。如果上一个 SSE 连接仍在旧 queue 上 `get()`，它将永远收不到 `STEP_DONE`，挂起直到 300 秒超时。

**修复建议**：替换前向旧 queue 发送 `STEP_DONE` 信号。

---

### 🟡 架构 / 工程化问题

#### 5.12 状态和事件类型使用裸字符串

状态（`"plan_done"`、`"draft_done"`）和事件类型（`"log"`、`"result"`、`"error"`）散布在代码各处，没有常量定义。拼写错误无法被 linter 或运行时捕获。

#### 5.13 无认证机制

Web 服务无任何认证。任何人可以创建任务、消耗 LLM token。Task ID 仅 8 位 UUID，可被枚举。

#### 5.14 requirements.txt 缺少 Flask

`flask` 是核心依赖，但未列入 `requirements.txt`。

#### 5.15 无日志系统

后端没有使用 Python `logging` 模块，异常只通过 SSE 推给前端。服务端无法事后排查问题。

#### 5.16 CLI 与 Web 的流水线逻辑各自维护

`main.py` 的 `Orchestrator.run()` 和 `app.py` 的状态机+Runner 实现了语义相同的流水线，但代码完全独立。修改一处不会同步到另一处。

---

## 六、架构改进建议

| 优先级 | 改进项 | 工作量 | 收益 |
|--------|--------|--------|------|
| P0 | 修复路径穿越漏洞 | 3 行 | 安全 |
| P0 | 修复 XSS：转义 LLM 输出 | 10 行 | 安全 |
| P0 | Reviewer fallback 改为 revise | 1 行 | 安全 |
| P1 | 抽取通用 `run_step()` 消除 5 个重复函数 | 中 | 可维护性 |
| P1 | Task TTL 清理机制 | 小 | 内存安全 |
| P1 | Client 缓存（每 task 一个） | 小 | 性能 |
| P1 | Prompt 缓存（类级别） | 小 | 性能 |
| P2 | 状态/事件常量化 | 小 | 可维护性 |
| P2 | 抽取共享 `save_output` 和 client 工厂 | 小 | 代码复用 |
| P2 | `addLog` 改用 `insertAdjacentHTML` | 1 行 | 前端性能 |
| P2 | 添加 `flask` 到 requirements.txt | 1 行 | 工程规范 |
| P3 | 统一 CLI/Web 流水线定义 | 大 | 架构一致性 |
| P3 | 添加认证（API Key 或 Basic Auth） | 中 | 安全 |
| P3 | 接入 Python logging | 中 | 可观测性 |

---

## 七、总结

Content Crew 作为一个 MVP 原型，架构设计有明确的优点：**Agent 抽象干净、Prompt 与代码分离、分步可控的交互设计、LLM 供应商可替换**。这些都是好的工程决策。

主要风险集中在三个方面：
1. **安全**：路径穿越、XSS、fail-open 审稿——这些在部署前必须修复
2. **代码复用**：Runner 函数和 save/client 逻辑的重复，会随功能增长变成维护负担
3. **运行时健壮性**：内存泄漏、Queue 竞态、无日志——这些在长期运行时会暴露

如果定位为个人工具或内部原型，当前架构完全够用。如果要对外服务，P0 和 P1 项必须优先处理。

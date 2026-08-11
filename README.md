# AI Test Platform

[![Release](https://img.shields.io/github/v/release/junjun687/ai-test-platform?display_name=tag)](https://github.com/junjun687/ai-test-platform/releases)
[![License](https://img.shields.io/github/license/junjun687/ai-test-platform)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](backend/pyproject.toml)
[![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=111)](frontend/package.json)

> **把 PRD 转成可执行测试：功能用例 → BDD → 多执行器 → 证据 → 修复 PR**

面向 AI 驱动测试交付的全栈控制平台，将需求解析、功能用例、可执行规格、自动化执行、证据治理和代码修复串成一条可审计链路。

平台提供 React 管理控制台、FastAPI 控制面、独立任务 Worker，以及 Hercules、Playwright Agent、Appium、API 和单元测试等执行适配器。默认配置使用安全的 contract stub，不会在未启用时调用浏览器、移动设备或外部 LLM。

![AI Test Platform 控制台](docs/assets/ai-test-platform-console.jpg)

## 核心能力

- **需求到用例**：上传 PRD、DOCX、PDF 等需求材料，生成并复核结构化功能用例。
- **用例到执行**：从功能用例派生 BDD 或其他可执行规格，执行 preflight、批量派发和重试。
- **多执行器路由**：支持 Hercules、Playwright Agent CLI/MCP、Appium、API Direct、Unit Runner 和 contract stub。
- **证据与结果治理**：统一收集 JUnit、截图、视频、网络日志、trace 和执行产物，支持断言复核与失败分类。
- **审批与风险控制**：内置 RBAC、风险评估、审批流、审计日志和租户隔离。
- **代码修复闭环**：在受控 worktree 中应用补丁，创建 GitHub PR/GitLab MR，同步 Webhook、远端检查和合并门禁。
- **CI/CD 与可观测性**：提供 commit status 回写、批次报告、运行态探针、系统指标和告警。

## 系统结构

```text
React + Vite console
        |
        v
FastAPI control plane ---- SQLAlchemy ---- MySQL / SQLite
        |                       |
        |                       +---- audit / governance / metadata
        v
Execution worker
        |
        +---- Hercules / Playwright Agent / Appium
        +---- API Direct / Unit Runner / contract stubs
        +---- artifacts / evidence / code repair providers
```

主要技术栈：

| 层级 | 技术 |
| --- | --- |
| 前端 | React 19、TypeScript、Vite 7、React Router |
| API | Python 3.12+、FastAPI、Pydantic |
| 数据 | SQLAlchemy 2、Alembic、MySQL 8；本地可使用 SQLite |
| Worker | Python 独立进程，可选内嵌 worker |
| 测试 | Pytest、Node.js test runner、JSON Schema validation |

## 快速启动

### 前置条件

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- Node.js 20+
- npm 10+

以下步骤使用 SQLite，适合本地体验，不需要安装 MySQL。

### 1. 启动后端

```bash
git clone git@github.com:junjun687/ai-test-platform.git
cd ai-test-platform/backend

uv sync --extra dev
export DATABASE_URL='sqlite+pysqlite:///./dev.db'
uv run alembic upgrade head
uv run uvicorn ai_test_platform.main:app --host 127.0.0.1 --port 8000 --reload
```

后端启动后可访问：

- Swagger UI：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/healthz>
- 数据库就绪检查：<http://127.0.0.1:8000/readyz>
- 运行态与安全检查：<http://127.0.0.1:8000/api/v1/runtimez>

### 2. 启动前端

打开第二个终端：

```bash
cd ai-test-platform/frontend
npm ci
npm run dev
```

访问 <http://127.0.0.1:5173/>。开发环境下，Vite 会将 `/api`、`/healthz` 和 `/readyz` 代理到 `http://127.0.0.1:8000`。

### 3. 启动 Worker

创建执行任务后，需要 Worker 消费队列。打开第三个终端：

```bash
cd ai-test-platform/backend
export DATABASE_URL='sqlite+pysqlite:///./dev.db'
uv run ai-test-platform-worker --worker-id local-worker
```

只处理当前待执行任务并退出：

```bash
uv run ai-test-platform-worker --once --max-jobs 10
```

也可以设置 `EMBEDDED_WORKER_ENABLED=true`，让 API 进程启动内嵌 Worker；共享环境仍建议使用独立进程。

## 配置

后端通过环境变量或 `backend/.env` 读取配置。可从示例开始：

```bash
cd backend
cp .env.example .env
```

示例中的 `REPLACE_WITH_*`、`YOUR_*` 和 `CHANGEME` 都会被识别为占位符，不会启用真实外部能力。

| 配置 | 默认行为 | 用途 |
| --- | --- | --- |
| `DATABASE_URL` | 未配置 | SQLAlchemy 数据库连接；本地可用 SQLite，部署建议 MySQL |
| `ARTIFACT_ROOT` | `./artifacts` | 执行产物和证据文件根目录 |
| `AUTH_REQUIRED` | `false` | 是否要求受保护 API 必须认证 |
| `AUTH_DEV_HEADERS_ENABLED` | `true` | 是否信任本地开发用身份 Header |
| `EMBEDDED_WORKER_ENABLED` | `false` | 是否在 API 进程内运行 Worker |
| `TESTCASE_LLM_API_KEY` | 未配置 | 启用真实 LLM 功能用例生成 |
| `HERCULES_ENABLED` | `false` | 启用 Hercules CLI 适配器 |
| `PLAYWRIGHT_AGENT_ENABLED` | `false` | 启用 Playwright Agent CLI 适配器 |
| `CODE_REPAIR_SECRET_MAP_JSON` | 未配置 | 解析代码仓库 token 的 `secret_ref` 映射 |

完整配置项见 [backend/.env.example](backend/.env.example) 和 [backend settings](backend/src/ai_test_platform/settings.py)。

## 身份与安全

本地开发默认允许以下 Header：

```text
X-Actor: user:qa_lead
X-Actor-Roles: qa_lead,executor
```

这是一种开发模式，`/runtimez` 会显示安全警告。共享或生产环境至少应设置：

```bash
export AUTH_REQUIRED=true
export AUTH_DEV_HEADERS_ENABLED=false
```

然后配置 Bearer token 或 OIDC。不要将 LLM key、数据库密码、Git provider token 或 Webhook secret 写入仓库；代码修复凭据应通过环境变量或 `secret_ref` 注入。

## 执行器

所有外部执行器默认关闭，未启用时使用与真实返回结构一致的 contract stub，便于开发控制面和验证数据链路。

### Hercules

```bash
export HERCULES_ENABLED=true
export HERCULES_COMMAND='uv run testzeus-hercules'
export HERCULES_CLI_CWD='../testzeus-hercules'
export HERCULES_LLM_MODEL_API_KEY='...'
```

### Playwright Agent CLI

```bash
export PLAYWRIGHT_AGENT_ENABLED=true
export PLAYWRIGHT_AGENT_COMMAND='npx -y @playwright/cli'
export PLAYWRIGHT_AGENT_TIMEOUT_SECONDS=300
```

更完整的执行器配置和真实环境验证流程见 [backend/README.md](backend/README.md) 与 [真实环境验证手册](docs/runbooks/real-environment-validation.md)。

## 验证与测试

运行后端测试：

```bash
cd backend
uv run pytest -q
```

运行前端测试和生产构建：

```bash
cd frontend
npm test
npm run build
```

校验 JSON Schema、示例和必需文档：

```bash
uv run --project backend python scripts/validate_contracts.py
```

## 仓库结构

```text
backend/        FastAPI、业务服务、Worker、数据库迁移和后端测试
frontend/       React 管理控制台及前端测试
schemas/        平台资源与执行协议的 JSON Schema
examples/       与 Schema 对应的请求、结果和策略示例
docs/           ADR、设计、契约、规则、检查清单和运行手册
scripts/        契约校验、真实环境启动和 smoke test 工具
```

## 文档导航

- [后端开发与运行](backend/README.md)
- [前端开发与运行](frontend/README.md)
- [架构与实现计划](docs/design/engineering-implementation-plan.md)
- [数据库设计](docs/design/database-design.md)
- [多执行器扩展设计](docs/design/multi-executor-expansion.md)
- [代码修复 Git Provider 契约](docs/contracts/code-repair-git-provider.md)
- [审批与风险策略](docs/rules/risk-approval-policy.md)
- [项目开发规范](docs/runbooks/PROJECT_DEVELOPMENT_STANDARD.zh-CN.md)

平台协议的可执行定义位于 `schemas/`，配套样例位于 `examples/`。修改协议时应同步更新 Schema、示例、消费代码和契约测试。

## 开源许可证

本项目采用 [Apache License 2.0](LICENSE)。Copyright 2026 junjun687。

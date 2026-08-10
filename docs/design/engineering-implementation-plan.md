# 工程实现规划

## 目标

把前五阶段沉淀的契约，落成一个可开发、可迁移、可审计的测试平台工程骨架。当前阶段只做工程规划，不进入业务功能实现。

## 设计原则

- Contract first，`schemas/` 仍然是接口和数据边界的事实来源。
- MySQL 作为系统事实库，业务状态和审计日志都落入 MySQL。
- 大体积证据文件不进 MySQL，只存元数据、hash 和存储位置。
- 版本化优先，测试用例、编译结果、执行结果都以不可变版本保存。
- 审计优先，审批、路由、失败分诊、配置变更都必须留痕。
- 执行器隔离，平台只编排，不把执行逻辑散落在 API 层。

## 技术选型

### 后端

- Python 3.12
- FastAPI
- Pydantic v2
- SQLAlchemy 2.0
- Alembic
- pytest

### 数据层

- MySQL 8.0
- InnoDB
- `utf8mb4`
- 关键业务表使用 `JSON` 列保存契约原文，核心查询字段单独列化

### 证据存储

- 本地开发环境先用文件系统
- 生产环境通过对象存储适配层接入 MinIO 或 S3

### 异步任务

- 第一版使用 MySQL 任务表 + worker 轮询
- 后续如果吞吐上升，再替换为消息队列，不改领域模型

### 认证与授权

- 认证层预留 OIDC/JWT 接入
- 授权在服务内做 RBAC 和审批门禁

## 系统架构

```mermaid
flowchart LR
  UI[Admin Console]
  API[FastAPI Control Plane]
  DB[(MySQL 8.0)]
  Store[(Artifact Storage)]
  Worker[Background Workers]
  Herc[Hercules Adapter]
  Appium[Appium Adapter]
  Unit[Unit Runner Adapter]
  CI[CI/CD Adapter]

  UI --> API
  API --> DB
  API --> Store
  API --> Worker
  Worker --> DB
  Worker --> Store
  Worker --> Herc
  Worker --> Appium
  Worker --> Unit
  Worker --> CI
```

## 仓库结构

```text
ai-test-platform/
  backend/
    pyproject.toml
    src/ai_test_platform/
      api/
      application/
      domain/
      infrastructure/
      adapters/
      workers/
      main.py
      settings.py
    tests/
    alembic/
  docs/
  schemas/
  examples/
  scripts/
```

### 模块分层

- `api`：REST 接口、鉴权、参数校验、OpenAPI。
- `application`：用例编排、事务边界、命令和查询。
- `domain`：实体、值对象、策略、领域事件。
- `infrastructure`：MySQL 仓储、文件存储、外部服务客户端。
- `adapters`：Hercules、Appium、unit runner、CI/CD 的执行适配器。
- `workers`：编译、执行、解析、分诊、通知等后台任务。

## 领域边界

### 用例管理

- 维护测试用例版本、断言、自动化候选和审核状态。
- 结构化测试用例与 BDD 编译结果分开存。

### 运行编排

- 负责环境预检、数据预检、风险评估、审批检查、执行器路由和任务投递。
- 不直接执行测试，只生成和调度任务。

### 结果治理

- 负责 JUnit 解析、证据索引、断言复核、失败分类、修复建议和 dry-run 结果。

### 治理控制

- 负责 RBAC、审批、审计、风险策略和配置变更追踪。

## API 轮廓

第一版先覆盖控制面资源，不开放执行器内部细节：

- `POST /api/v1/requirement-sources`
- `POST /api/v1/requirement-sources/upload`
- `GET /api/v1/requirement-sources/{source_id}`
- `POST /api/v1/requirement-sources/{source_id}/generate-functional-cases`
- `POST /api/v1/functional-cases`
- `GET /api/v1/functional-cases/{functional_case_id}`
- `POST /api/v1/executable-specs`
- `GET /api/v1/executable-specs/{spec_id}`
- `POST /api/v1/executable-specs/{spec_id}/compile`
- `POST /api/v1/test-cases`
- `GET /api/v1/test-cases/{case_id}`
- `POST /api/v1/test-cases/{case_id}/compile`
- `POST /api/v1/risk-evaluations`
- `POST /api/v1/approval-requests`
- `POST /api/v1/approval-requests/{approval_id}/decisions`
- `POST /api/v1/execution-runs`
- `GET /api/v1/execution-runs/{run_id}`
- `GET /api/v1/execution-runs/{run_id}/artifacts`
- `GET /api/v1/executor-route-decisions/{route_id}`
- `GET /api/v1/audit-events`
- `GET /api/v1/ci/integrations`

`/api/v1/test-cases/*` 保留为旧结构化用例兼容入口；新主线以需求源生成的 `functional_case` 派生 `executable_spec`，再进入编译和执行。

## 里程碑

### M1：工程骨架

- 建立 backend 包结构、配置系统、日志、健康检查。
- 接入 MySQL 和 Alembic。
- 打通基础测试和 contract validation。

### M2：核心资产

- 落地测试用例、断言、BDD 编译和环境/数据模型。
- 建立版本化和查询 API。

### M3：治理控制

- 落地风险策略、RBAC、审批流和审计日志。
- 形成可执行前的门禁链路。

### M4：执行编排

- 接入 Hercules、Appium、unit runner 和 CI/CD 路由。
- 建立运行记录、证据索引和任务状态机。

### M5：结果治理

- 落地断言复核、失败分类、修复建议和 dry-run。
- 形成可回归的报告和证据链。

## 完成标准

- 所有公开 API 都有契约和测试。
- 所有业务状态变更都能在 MySQL 中追溯。
- 所有高风险动作都必须经过审批或被阻断。
- 所有运行结果都能回溯到用例版本、环境、数据和证据。

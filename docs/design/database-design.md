# MySQL 数据库设计

## 设计目标

MySQL 是平台的系统事实库，用来承载测试用例版本、执行记录、审批记录、审计日志和执行器路由。大文件证据不直接入库，只保存 metadata、hash 和存储路径。

## 表设计原则

- 每张业务表必须有主键、`created_at`、`updated_at`。
- 可变业务表增加 `deleted_at` 和 `row_version`。
- 表名统一使用 snake_case，字段也使用 snake_case。
- 业务 ID 使用可读字符串，例如 `case_id`、`run_id`、`approval_id`。
- 内部主键使用 `BIGINT UNSIGNED`，业务唯一键单独加唯一索引。
- 契约 payload 使用 `JSON` 列保留原始内容，避免频繁拆表。

## 逻辑模型

```mermaid
erDiagram
  requirement_sources ||--o{ functional_test_cases : generates
  requirement_sources ||--o{ functional_case_generation_runs : records
  functional_test_cases ||--o{ executable_specs : derives
  executable_specs ||--o{ execution_runs : executes
  test_case_versions ||--o{ test_case_assertions : has
  test_case_versions ||--o{ bdd_compilations : compiles
  test_case_versions ||--o{ execution_runs : executes
  execution_runs ||--o{ execution_run_artifacts : stores
  execution_runs ||--o{ evidence_assets : collects
  execution_runs ||--o{ assertion_reviews : reviews
  failure_classifications ||--o{ repair_suggestions : suggests
  risk_evaluations ||--o{ approval_requests : requires
  approval_requests ||--o| approval_decisions : decides
  execution_runs ||--o{ audit_events : traces
  executors ||--o{ executor_route_decisions : routes
```

## 核心表

| 表 | 作用 | 关键索引 |
|---|---|---|
| `requirement_sources` | PRD、需求说明、接口文档、原型等需求源 | `uniq(source_id)`，`idx(source_type, created_at)` |
| `functional_case_generation_runs` | 每次从需求源生成功能用例的原始输出、覆盖矩阵和待确认项 | `uniq(generation_id)`，`idx(source_id, created_at)`，`idx(status, created_at)` |
| `functional_test_cases` | 从需求源生成的功能测试用例主库，不绑定具体执行器 | `uniq(functional_case_id, version)`，`idx(source_id, created_at)`，`idx(requirement_id, review_status)` |
| `executable_specs` | 从功能用例派生出的 UI/API/移动端/单元等可执行规格 | `uniq(spec_id)`，`idx(functional_case_id, channel)`，`idx(executor, status)` |
| `test_case_versions` | 结构化用例的不可变版本 | `uniq(case_id, version)`，`idx(requirement_id, test_point_id)`，`idx(review_status, risk_level)` |
| `test_case_assertions` | 用例断言明细 | `idx(case_version_id)` |
| `bdd_compilations` | BDD 编译结果和特征文件元数据 | `idx(case_version_id, compile_status)`，`idx(feature_hash)` |
| `env_profiles` | 执行环境配置 | `uniq(env_id)`，`idx(app_type, executor)` |
| `data_bundles` | 测试数据包和账号池绑定 | `uniq(data_bundle_id)`，`idx(scope, data_type)` |
| `executors` | 执行器注册信息 | `uniq(executor_name)`，`idx(status)` |
| `executor_supported_types` | 执行器可路由的用例类型 | `idx(executor_id, case_type)` |
| `executor_route_decisions` | 路由决策记录 | `uniq(route_id)`，`idx(case_id, case_type)`，`idx(selected_executor, decision)` |
| `risk_evaluations` | 风险策略输出 | `uniq(evaluation_id)`，`idx(resource_type, resource_id)`，`idx(decision, created_at)` |
| `approval_requests` | 审批请求 | `uniq(approval_id)`，`idx(trace_id)`，`idx(resource_type, resource_id)`，`idx(status, created_at)` |
| `approval_decisions` | 审批决策 | `uniq(decision_id)`，`idx(approval_id)`，`idx(decided_at)` |
| `execution_runs` | 执行运行头记录 | `uniq(run_id)`，`idx(case_id, status, created_at)`，`idx(trace_id)` |
| `execution_run_artifacts` | JUnit、HTML、截图、视频、日志元数据 | `idx(run_id, artifact_type)` |
| `evidence_assets` | 单步证据索引 | `idx(run_id, case_id, evidence_type)`，`idx(hash)` |
| `assertion_reviews` | 断言复核结果 | `idx(run_id, case_id)`，`idx(status)` |
| `failure_classifications` | 失败分类结果 | `uniq(run_id, case_id)`，`idx(primary_category, confidence)` |
| `repair_suggestions` | 自动修复建议和 dry-run 状态 | `uniq(suggestion_id)`，`idx(run_id, case_id, status)` |
| `repair_applications` | 审批和 dry-run 通过后的修复应用准备记录 | `uniq(application_id)`，`idx(run_id, status, created_at)`，`idx(suggestion_id, created_at)` |
| `audit_events` | 追加式审计日志 | `uniq(event_id)`，`idx(trace_id, created_at)`，`idx(actor, created_at)`，`idx(resource_type, resource_id)` |
| `principal_roles` / `roles` / `permissions` | RBAC 授权模型 | `idx(principal_id, role_id)`，`idx(role_id, permission_id)` |
| `ci_cd_integrations` | CI/CD 集成配置 | `uniq(integration_id)`，`idx(provider, trigger)` |
| `job_queue` | MySQL 任务队列 | `idx(status, run_at)`，`idx(job_type, priority)`，`idx(lock_owner, locked_at)` |

## 关键字段约定

- `payload_json`：保存原始契约内容，例如结构化用例、审批请求或执行结果原文。
- `metadata_json`：保存非核心扩展字段，例如执行器返回的附加信息。
- `trace_id`：跨审批、执行、审计和报告链路的统一追踪号。
- `status`：所有状态机字段必须枚举化，不允许自由文本。
- `row_version`：乐观锁字段，避免并发写覆盖。
- `functional_case_id`：功能用例主键，只表达业务测试场景，不表达执行器实现。
- `executable_spec_id`：可执行规格主键，是后续编译、执行、worker 调度的首选入口。

## 事务边界

- 创建或更新用例版本时，`test_case_versions` 与 `test_case_assertions` 必须同事务提交。
- 创建审批请求和风险评估引用关系时必须同事务提交。
- 执行结束时，`execution_runs`、`execution_run_artifacts`、`evidence_assets`、`audit_events` 要么都写入成功，要么都回滚。
- 审批决策写入后不能原地修改，只能追加新记录或更新状态字段。

## 索引策略

- 高频检索字段优先建立组合索引，而不是单列索引。
- 面向列表页的查询以 `status + created_at` 为主。
- 面向追踪链的查询以 `trace_id`、`run_id`、`case_id` 为主。
- `audit_events` 未来可能按月分区，但第一版先保持简单。

## 备份与归档

- 业务表按日增量备份，审计表和运行表保留更长周期。
- 大体积证据文件走对象存储生命周期策略。
- 历史执行记录只保留元数据在 MySQL，原文件可归档到冷存储。

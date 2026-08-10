# 第一阶段：蓝图和数据契约

## 目标

第一阶段只解决一件事：把用例生成、BDD 编译、执行调度、报告解析、证据归档、审批策略之间的接口定死。后续第二阶段开始写 BDD compiler 和执行服务时，不再重新定义字段。

## 交付物

| 交付物 | 文件 | 用途 |
|---|---|---|
| 结构化测试用例 schema | `schemas/test_case.schema.json` | 承接测试用例生成 Skill 的输出 |
| Agent 角色 schema | `schemas/agent_role.schema.json` | 定义平台多 agent 角色的输入、输出、边界和失败策略 |
| 需求源上传请求 schema | `schemas/requirement_source_upload_request.schema.json` | 接收 PRD、需求说明、接口文档、原型等上传文件 |
| 功能用例生成请求 schema | `schemas/functional_case_generation_request.schema.json` | 从需求源异步生成功能测试用例 |
| BDD 生成规范 | `docs/contracts/bdd-generation-spec.md` | 定义 JSON 用例如何变成 `.feature` |
| 已入库测试用例 BDD 编译请求 schema | `schemas/test_case_bdd_compile_request.schema.json` | 控制面按 `case_id/version/env_id/data_bundle_ids` 编译旧结构化用例 |
| 可执行规格 BDD 编译请求 schema | `schemas/executable_spec_bdd_compile_request.schema.json` | 控制面按 `executable_spec_id` 编译可执行规格 |
| 环境配置 schema | `schemas/env_profile.schema.json` | 定义执行环境、浏览器、证据和风险策略 |
| 测试数据 schema | `schemas/data_bundle.schema.json` | 定义账号池、seed、mock、清理策略 |
| Hercules 请求 schema | `schemas/hercules_run_request.schema.json` | 定义执行器启动输入 |
| Hercules 结果 schema | `schemas/hercules_run_result.schema.json` | 定义执行器完成后的标准输出 |
| JUnit 解析 schema | `schemas/junit_parse_result.schema.json` | 定义 JUnit XML 解析后的机器结果 |
| 证据 manifest schema | `schemas/evidence_manifest.schema.json` | 定义截图、视频、日志等证据索引 |
| 执行记录 schema | `schemas/execution_run.schema.json` | 定义平台 run record |
| 审批策略 schema | `schemas/approval_policy.schema.json` | 定义风险动作的 allow/approval/block |
| Agent 角色契约 | `docs/contracts/agent-role-contracts.md` | 参考 agency-agents 后沉淀平台内角色分工 |

## 阶段边界

第一阶段不实现：

- BDD compiler。
- Hercules Adapter 真正执行。
- JUnit XML 真正解析。
- UI 报告页面。
- 审批工作流后端。

第一阶段要保证：

- 所有 JSON schema 可解析。
- 示例 JSON 能通过对应 schema。
- 文档中字段口径一致。
- 后续模块能以这些契约为输入和输出。

## 契约流向

```text
test_case.json
  -> BDD compiler
  -> login.feature
  -> hercules_run_request.json
  -> Hercules Adapter
  -> hercules_run_result.json
  -> junit_parse_result.json
  -> execution_run.json
  -> evidence_manifest.json
```

Agent role contract 作为横向治理契约，约束以上每个步骤中 agent 的输入、输出、禁止事项、人工门禁和失败策略。

工程实现主线以 `requirement_source -> functional_test_case -> executable_spec -> execution_run` 为准；`test_case -> bdd_compilation` 保留为兼容旧结构化用例的入口，不作为后续执行调度的首选入口。

## 质量门槛

- 用例必须有 `case_id`、`requirement_id`、`test_point_id`。
- 自动化用例必须至少有一个 `expected_results`。
- BDD 中每个 `Then` 必须能映射到断言。
- 环境必须声明是否允许写入、删除、支付、生产访问。
- 敏感数据必须使用 `secret_ref:`，不能明文进入用例或 feature。
- Hercules 结果不能只返回 HTML 路径，必须有 JUnit XML 和证据根目录。

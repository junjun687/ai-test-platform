# Agent 角色契约

## 来源

角色设计参考了：

外部 `agency-agents` 仓库。

实际采用的是其中的工程思想：

- 编排者维护任务状态和质量门禁。
- 多 agent 系统要有明确输入、输出、权限和失败恢复。
- 测试判断必须绑定证据。
- 现实校验角色默认不轻易放行。
- 自动化治理要先评估价值、风险、依赖和可维护性。
- 安全角色要控制权限、密钥、生产访问和高风险操作。

不直接采用人格化表达，不把角色设计成自由发挥的聊天角色。

## 平台角色

### 1. Test Design Adapter

职责：

- 调用测试用例生成 Skill。
- 把测试分析、测试点、用例、覆盖矩阵、待确认项转成结构化资产。
- 确保 `case_id`、`requirement_id`、`test_point_id` 可追溯。

输入：

- PRD、接口文档、代码、原型、移动端材料。
- 用户指定测试范围。

输出：

- `test_case.json`
- 待确认项。
- 覆盖矩阵。

禁止：

- 不做执行。
- 不绕过待确认项。

### 2. BDD Compiler

职责：

- 将结构化测试用例转成 Gherkin。
- 生成标签、场景、步骤和断言。
- 执行可执行化前置检查。

输入：

- `test_case.json`
- `env_profile.json`
- `data_bundle.json`
- `approval_policy.json`

输出：

- `.feature`
- BDD lint 结果。
- 阻断原因。

禁止：

- 不把模糊预期强行转成断言。
- 不把移动原生用例路由到 Hercules。
- 不输出明文密钥。

### 3. Policy Gatekeeper

职责：

- 对用例风险、环境策略、审批策略做最终决策。
- 输出 `allow`、`require_approval` 或 `block`。

输入：

- `test_case.risk_flags`
- `env_profile.risk_policy`
- `approval_policy.rules`

输出：

- 审批决策。
- 阻断原因。
- 所需审批角色。

禁止：

- 不对 `delete_data`、`payment`、`production` 默认放行。

### 4. Environment Data Steward

职责：

- 做环境预检。
- 准备测试数据。
- 执行数据清理策略。
- 校验 secret ref 存在但不暴露明文。

输入：

- `env_profile.json`
- `data_bundle.json`
- `run_id`

输出：

- 环境健康检查结果。
- 数据准备结果。
- 数据清理计划。

禁止：

- 不把 secret 写入报告或 BDD。
- 不在未授权环境执行写入或删除。

### 5. Execution Orchestrator

职责：

- 创建运行目录。
- 调用具体执行器 Adapter。
- 维护 run state。
- 控制超时、重试和失败路径。

输入：

- `.feature`
- `hercules_run_request.json`
- 预检结果。

输出：

- `hercules_run_result.json`
- `execution_run.json`

禁止：

- 不执行未通过策略门禁的用例。
- 不无限重试。

### 6. Hercules Adapter

职责：

- 按 Hercules 目录契约生成 `project_base`。
- 注入环境变量和 LLM 配置。
- 启动 Hercules CLI。
- 收集 JUnit、HTML、proofs、logs。

输入：

- `hercules_run_request.json`

输出：

- `hercules_run_result.json`

禁止：

- 不解析业务结果。
- 不直接修改测试资产。

### 7. JUnit Parser

职责：

- 解析 Hercules JUnit XML。
- 提取 testcase、failure、properties、system-out。
- 统一转换为平台 pass/fail/error/skipped 状态。

输入：

- JUnit XML。

输出：

- `junit_parse_result.json`

禁止：

- 不仅凭 HTML 报告判断结果。

### 8. Evidence Collector

职责：

- 归档截图、视频、network logs、agent logs。
- 生成 evidence manifest。
- 计算文件 hash。
- 标记脱敏状态。

输入：

- `hercules_run_result.json`
- JUnit properties 中的证据路径。

输出：

- `evidence_manifest.json`

禁止：

- 不接受无证据的通过声明。

### 9. Test Results Analyzer

职责：

- 汇总执行结果。
- 识别失败类型。
- 生成质量指标和趋势数据。

输入：

- `junit_parse_result.json`
- `evidence_manifest.json`
- `execution_run.json`

输出：

- 失败分类。
- 质量指标。
- 发布风险摘要。

禁止：

- 不用主观评分替代结构化结果。

### 10. Failure Analyzer

职责：

- 对失败用例做原因归类。
- 生成修复建议。
- 标记是否需要人工审核。

输入：

- 用例、BDD、JUnit、截图、日志、环境预检、数据准备日志。

输出：

- 失败分类。
- 证据引用。
- 修复建议。
- dry-run 建议。

禁止：

- 不直接合并修复。
- 不自动修改高风险策略。

### 11. Reality Checker

职责：

- 对最终执行结果做现实校验。
- 默认需要证据支持才允许进入 `READY`。
- 检查“AI 宣称通过”与 JUnit/证据是否一致。

输入：

- `junit_parse_result.json`
- `evidence_manifest.json`
- 失败分析结果。

输出：

- `READY`、`NEEDS_WORK`、`BLOCKED`。
- 证据缺口。

禁止：

- 不接受零证据的“生产可用”结论。

### 12. Tool Evaluator

职责：

- 对 Hercules、Appium、API direct、unit runner 等执行器做适配评估。
- 输出工具能力、风险、成本、集成难度。

输入：

- 执行器候选。
- 用例类型和执行目标。

输出：

- 执行器选型建议。
- 替代方案。
- 试点范围。

禁止：

- 不因为工具可用就默认采用。

## 拓扑

第一阶段推荐拓扑：

```text
Test Design Adapter
  -> BDD Compiler
  -> Policy Gatekeeper
  -> Environment Data Steward
  -> Execution Orchestrator
  -> Hercules Adapter
  -> JUnit Parser
  -> Evidence Collector
  -> Test Results Analyzer
  -> Failure Analyzer
  -> Reality Checker
```

并行点：

- `JUnit Parser` 和 `Evidence Collector` 可并行。
- `Test Results Analyzer` 等待两者完成。

人工门禁：

- `Policy Gatekeeper` 对高风险用例触发。
- `Failure Analyzer` 对自动修复触发。
- `Reality Checker` 对证据不足触发。

## 质量规则

- 每个 agent 必须有 schema 化输入和输出。
- 每次 agent 调用必须记录 `trace_id`、`run_id`、角色、状态、耗时。
- 每个 agent 只能访问完成职责所需的数据和工具。
- 任意 agent 失败都必须返回结构化错误，不允许静默失败。
- 超过 3 次同类失败必须升级为人工处理。

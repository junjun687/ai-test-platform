# 第二阶段：用例生成到 BDD 编译

## 阶段边界

第二阶段只处理：

```text
function-case Skill 输出
  -> 标准化结构
  -> 用例仓库记录
  -> 自动化候选筛选
  -> BDD compile request
  -> BDD feature
  -> Gherkin lint
```

第二阶段不处理：

- Hercules 启动。
- 执行结果解析。
- 证据归档。
- 失败分析。
- 自动修复。

这些属于第三阶段以后。

## 交付物

| 交付物 | 文件 |
|---|---|
| Skill 输出适配规则 | `docs/contracts/testcase-skill-adapter.md` |
| 需求源生成功能用例请求 schema | `schemas/functional_case_generation_request.schema.json` |
| 测试用例仓库设计 | `docs/design/testcase-repository.md` |
| 离线 BDD 编译请求 schema | `schemas/bdd_compile_request.schema.json` |
| 已入库测试用例 BDD 编译请求 schema | `schemas/test_case_bdd_compile_request.schema.json` |
| BDD 编译结果 schema | `schemas/bdd_compile_result.schema.json` |
| Gherkin lint 规则 | `docs/rules/gherkin-lint-rules.md` |
| Gherkin lint 结果 schema | `schemas/gherkin_lint_result.schema.json` |
| 自动化候选筛选 schema | `schemas/automation_candidate_decision.schema.json` |

## 处理流程

```text
1. Requirement Source Generator
   输入 requirement_source + functional_case_generation_request.json
   输出 raw function-case Skill output

2. Skill Output Adapter
   输入 raw function-case Skill output
   输出 function_case_skill_output.json

3. Test Case Repository
   输入 function_case_skill_output.json
   输出 testcase_repository_record.json

4. Automation Candidate Filter
   输入 testcase_repository_record.json
   输出 automation_candidate_decision.json

5. BDD Compiler
   输入 bdd_compile_request.json 或 test_case_bdd_compile_request.json
   输出 bdd_compile_result.json + feature_text

6. Gherkin Linter
   输入 feature_text
   输出 gherkin_lint_result.json
```

## 关键原则

- Skill 输出不是直接执行输入，必须标准化。
- 用例仓库记录是事实源，BDD 是派生产物。
- 只有 `automation_candidate=true` 且审批策略未阻断的用例才能进入 BDD 编译。
- BDD 编译不能补业务事实，只能用已有字段和明确 hint。
- Gherkin lint 发现 blocker 时，不进入第三阶段。
- HTTP 控制面编译已入库测试用例时，只传 `case_id/version/env_id/data_bundle_ids/options`；完整上下文仍由 MySQL 事实库加载。

## 状态流

```text
generated
  -> repository_recorded
  -> automation_screened
  -> bdd_compiled
  -> lint_passed
  -> executable_candidate
```

阻断状态：

- `needs_clarification`
- `not_automation_candidate`
- `policy_blocked`
- `lint_blocked`

# 第三阶段：Hercules 执行闭环

## 阶段边界

第三阶段只处理：

```text
bdd_compile_result.feature_text
  -> Hercules project_base
  -> test_data
  -> env injection
  -> Hercules Adapter request/result
  -> JUnit parser request
  -> evidence collection request
  -> run summary
```

第三阶段不处理：

- 断言二次复核。
- failure classifier。
- expected/actual/evidence 抽取。
- 自动修复建议。
- 审批流实现。

这些属于第四阶段和第五阶段。

## 交付物

| 交付物 | 文件 |
|---|---|
| 可执行规格 BDD 编译请求 | `schemas/executable_spec_bdd_compile_request.schema.json` |
| Hercules Adapter 设计 | `docs/design/hercules-adapter-design.md` |
| project_base 目录契约 | `docs/contracts/hercules-project-base.md` |
| 环境注入计划 | `docs/design/env-injection-plan.md` |
| test_data 生成规则 | `docs/rules/test-data-generation.md` |
| run summary 设计 | `docs/design/run-summary.md` |
| project manifest schema | `schemas/hercules_project_manifest.schema.json` |
| env injection schema | `schemas/env_injection_plan.schema.json` |
| test data manifest schema | `schemas/test_data_manifest.schema.json` |
| parser/collection request schema | `schemas/junit_parser_request.schema.json`、`schemas/evidence_collection_request.schema.json` |
| run summary schema | `schemas/run_summary.schema.json` |

## 处理流程

```text
0. Executable Spec BDD Compiler
   输入 executable_spec_id + executable_spec_bdd_compile_request.json
   输出 bdd_compile_result.json + executable_spec.compiled_artifact

1. Project Builder
   输入 bdd_compile_result.json
   输出 hercules_project_manifest.json

2. Test Data Builder
   输入 data_bundle.json
   输出 test_data_manifest.json

3. Env Injection Planner
   输入 env_profile.json + hercules_run_request.json
   输出 env_injection_plan.json

4. Hercules Adapter
   输入 hercules_run_request.json + project_base
   输出 hercules_run_result.json

5. Result Handoff
   输入 hercules_run_result.json
   输出 junit_parser_request.json + evidence_collection_request.json

6. Run Summary Builder
   输入 Hercules 结果、JUnit 解析结果、证据 manifest
   输出 run_summary.json
```

## 质量门槛

- `project_base/input/test.feature` 必须来自第二阶段的 `feature_text`。
- `test_data` 只能写入脱敏后的 data bundle 描述和文件引用。
- 密钥只允许以 secret ref 进入 env injection plan。
- Adapter request 必须有 timeout。
- Adapter result 必须包含 JUnit XML、HTML、proofs、logs 的路径或明确错误。
- 第三阶段只负责“执行产物收集”，不判断失败根因。

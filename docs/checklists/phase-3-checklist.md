# 第三阶段完成检查清单

## 文档

- [x] 第三阶段设计说明存在。
- [x] Hercules Adapter 设计存在。
- [x] project_base 目录契约存在。
- [x] 环境变量注入计划存在。
- [x] test_data 生成规则存在。
- [x] run summary 设计存在。

## Schema

- [x] `executable_spec_bdd_compile_request.schema.json`
- [x] `hercules_project_manifest.schema.json`
- [x] `env_injection_plan.schema.json`
- [x] `test_data_manifest.schema.json`
- [x] `junit_parser_request.schema.json`
- [x] `evidence_collection_request.schema.json`
- [x] `run_summary.schema.json`

## Examples

- [x] 可执行规格 BDD 编译请求示例。
- [x] Hercules project manifest 示例。
- [x] env injection plan 示例。
- [x] test data manifest 示例。
- [x] JUnit parser request 示例。
- [x] evidence collection request 示例。
- [x] run summary 示例。

## Validation

- [x] JSON 语法校验通过。
- [x] 示例对 schema 校验通过。
- [x] 第三阶段样例链路一致性校验通过。

## 下一阶段入口

第四阶段从以下任务开始：

```text
run_summary.json
  -> assertion review
  -> failure classifier
  -> expected/actual/evidence
  -> failure report
```

# 第四阶段完成检查清单

## 文档

- [x] 第四阶段设计说明存在。
- [x] 断言复核规则存在。
- [x] 失败分类规则存在。
- [x] expected/actual/evidence 抽取规则存在。
- [x] 失败报告设计存在。
- [x] 修复建议和 dry-run 流程存在。

## Schema

- [x] `assertion_review_result.schema.json`
- [x] `failure_classification_result.schema.json`
- [x] `expected_actual_evidence.schema.json`
- [x] `failure_report.schema.json`
- [x] `repair_suggestion.schema.json`
- [x] `dry_run_request.schema.json`
- [x] `dry_run_result.schema.json`

## Examples

- [x] 失败 run summary 示例。
- [x] 失败 JUnit 解析示例。
- [x] 断言复核结果示例。
- [x] 失败分类结果示例。
- [x] expected/actual/evidence 示例。
- [x] 失败报告示例。
- [x] 修复建议示例。
- [x] dry-run 请求示例。
- [x] dry-run 结果示例。

## Validation

- [x] JSON 语法校验通过。
- [x] 示例对 schema 校验通过。
- [x] 第四阶段失败路径链路一致性校验通过。

## 下一阶段入口

第五阶段从以下任务开始：

```text
failure_report + repair_suggestion
  -> approval workflow
  -> RBAC
  -> audit log
  -> multi-executor expansion
```

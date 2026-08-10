# 第四阶段：断言复核与失败分诊

## 阶段边界

第四阶段只处理：

```text
run_summary.json
  -> assertion review
  -> failure classifier
  -> expected/actual/evidence extraction
  -> failure report
  -> repair suggestion
  -> dry-run request/result contract
```

第四阶段不处理：

- 用例审核流。
- RBAC。
- 审计日志。
- Appium Adapter。
- 单元/白盒执行 Adapter。
- CI/CD 集成。
- 真正合并修复。

这些属于第五阶段以后。

## 交付物

| 交付物 | 文件 |
|---|---|
| 断言复核规则 | `docs/rules/assertion-review.md` |
| 失败分类规则 | `docs/rules/failure-classifier.md` |
| expected/actual/evidence 抽取规则 | `docs/rules/expected-actual-evidence.md` |
| 失败报告设计 | `docs/design/failure-report.md` |
| 修复建议与 dry-run 流程 | `docs/rules/repair-suggestion-dry-run.md` |
| 第四阶段 schema | `schemas/assertion_review_result.schema.json` 等 |

## 处理流程

```text
1. Assertion Reviewer
   输入 test_case + junit_parse_result + evidence_manifest
   输出 assertion_review_result

2. Failure Classifier
   输入 run_summary + junit_parse_result + evidence
   输出 failure_classification_result

3. Evidence Extractor
   输入断言、失败消息、证据路径
   输出 expected_actual_evidence

4. Failure Reporter
   输入复核、分类、证据抽取
   输出 failure_report

5. Repair Advisor
   输入 failure_report
   输出 repair_suggestion

6. Dry-run Planner
   输入 repair_suggestion
   输出 dry_run_request / dry_run_result
```

## 核心原则

- 断言复核使用二值结果，不使用 1-5 分。
- LLM 判断必须标记为 `llm_judged=true`。
- 所有失败结论必须有证据引用。
- 修复建议默认 `requires_review=true`。
- dry-run 只验证建议是否可行，不合并变更。
- 高风险修复不进入自动 dry-run。


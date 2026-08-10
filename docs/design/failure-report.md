# 失败报告设计

## 目标

失败报告用于人工定位和后续修复建议。它不是审批流，也不是缺陷系统。

## 输入

- `assertion_review_result.json`
- `failure_classification_result.json`
- `expected_actual_evidence.json`

## 输出

```text
schemas/failure_report.schema.json
```

## 内容

- 失败摘要。
- 失败分类。
- 影响范围。
- expected / actual / evidence。
- 置信度。
- 建议下一步。

## 状态

- `needs_triage`
- `ready_for_fix_suggestion`
- `inconclusive`

## 规则

- 没有 evidence 不能进入 `ready_for_fix_suggestion`。
- 分类置信度低于 0.5 时进入 `inconclusive`。
- 报告只描述事实，不自动创建缺陷。


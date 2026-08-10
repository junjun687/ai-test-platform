# Expected / Actual / Evidence 抽取规则

## 目标

把失败从自然语言描述转成可复核的结构化事实。

## 输入

- 断言复核结果。
- JUnit failure message。
- system-out。
- evidence manifest。
- 原始测试用例。

## 输出

```text
schemas/expected_actual_evidence.schema.json
```

## 字段

- `expected`：来自测试用例或断言。
- `actual`：来自 JUnit、页面文本、URL、network log 或 agent log。
- `evidence_refs`：证据 ID。
- `gap`：差异说明。

## 规则

- `expected` 必须能追溯到 `test_case.assertions` 或 `expected_results`。
- `actual` 不能凭空生成，必须说明来源。
- 截图语义由 LLM 判断时必须标记 `llm_judged=true`。
- 证据不足时输出 `inconclusive`，不能编造 actual。


# 断言复核规则

## 目标

对第三阶段执行产物做二次复核，降低 AI Agent 自判误差。

## 输入

- `test_case.json`
- `junit_parse_result.json`
- `evidence_manifest.json`
- `run_summary.json`

## 输出

```text
schemas/assertion_review_result.schema.json
```

## 复核来源

优先级：

```text
确定性断言 > JUnit failure/error > evidence 路径存在性 > LLM 辅助判断
```

## 状态

- `passed`
- `failed`
- `inconclusive`

## 规则

- 每个结构化断言必须生成一条复核结果。
- 如果 JUnit 失败但没有可用证据，结果为 `inconclusive`，并输出证据缺口。
- 如果 evidence manifest 缺失关键证据，不能标记为 `passed`。
- LLM 只能辅助解释实际页面语义，不得覆盖确定性断言结果。


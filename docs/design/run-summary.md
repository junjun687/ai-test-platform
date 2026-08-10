# Run Summary 设计

## 目标

`run_summary.json` 是第三阶段的阶段性汇总。它只描述执行和产物，不做失败根因判断。

## 输入

- `hercules_run_result.json`
- `junit_parse_result.json`
- `evidence_manifest.json`
- `execution_run.json`

## 输出

```text
schemas/run_summary.schema.json
```

## 状态规则

| 来源 | 规则 |
|---|---|
| Hercules timeout | `timeout` |
| Hercules error | `error` |
| JUnit errors > 0 | `error` |
| JUnit failures > 0 | `failed` |
| JUnit passed | `passed` |
| JUnit 不存在 | `error` |

## 不做的事

- 不判断产品缺陷。
- 不生成修复建议。
- 不修改用例。
- 不审批重试。

这些进入第四阶段。


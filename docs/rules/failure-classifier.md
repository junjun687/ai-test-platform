# 失败分类规则

## 目标

把失败归入可操作类别，避免只有“执行失败”的低价值结论。

## 输出

```text
schemas/failure_classification_result.schema.json
```

## 分类

| 分类 | 含义 |
|---|---|
| `product_bug` | 产品缺陷 |
| `test_case_issue` | 用例步骤或预期错误 |
| `assertion_issue` | 断言过宽、过窄、不可判断 |
| `locator_issue` | 元素定位或页面结构变化 |
| `test_data_issue` | 测试数据缺失或状态不满足 |
| `environment_issue` | 环境或依赖不可用 |
| `permission_issue` | 权限不足或策略阻断 |
| `model_tool_issue` | LLM、工具调用或 JSON 输出异常 |
| `flaky_timing_issue` | 偶发等待、异步加载、超时 |
| `executor_issue` | Hercules、Playwright、依赖异常 |
| `unknown` | 证据不足 |

## 置信度

- `0.80 - 1.00`：证据强，可直接进入报告。
- `0.50 - 0.79`：需要人工复核。
- `< 0.50`：标记 `unknown` 或 `inconclusive`。

## 规则

- 分类必须引用 evidence id。
- 不允许无证据分类为 `product_bug`。
- 如果环境健康检查失败，优先考虑 `environment_issue`。
- 如果 JUnit XML 缺失，优先考虑 `executor_issue` 或 `model_tool_issue`。


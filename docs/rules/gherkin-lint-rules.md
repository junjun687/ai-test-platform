# Gherkin Lint 规则

## 目标

Gherkin lint 用来判断 `.feature` 是否足够明确、可执行、可审计。

## 严重级别

- `blocker`：阻断进入第三阶段。
- `warning`：允许进入下一步，但必须提示。
- `info`：辅助改进。

## 规则

| 规则ID | 级别 | 说明 |
|---|---|---|
| `GL001` | blocker | 缺少 `@case_id` |
| `GL002` | blocker | 缺少 `@executor` |
| `GL003` | blocker | 缺少 `@env` |
| `GL004` | blocker | 没有 `Scenario` |
| `GL005` | blocker | 没有 `Then` 断言 |
| `GL006` | blocker | 出现明文 `password/token/cookie/authorization` |
| `GL007` | blocker | 高风险标签为 `payment/delete_data/production` 但审批不是 `required` 或 `blocked` |
| `GL008` | blocker | `@type=mobile_native` 且 `@executor=hercules` |
| `GL101` | warning | 断言包含“正常”“正确”“符合预期”但没有具体条件 |
| `GL102` | warning | UI 步骤缺少可识别控件文本或字段名 |
| `GL103` | warning | API 步骤缺少 method 或 path |
| `GL104` | warning | 缺少测试数据绑定 |
| `GL201` | info | Scenario 名称过长 |
| `GL202` | info | 标签顺序不规范 |

## 输出

输出符合：

```text
schemas/gherkin_lint_result.schema.json
```

## 通过条件

没有 `blocker` 即为 `passed=true`。

有 `warning` 时仍可进入第三阶段，但需要在执行前报告给用户或审核人。


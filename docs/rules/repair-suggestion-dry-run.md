# 修复建议与 Dry-run 流程

## 目标

让 AI 生成可审查的修复建议，并通过 dry-run 验证建议是否可行。

## 实现边界

- 当前结果治理链路已经覆盖 JUnit 解析、断言复核、失败分类、修复建议和 dry-run 编排，但主体仍是规则和模板驱动，不是端到端的智能闭环。
- LLM 主要用于补充解释和结构化生成，不承担最终判定的唯一来源。
- PR provider 只对 `local`、`github`、`gitlab` 提供具体实现；其他 provider 会显式返回 `unsupported_pull_request_provider`，不会生成离线伪 PR/merge/status 记录，避免把未接入的外部 provider 误展示为闭环成功。

## 输出

```text
schemas/repair_suggestion.schema.json
schemas/dry_run_request.schema.json
schemas/dry_run_result.schema.json
```

## 修复建议类型

| 类型 | 说明 |
|---|---|
| `bdd_update` | 改写 BDD 步骤 |
| `assertion_update` | 修改或增强断言 |
| `data_update` | 补充数据准备或替换数据包 |
| `env_update` | 调整环境配置 |
| `wait_strategy_update` | 增加明确等待条件 |
| `sandbox_helper_update` | 增加 Python sandbox helper |
| `no_auto_fix` | 不建议自动修复 |

## 默认策略

- `requires_review=true`。
- 高风险用例不自动 dry-run。
- dry-run 只能生成验证请求，不合并修复。

## Dry-run 通过条件

- 修复建议能应用到临时副本。
- Gherkin lint 无 blocker。
- `test_env_execute` 会校验审批、非生产环境、非移动执行上下文、执行器计划、数据包状态和风险策略；该 dry-run 不派发真实执行 worker，也不触碰移动设备。
- dry-run 结果必须记录证据。

## 批准后的应用准备

- 修复建议经过审批且最近一次 dry-run 通过后，可以创建 `repair_applications`。
- `repair_applications` 记录补丁预览、审批、dry-run、worker command 和证据引用。
- `applied=false` 表示只完成受控应用准备，不代表已合并测试资产。
- 对 BDD、断言和等待策略类修复，可以从 `repair_applications` 生成新的 `executable_spec` 草案。
- 草案必须重新编译和后续审核，不覆盖原始 `executable_spec`。
- 草案验证会编译新的 `executable_spec`，并可创建一个验证 run；默认不自动派发 worker。
- 真正写入测试资产必须由后续 adapter 或人工补丁流程显式执行。

## 不允许

- 自动修改生产环境。
- 自动审批支付、删除、权限变更。
- 自动合并测试资产。

# 风险策略引擎

## 目标

把用例风险、环境策略、审批策略、修复建议风险合并成一个可执行决策。

## 输入

- `test_case.risk_flags`
- `env_profile.risk_policy`
- `approval_policy.rules`
- `repair_suggestion.risk`

## 输出

```text
schemas/risk_policy_evaluation.schema.json
```

## 决策

- `allow`
- `require_approval`
- `block`

## 规则

- `payment` 默认 `block`。
- `delete_data` 默认 `block`。
- `production` 默认 `block`，除非是单独审批的只读巡检。
- `security_scan` 默认 `require_approval`。
- `python_sandbox` 默认 `require_approval`。
- 环境策略可以把 `allow` 降级成 `require_approval` 或 `block`，不能反向升级。


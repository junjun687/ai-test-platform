# 审核流设计

## 目标

审核流用于控制高风险用例、修复建议、生产只读巡检、安全扫描和自定义脚本执行。

## 输入

```text
schemas/approval_request.schema.json
```

## 输出

```text
schemas/approval_decision.schema.json
```

## 可审核对象

- `test_case`
- `repair_suggestion`
- `dry_run_execute`
- `security_scan`
- `production_readonly`
- `executor_config_change`

## 状态

- `requested`
- `approved`
- `rejected`
- `expired`
- `cancelled`

## 规则

- 审批人必须具备对应 RBAC 角色。
- 审批必须引用风险策略计算结果。
- 审批结果必须写入审计日志。
- 审批只授权指定对象和指定环境，不做泛化授权。


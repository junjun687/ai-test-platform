# 审计日志模型

## 目标

审计日志记录所有影响安全、权限、执行和测试资产变更的动作。

## 输出

```text
schemas/audit_log_event.schema.json
```

## 必须记录

- 风险策略计算。
- 审批请求。
- 审批决策。
- 执行器路由。
- 环境配置变更。
- 修复建议创建。
- dry-run 请求和结果。
- 敏感日志查看。

## 规则

- 审计日志不可修改，只能追加。
- 每条日志必须有 `event_id`、`trace_id`、`actor`、`action`、`resource`、`created_at`。
- 涉及 secret 的字段必须脱敏。


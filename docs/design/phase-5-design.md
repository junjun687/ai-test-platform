# 第五阶段：权限、审核和多执行器

## 阶段边界

第五阶段处理：

```text
failure_report + repair_suggestion
  -> approval workflow
  -> RBAC
  -> risk policy engine
  -> audit log
  -> executor registry
  -> executor route decision
  -> Appium / Unit runner / CI-CD contracts
```

第五阶段仍不实现：

- 真实审批系统 UI。
- 真实 Appium 执行。
- 生产环境执行。

本阶段只定义可实现的契约和治理边界。

## 交付物

| 交付物 | 文件 |
|---|---|
| 审核流 | `docs/design/approval-workflow.md` |
| RBAC | `docs/rules/rbac-policy.md` |
| 风险策略引擎 | `docs/rules/risk-policy-engine.md` |
| 审计日志 | `docs/design/audit-log.md` |
| 多执行器扩展 | `docs/design/multi-executor-expansion.md` |
| Appium Adapter | `docs/contracts/appium-adapter.md` |
| 单元/白盒执行器 | `docs/contracts/unit-whitebox-adapter.md` |
| CI/CD 集成 | `docs/contracts/ci-cd-integration.md` |

## 处理流程

```text
1. Risk Policy Engine
   输入 test_case / repair_suggestion / env_profile / approval_policy
   输出 risk_policy_evaluation

2. RBAC Check
   输入 actor + action + resource + rbac_policy
   输出 allow / deny

3. Approval Workflow
   输入 approval_request
   输出 approval_decision

4. Audit Logger
   记录策略计算、审批、执行器路由、配置变更

5. Executor Router
   输入 case type、automation level、registry、environment
   输出 executor_route_decision

6. Adapter / Integration Boundary
   Appium 仍只固定请求/结果契约；unit runner 在存在 `unit_request.command` 时执行本地 subprocess；CI/CD gate 可生成并回写 provider 状态，缺少外部 provider 能力时记录本地状态 artifact。
```

## 质量门槛

- 所有高风险动作必须有审批决策。
- 所有审批和拒绝都必须写审计日志。
- 所有执行器必须先注册，再路由。
- Appium 只承接 `mobile_native`。
- 单元/白盒执行器只承接 `unit`、`integration` 或白盒覆盖场景。
- CI/CD 只能触发已通过前置门禁的 suite。

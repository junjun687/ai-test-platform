# 风险与审批策略

## 目标

AI 执行测试必须先过风险策略。策略结果决定用例能否进入执行队列。

## 风险标记

| risk flag | 含义 | 默认决策 |
|---|---|---|
| `read_only` | 只读 UI/API 检查 | allow |
| `write_data` | 新增或修改测试数据 | require_approval |
| `delete_data` | 删除数据 | block |
| `payment` | 支付、扣费、提现 | block |
| `permission_change` | 权限、角色、组织变更 | require_approval |
| `production` | 生产环境访问 | block |
| `security_scan` | 安全扫描或攻击流量 | require_approval |
| `python_sandbox` | 执行自定义 Python 脚本 | require_approval |

## 决策语义

- `allow`：可自动执行。
- `require_approval`：审批通过后执行。
- `block`：默认禁止执行，需要修改用例、环境或策略。

## 审批角色

| 场景 | 角色 |
|---|---|
| 写数据 | `release_owner` 或 `env_admin` |
| 权限变更 | `release_owner` |
| 安全测试 | `security_approver` |
| Python sandbox 提权 | `env_admin` |
| 生产只读巡检 | `release_owner` + `security_approver` |

## 环境策略叠加

最终决策需要同时看：

- 用例 `risk_flags`。
- 环境 `risk_policy`。
- 审批策略 `approval_policy`。

例如：

- 用例是 `write_data`，但环境 `allow_write=false`，最终为 `block`。
- 用例是 `read_only`，环境允许只读，最终为 `allow`。
- 用例是 `security_scan`，策略是 `require_approval`，审批通过后才执行。

## 第一阶段默认策略

参考：

```text
examples/default.approval_policy.json
```


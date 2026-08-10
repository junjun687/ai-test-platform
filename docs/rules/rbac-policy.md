# RBAC 权限模型

## 角色

- `test_designer`
- `reviewer`
- `executor`
- `env_admin`
- `security_approver`
- `release_owner`
- `admin`

## 动作

- `create_test_case`
- `review_test_case`
- `compile_bdd`
- `request_execution`
- `approve_execution`
- `approve_repair`
- `approve_security_scan`
- `approve_production_readonly`
- `manage_environment`
- `manage_executor`
- `view_sensitive_logs`

## 资源

- `test_case`
- `bdd_feature`
- `execution_run`
- `repair_suggestion`
- `environment`
- `executor`
- `audit_log`

## 输出

RBAC 策略符合：

```text
schemas/rbac_policy.schema.json
```

## 原则

- 最小权限。
- 审批权和执行权分离。
- 查看敏感日志单独授权。
- 生产环境相关动作不能由普通 executor 授权。


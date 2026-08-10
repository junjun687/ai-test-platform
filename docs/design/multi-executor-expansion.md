# 多执行器扩展设计

## 目标

把执行能力从 Hercules 扩展到 Appium、API direct、unit runner，同时保持统一路由和统一结果模型。

## 执行器注册

符合：

```text
schemas/executor_registry.schema.json
```

## 路由结果

符合：

```text
schemas/executor_route_decision.schema.json
```

## 路由规则

| 用例类型 | 执行器 |
|---|---|
| `ui` | `hercules` |
| `api` | `hercules` 或 `api_direct` |
| `mobile_web` | `hercules` |
| `mobile_native` | `appium` |
| `unit` | `unit_runner` |
| `integration` | `unit_runner` 或 `api_direct` |
| `security` | `hercules` |
| `sql` | `hercules` |

## 规则

- 未注册执行器不能被路由。
- 禁用执行器不能被路由。
- 路由结果必须写审计日志。
- 路由不执行测试，只输出决策。

## 工程落地状态

当前后端已落地第一版执行器边界：

- API 创建 `execution_runs` 后只写运行记录和 `job_queue`，不直接执行测试。
- Worker 从 `job_queue` 领取 `execution_run_execute` 任务，更新运行状态，调用 adapter registry。
- Adapter 入口为 `backend/src/ai_test_platform/adapters/execution.py`。
- Worker 入口为 `backend/src/ai_test_platform/workers/execution.py`。

当前 adapter 是真实执行和 contract stub 混合实现：

| 执行器 | Adapter | 产物 |
|---|---|---|
| `hercules` | `hercules_cli`（启用时）/ `hercules_contract_stub` | JUnit XML、HTML report |
| `appium` | `appium_simulated` | JUnit XML、Appium request/result、截图、视频、设备日志 |
| `unit_runner` | `unit_runner_subprocess`（存在 `unit_request.command` 时）/ `unit_runner_contract_stub` | JUnit XML、stdout/stderr、unit trace、coverage report |
| `api_direct` | `api_direct_http`（存在 `api_request` 时）/ `api_direct_contract_stub` | JUnit XML、network log、API response |
| `manual` | `manual_contract_stub` | JUnit XML、manual log |

Contract stub / simulated adapter 的目的不是替代真实执行器，而是固定 worker 和 adapter 的边界，并在缺少真实外设时提供可重复的契约回退：

- `ExecutionAdapterRequest` 是 worker 给执行器的统一输入。
- `ExecutionAdapterResult` 是执行器回传给 worker 的统一输出。
- `ExecutionRunArtifact` 由 worker 统一落库，adapter 只返回产物路径、hash 和 metadata。
- 当前 Appium 默认使用 `appium_simulated`，不启动真机/模拟器，但会生成 `appium_run_request.json`、`appium_run_result.json`、device log、截图和视频占位证据。
- 真实 Appium 接入时只替换对应 adapter，不改 API、路由和队列表。

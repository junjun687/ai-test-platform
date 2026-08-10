# BDD/Gherkin 生成规范

## 输入

BDD compiler 的输入是符合 `schemas/test_case.schema.json` 的结构化测试用例。

必须字段：

- `case_id`
- `requirement_id`
- `test_point_id`
- `title`
- `type`
- `priority`
- `preconditions`
- `steps`
- `expected_results`
- `data_requirements`
- `environment_requirements`
- `risk_flags`

## 输出

输出是 Hercules 或其他执行器可消费的 `.feature` 文件。

每个 `.feature` 必须包含：

- 标签区。
- `Feature`。
- 一个或多个 `Scenario`。
- 清晰的 `Given/When/Then`。

## 标签规范

每个 scenario 必须生成以下标签：

```gherkin
@case_id=TC-LOGIN-001
@requirement_id=REQ-LOGIN-001
@test_point_id=TP-LOGIN-001
@priority=P1
@type=ui
@executor=hercules
@env=web_test_env
@risk=low
@approval=auto
```

标签含义：

| 标签 | 来源 | 说明 |
|---|---|---|
| `case_id` | `case_id` | 用例追溯 |
| `requirement_id` | `requirement_id` | 需求追溯 |
| `test_point_id` | `test_point_id` | 测试点追溯 |
| `priority` | `priority` | 执行优先级 |
| `type` | `type` | UI/API/移动端/白盒等 |
| `executor` | `executor_hint` 或路由结果 | 执行器 |
| `env` | `environment_requirements[0]` | 默认执行环境 |
| `risk` | `risk_level` | 风险等级 |
| `approval` | 审批策略计算结果 | `auto`、`required` 或 `blocked` |

## 语句生成规则

### Given

`preconditions` 转成 `Given/And`。

环境类前置条件应具体化：

```gherkin
Given the user is on "https://test.example.com/login"
```

测试数据类前置条件应绑定 data bundle：

```gherkin
And test data "normal_user_account" is available
```

### When

`steps` 转成 `When/And`。

要求：

- 每一步只表达一个动作。
- 避免“完成登录”“操作成功”这类复合动作。
- UI 操作写清目标控件的业务含义或可见文本。
- API 操作写清 method、path、payload。

### Then

`expected_results` 和 `assertions` 转成 `Then/And`。

要求：

- 每个 `Then/And` 必须可验证。
- 不使用“正常”“正确”“符合预期”作为唯一断言。
- 关键业务结果至少有一个确定性断言。

## 路由规则

| `type` | 默认执行器 | 说明 |
|---|---|---|
| `ui` | `hercules` | Web E2E |
| `api` | `hercules` 或 `api_direct` | `api_direct` 在存在 `api_request` 时走真实 HTTP adapter |
| `mobile_web` | `hercules` | 通过 `RUN_DEVICE` 模拟 |
| `mobile_native` | `appium` | 后续阶段实现 |
| `unit` | `unit_runner` | 存在 `unit_request.command` 时走真实 subprocess adapter |
| `integration` | `api_direct` 或 `unit_runner` | 由场景决定 |
| `security` | `hercules` | Hercules `sec_nav_agent` |
| `sql` | `hercules` | Hercules `sql_nav_agent` |

## 阻断规则

命中以下任一情况，不生成可执行 `.feature`，而是输出待确认项：

- 缺少执行环境。
- 缺少必要测试数据。
- `expected_results` 无法转成可验证断言。
- `risk_flags` 包含 `payment`、`delete_data`、`production` 且未审批。
- 用例中出现明文密码、token、cookie。
- 移动原生用例却被路由到 Hercules。

## 输出示例

参考：

```text
examples/login.case.json
examples/login.feature
```

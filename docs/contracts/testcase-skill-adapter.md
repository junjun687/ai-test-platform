# function-case Skill 输出适配规则

## 目标

把测试用例生成 Skill 的输出标准化为平台可消费的数据结构。

来源 Skill 默认使用仓库内的 `docs/contracts/testcase-skill-adapter.md` 作为本地技能说明；如需覆盖，可通过 `TESTCASE_SKILL_PATH` 指向其他相对路径或绝对路径。

## 标准化输出

输出必须符合：

```text
schemas/function_case_skill_output.schema.json
```

核心对象：

- `requirements`
- `test_points`
- `test_cases`
- `coverage_matrix`
- `open_questions`
- `automation_candidates`

## 映射规则

| Skill 输出字段 | 平台字段 |
|---|---|
| 需求ID | `requirements[].requirement_id` |
| 测试点ID | `test_points[].test_point_id` |
| 用例编号 | `test_cases[].case_id` |
| 用例名称 | `test_cases[].title` |
| 前置条件 | `test_cases[].preconditions` |
| 用例步骤 | `test_cases[].steps` |
| 预期结果 | `test_cases[].expected_results` |
| 用例类型 | `test_cases[].type` |
| 用例等级 | `test_cases[].priority` |
| 自动化建议 | `automation_candidates[].recommendation` |
| 自动化层级 | `automation_candidates[].automation_level` |
| 待确认项 | `open_questions[]` |

## 质量门槛

标准化后必须满足：

- 每条用例有 `case_id`。
- 每条用例至少关联一个 `requirement_id` 和 `test_point_id`。
- 每条自动化候选用例至少有一个预期结果。
- 待确认项不能丢失。
- 涉及移动端、白盒、接口、安全、性能时保留原始测试类型。

## 阻断规则

以下情况输出 `needs_clarification`：

- 用例步骤为空。
- 预期结果为空。
- 缺少前置数据且不能从环境配置推断。
- 需求和测试点无法建立映射。
- 自动化建议为“可自动化”，但缺少可判断断言。

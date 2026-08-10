# 测试用例仓库设计

## 目标

测试用例仓库是第二阶段的事实源。BDD feature 是从仓库记录派生出来的，不直接作为主数据维护。

## 记录模型

仓库记录符合：

```text
schemas/testcase_repository_record.schema.json
```

包含：

- `record_id`
- `case_id`
- `version`
- `source`
- `status`
- `test_case`
- `traceability`
- `history`
- `derived_artifacts`

## 版本规则

- 同一 `case_id` 可以有多个版本。
- 修改步骤、预期结果、数据要求、风险标记时必须增加版本。
- 修改标签、描述、备注时可以不增加主版本，但要记录 history。
- BDD 编译时绑定明确的 `case_id + version`。

## 状态规则

| 状态 | 含义 |
|---|---|
| `generated` | Skill 生成后进入仓库 |
| `reviewed` | 人工或规则审核通过 |
| `automation_screened` | 已完成自动化候选筛选 |
| `bdd_compiled` | 已生成 BDD |
| `lint_passed` | Gherkin lint 通过 |
| `executable_candidate` | 可进入第三阶段 |
| `blocked` | 被待确认项、策略或 lint 阻断 |
| `archived` | 废弃 |

## 派生产物

仓库记录可挂载：

- BDD feature。
- Gherkin lint 结果。
- 自动化候选结果。
- 未来执行记录引用。

第二阶段只写前三类。


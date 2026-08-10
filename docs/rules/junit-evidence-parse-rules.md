# JUnit 与证据解析规则

## 输入目录

Hercules Adapter 完成后，平台从 `hercules_run_result.json` 读取：

- `junit_xml`
- `html_report`
- `proofs_root`
- `logs_root`

Hercules 标准目录：

```text
project_base/
├── output/
│   └── run_<timestamp>/
│       ├── test.feature_result.xml
│       └── test.feature_result.html
├── proofs/
│   └── <scenario_name>/
│       └── run_<timestamp>/
│           ├── screenshots/
│           ├── videos/
│           └── network_logs.json
└── log_files/
    └── <scenario_name>/
        └── run_<timestamp>/
            ├── agent_inner_thoughts.json
            └── chat_messages.json
```

## JUnit 解析

解析目标：

- testsuite 数量。
- testcase 数量。
- failures。
- errors。
- skipped。
- testcase name。
- testcase classname。
- failure message。
- system-out。
- properties。

Hercules 会在 properties 中写入：

- Feature File。
- Output File。
- Proofs Video。
- Proofs Base Folder。
- Proofs Screenshot。
- Network Logs。
- Agents Internal Logs。
- Planner Thoughts。

这些字段必须被转成 `junit_parse_result.json`。

## 结果判定

平台统一状态：

| 条件 | 状态 |
|---|---|
| XML 不存在或不可解析 | `error` |
| `errors > 0` | `error` |
| `failures > 0` | `failed` |
| `skipped == tests` | `skipped` |
| `tests > 0` 且 `errors = 0` 且 `failures = 0` | `passed` |

## 证据解析

证据来源：

- JUnit XML 文件。
- HTML report。
- screenshots。
- videos。
- network logs。
- agent logs。
- planner thoughts。

每个证据项必须生成：

- `evidence_id`
- `run_id`
- `case_id`
- `type`
- `path`
- `created_at`
- `hash`
- `redaction_status`

## 脱敏规则

证据入库前必须检查以下字段：

- `password`
- `token`
- `authorization`
- `cookie`
- `set-cookie`
- `secret`
- `api_key`
- 手机号。
- 身份证。

第一阶段只定义规则，第二阶段以后实现脱敏。

## 输出

解析后输出两个文件：

```text
junit_parse_result.json
evidence_manifest.json
```

对应 schema：

```text
schemas/junit_parse_result.schema.json
schemas/evidence_manifest.schema.json
```


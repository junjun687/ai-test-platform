# Hercules Adapter 设计

## 职责

Hercules Adapter 是平台到 TestZeus Hercules CLI 的边界层。

职责：

- 准备 Hercules `project_base`。
- 写入 `input/test.feature`。
- 写入 `test_data`。
- 注入环境变量。
- 启动 Hercules CLI。
- 收集 JUnit XML、HTML report、proofs、logs。
- 输出 `hercules_run_result.json`。

不负责：

- 不做失败分析。
- 不修改测试用例。
- 不覆盖策略结果。
- 不读取 secret 明文，只接收已解析运行时环境。

## 输入

- `hercules_run_request.json`
- `hercules_project_manifest.json`
- `env_injection_plan.json`
- `test_data_manifest.json`

## 输出

- `hercules_run_result.json`
- stdout/stderr 路径。
- 后续解析请求：`junit_parser_request.json`、`evidence_collection_request.json`。

## 命令模板

```bash
AUTO_MODE=1 TELEMETRY_ENABLED=0 HEADLESS=true RECORD_VIDEO=true TAKE_SCREENSHOTS=true CAPTURE_NETWORK=true \
uv run testzeus-hercules \
  --project-base ./runs/RUN-20260609-0001 \
  --llm-model gpt-4o \
  --llm-model-api-key "$LLM_MODEL_API_KEY"
```

## 当前工程实现

默认仍使用 `hercules_contract_stub`，避免单元测试或本地控制面误启动浏览器和 LLM 调用。真实 CLI 通过环境变量启用：

```bash
HERCULES_ENABLED=true
HERCULES_COMMAND="uv run testzeus-hercules"
HERCULES_CLI_CWD=../testzeus-hercules
HERCULES_TIMEOUT_SECONDS=1800
HERCULES_LLM_MODEL=gpt-4o
HERCULES_LLM_MODEL_API_TYPE=openai
HERCULES_LLM_MODEL_API_KEY=...
```

Adapter 会为每个 `execution_run` 准备 Hercules project base：

- `input/test.feature`
- `test_data/test_data.json`
- `test_data/test_data.txt`
- `output/`
- `proofs/`
- `log_files/`
- `manifests/hercules_project_manifest.json`
- `manifests/hercules_run_request.json`
- `stdout.log`
- `stderr.log`
- `hercules_run_result.json`

Worker 只负责补齐运行上下文：环境配置、数据包，以及最近一次已编译 BDD feature。CLI 参数、环境变量注入、产物发现、JUnit 状态映射和敏感信息脱敏都封装在 `HerculesCliExecutionAdapter` 内。

## 失败处理

| 失败 | Adapter 状态 |
|---|---|
| project_base 缺失 | `error` |
| feature 文件缺失 | `error` |
| LLM key 未解析 | `error` |
| Hercules 超时 | `timeout` |
| CLI 非 0 退出 | `failed` 或 `error` |
| JUnit XML 未生成 | `error` |

Adapter 不重试业务失败。只允许对启动级错误做一次受控重试。

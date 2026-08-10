# 环境变量与密钥注入计划

## 目标

把环境配置转换为 Hercules 可执行的环境变量，同时避免密钥明文进入文档、BDD、manifest 和日志。

## 输入

- `env_profile.json`
- `hercules_run_request.json`
- secret resolver 的运行时输出。

## 输出

```text
schemas/env_injection_plan.schema.json
```

## 分类

安全变量：

- `AUTO_MODE`
- `TELEMETRY_ENABLED`
- `HEADLESS`
- `RECORD_VIDEO`
- `TAKE_SCREENSHOTS`
- `CAPTURE_NETWORK`
- `RUN_DEVICE`
- `LOG_MESSAGES_FORMAT`

敏感变量：

- `LLM_MODEL_API_KEY`
- `BROWSER_COOKIES`
- API token。
- 数据库密码。

敏感变量在 manifest 中只能记录：

```json
{
  "name": "LLM_MODEL_API_KEY",
  "source": "secret_ref:llm/openai/default",
  "injected": true,
  "redacted": true
}
```

## 注入规则

- manifest 中不记录明文 secret。
- stdout/stderr 需要在采集前脱敏。
- 运行前必须检查必需变量是否全部存在。
- `RUN_DEVICE` 非 `desktop` 时必须记录设备名称。


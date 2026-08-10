# test_data 生成规则

## 目标

为 Hercules 生成可读的 `test_data`，让 agent 能理解测试数据含义，同时避免泄露 secret。

## 输出目录

```text
project_base/test_data/
├── test_data.json
└── files/
```

## test_data.json

示例：

```json
{
  "data_bundle_id": "normal_user_account",
  "values": {
    "phone": "secret_ref:accounts/normal_user/phone",
    "password": "secret_ref:accounts/normal_user/password",
    "display_name": "测试用户"
  }
}
```

## 规则

- `secret_ref:` 保留引用，不写明文。
- 文件类数据写入 `files`，并在 manifest 中记录 hash。
- 动态生成数据必须记录生成规则和 namespace。
- teardown 策略只写计划，不在第三阶段执行修复或清理判断。


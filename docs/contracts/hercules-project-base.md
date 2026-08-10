# Hercules Project Base 目录契约

## 目录结构

```text
project_base/
├── input/
│   └── test.feature
├── test_data/
│   ├── test_data.json
│   └── files/
├── gherkin_files/
├── output/
├── proofs/
├── log_files/
├── stdout.log
├── stderr.log
└── manifests/
    ├── hercules_project_manifest.json
    ├── test_data_manifest.json
    └── env_injection_plan.json
```

## 生成规则

- `input/test.feature` 来自第二阶段 `bdd_compile_result.feature_text`。
- `test_data/test_data.json` 来自 data bundle 的脱敏描述。
- `test_data/files` 只放测试所需文件，不放 secret。
- `manifests` 保存第三阶段输入快照。

## 命名规则

```text
runs/{run_id}
```

示例：

```text
runs/RUN-20260609-0001
```

## 清理规则

第三阶段不删除运行目录。清理策略由后续运维策略或保留策略处理。

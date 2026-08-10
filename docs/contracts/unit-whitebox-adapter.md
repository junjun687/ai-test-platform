# 单元/白盒执行器契约

## 目标

为单元测试、集成测试和白盒覆盖提供执行器契约。

## 输入

```text
schemas/unit_runner_request.schema.json
```

## 输出

```text
schemas/unit_runner_result.schema.json
```

## 支持框架

- pytest
- jest
- junit
- go test
- mvn test
- gradle test

## 规则

- 执行命令必须来自白名单。
- 覆盖率报告路径必须结构化输出。
- 不允许执行任意 shell。
- 失败结果进入第四阶段失败分诊。


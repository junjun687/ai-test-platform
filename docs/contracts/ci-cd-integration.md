# CI/CD 集成契约

## 目标

定义测试平台如何被 CI/CD 调用，以及如何把结果回写到流水线。

## 输出

```text
schemas/ci_cd_integration.schema.json
```

## 支持事件

- pull request。
- merge to main。
- nightly regression。
- release candidate。
- manual dispatch。

## 门禁

- 只允许执行 `executable_candidate` 或已审批 suite。
- 高风险用例默认不进入 PR 阶段。
- 失败结果可阻断流水线。

## 回写

- status check。
- JUnit artifact。
- HTML report link。
- evidence manifest link。

状态回写需要两个运行时信息：

- `repository_id`：要写回的代码仓库。
- `commit_sha`：本次 gate 评估对应的提交。
- 未知 repository provider 会阻断 commit-status 回写并记录失败原因；只有 `local` 会生成离线 commit status 产物，`github`/`gitlab` 才执行真实 provider 回写。

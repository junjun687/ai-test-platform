# Code Repair Git Provider

本阶段把代码修复从 local evidence provider 扩展到真实 Git provider。核心边界：

- `code_repositories.auth_secret_ref` 只保存引用，不保存 token。
- token 只从运行时环境或 `CODE_REPAIR_SECRET_MAP_JSON` 解析。
- patch 先落到受控 clone/worktree，再由 provider commit、push branch、打开 PR/MR。
- merge 前仍受平台闸门控制：PR/MR 已打开且合并前回归通过。

## Secret Resolution

`auth_secret_ref` 支持以下格式：

| 格式 | 示例 | 解析方式 |
| --- | --- | --- |
| `env:<NAME>` | `env:GITHUB_TOKEN` | 读取同名环境变量 |
| `<NAME>` | `GITHUB_TOKEN` | 读取同名环境变量 |
| `secret_ref:<path>` | `secret_ref:github/main` | 先查 `CODE_REPAIR_SECRET_MAP_JSON`，再查规范化环境变量 |

`secret_ref:github/main` 的规范化环境变量名是：

```text
CODE_REPAIR_SECRET_GITHUB_MAIN
```

也可以用 JSON map：

```bash
export CODE_REPAIR_SECRET_MAP_JSON='{"secret_ref:github/main":"<token>"}'
```

同一套 vault 也用于 provider webhook secret 解析，因此 `CODE_REPAIR_GITHUB_WEBHOOK_SECRET` 和 `CODE_REPAIR_GITLAB_WEBHOOK_SECRET` 也可以配置成 `env:` 或 `secret_ref:` 形式。

不要把 token 写入 `code_repositories.remote_url`、`metadata`、`payload`、artifact 或审计详情。

## Repository Config

GitHub 示例：

```json
{
  "repo_id": "REPO-WEB-GITHUB-001",
  "name": "Web App",
  "provider": "github",
  "default_branch": "main",
  "local_path": "./local-clone/web-app",
  "remote_url": "https://github.com/acme/web-app.git",
  "auth_secret_ref": "secret_ref:github/main",
  "status": "active",
  "metadata": {
    "owner": "acme",
    "repo": "web-app"
  }
}
```

GitLab 示例：

```json
{
  "repo_id": "REPO-WEB-GITLAB-001",
  "name": "Web App",
  "provider": "gitlab",
  "default_branch": "main",
  "local_path": "./local-clone/web-app",
  "remote_url": "git@gitlab.com:acme/web-app.git",
  "auth_secret_ref": "secret_ref:gitlab/main",
  "status": "active",
  "metadata": {
    "project_path": "acme/web-app"
  }
}
```

可选 metadata：

- `api_base_url`: GitHub Enterprise 或自建 GitLab API 地址。
- `push_remote`: 覆盖 push 目标；测试或内网镜像可用。
- GitHub 可显式配置 `owner`、`repo`。
- GitLab 可显式配置 `project_id` 或 `project_path`。

`local_path` 是可选项。没有配置 `local_path` 时，GitHub/GitLab provider 会用 `remote_url` 在 artifact 目录下创建临时 source clone，再从这个 clone 派生受控 worktree。私有仓库需要 `auth_secret_ref` 能解析到可 clone/push 的 token，或者运行环境已有可用的 SSH credential。

## Flow

1. 创建 code repair change，并使用 executable patch。
2. worker `apply_code_repair` 在 artifact root 下创建受控 source clone 和 worktree；如果配置了 `local_path`，则直接从本地 clone 创建 worktree。
3. worker `open_code_repair_pr`：
   - 在受控 worktree 中创建 repair branch。
   - commit patch。
   - push branch。
   - 调 GitHub PR 或 GitLab MR API。
   - 写入 `pull-request.json` evidence。
4. 创建合并前回归批次。
5. worker `sync_code_repair_status`：
   - 查询 PR/MR 状态。
   - 查询 base branch protection。
   - 查询 required status checks / check runs / pipeline 状态。
   - 查询回归批次状态。
   - 更新 `code_repair_changes.merge_result_json`。
6. worker `merge_code_repair`：
   - 检查平台闸门。
   - 查询 PR/MR 状态。
   - 检查远端 required checks。
   - 调远端 merge API。
   - 写入 `merge.json` evidence。

## Scheduled Status Sync

平台提供两种同步方式。

第一种是批量同步 worker command，可由控制台、cron 或外部调度器手动投递：

```json
{
  "command_type": "sync_code_repair_statuses",
  "worker_id": "cron-code-repair-sync",
  "max_jobs": 50,
  "payload": {
    "limit": 50,
    "provider": "github",
    "statuses": ["pr_opened", "regression_running", "regression_passed", "merge_failed"]
  }
}
```

第二种是 worker 常驻进程内置周期投递。默认关闭；部署时显式打开：

```bash
CODE_REPAIR_STATUS_SYNC_STATUSES=pr_opened,regression_running,regression_passed,merge_failed \
python scripts/start_real_worker.py \
  --worker-id code-repair-sync-worker \
  --sync-code-repair-statuses-interval 60 \
  --sync-code-repair-statuses-limit 50
```

也可以用 CLI 参数覆盖环境变量：

```bash
python scripts/start_real_worker.py \
  --worker-id code-repair-sync-worker \
  --sync-code-repair-statuses-interval 60 \
  --sync-code-repair-statuses-limit 50
```

`scripts/start_real_worker.py` 会写入 `.ai-test-platform/runtime/ai-test-platform-worker.pid` 和 `.ai-test-platform/runtime/ai-test-platform-worker.log`，并继承/派生真实 MySQL、DeepSeek、Hercules 环境变量但不会打印密钥值。

worker loop 会轮询普通 `worker_commands`，并按间隔创建 `sync_code_repair_statuses` 命令。已有同类 queued/running 命令时不会重复投递，避免远端 API 被并发同步打满。

同步结果会写入：

- `merge_result_json.pull_request_status`
- `merge_result_json.remote_gate`
- `merge_result_json.pull_request_status.metadata.branch_protection`
- `merge_result_json.pull_request_status.metadata.required_checks`
- `merge_result_json.pull_request_status.metadata.approval_policy`
- `merge_result_json.pull_request_status.metadata.merge_gate`
- `merge_result_json.pre_merge_regression`

## Webhook Status Sync

平台也支持 Git provider webhook 触发的状态同步，入口是：

- `POST /api/v1/code-repair/webhooks/github`
- `POST /api/v1/code-repair/webhooks/gitlab`

GitHub webhook 使用 `X-Hub-Signature-256` 校验，secret 来自 `CODE_REPAIR_GITHUB_WEBHOOK_SECRET`。
GitLab webhook 使用 `X-Gitlab-Token` 校验，secret 来自 `CODE_REPAIR_GITLAB_WEBHOOK_SECRET`。

收到 webhook 后，平台会：

1. 先写 webhook 证据到 `code-repairs/<change_id>/webhooks/`
2. 再把事件追加到 `merge_result_json.webhook_events`
3. 复用现有 `sync_code_repair_change_status` 拉取远端 PR/MR 状态
4. 把状态同步结果写回 `merge_result_json.pull_request_status`

## Merge Gate

`merge_code_repair` 默认启用三个 gate：

```json
{
  "require_pr_open": true,
  "require_regression_passed": true,
  "require_remote_checks_passed": true
}
```

远端 gate 只对 `github` / `gitlab` provider 生效。默认策略是保守的：

- 分支保护状态不可用时阻止合并。
- required checks / check runs / pipeline 未通过时阻止合并。
- 审批策略不可用或未满足时阻止合并。
- 需要人工覆盖时，可以显式设置 `"require_remote_checks_passed": false`，审计仍会保留请求和合并记录。

当前实现已经支持纯 remote clone、PR/MR webhook 状态同步，以及较细的 branch protection policy 映射。后续还可以继续补更完整的 provider credential vault 和更强的企业级策略中心。

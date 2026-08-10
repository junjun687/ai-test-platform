# AI Test Platform Frontend

控制台前端用于连接后端控制面，覆盖用例库、环境、数据包、执行 run、job 状态和 artifact/evidence 查看。

## 本地启动

```bash
cd frontend
npm install
npm run dev
```

默认访问地址：

```text
http://127.0.0.1:5173/
```

开发环境下 Vite 会把 `/api`、`/healthz`、`/readyz` 代理到 `http://127.0.0.1:8000`。如果不使用代理，复制 `.env.example` 为 `.env.local`，设置：

```bash
VITE_API_BASE_URL=http://127.0.0.1:8000
```

## 构建验证

```bash
npm test
npm run build
```

`npm test` 使用 Node 内置 test runner 覆盖前端纯函数安全网，包括外链 scheme 白名单、下载文件名净化和 JSON 表单解析错误提示。

## 当前页面

- 总览：最近用例、环境、数据包、执行结果和审计摘要。
- 用例库：创建用例、查看详情、触发 BDD compile。
- 环境：`env_profiles` CRUD。
- 数据：`data_bundles` CRUD。
- 执行：创建 run、创建指定 run 的 `run_once` worker command、取消 queued command、重试终态 command、查看 run/job/command 状态、断言复核、失败分诊、audit trail、artifact 预览和下载。

## 注意

前端只读取 API 地址配置，不保存 LLM key、数据库密码或其他执行器密钥。
本地开发默认通过 `X-Actor` 和 `X-Actor-Roles` 发送操作人和角色；生产环境应在后端设置 `AUTH_REQUIRED=true`、`AUTH_DEV_HEADERS_ENABLED=false`，并切换到 Bearer/OIDC 接入方式。

如果后端启用了 Bearer token，可在 `.env.local` 中设置：

```bash
VITE_API_BEARER_TOKEN=local-admin-token
```

前端运行态面板读取 `/api/v1/runtimez`。当后端仍处于 `dev_open` 或信任开发 header 时，面板会标红显示安全警告。

# Appium Adapter 契约

## 目标

为原生 Android/iOS 用例提供执行器契约。当前默认实现为 `appium_simulated`：不启动真机、模拟器或 Appium server，但会生成 Appium 形态的请求、结果和执行证据，用于验证平台内路由、worker、artifact、治理和审计闭环。

## 输入

```text
schemas/appium_run_request.schema.json
```

## 输出

```text
schemas/appium_run_result.schema.json
```

默认模拟执行会写入：

- `appium_run_request.json`
- `appium_run_result.json`
- `junit.xml`
- `device.log`
- `screenshots/final.txt`
- `videos/session.txt`
- `manifests/evidence_manifest.json`

## 适用范围

- `mobile_native`
- Android/iOS 原生 App。
- 云真机或本地设备。
- 无真机/模拟器时的平台内执行闭环验证。

## 不适用

- 移动 Web，这类仍可用 Hercules 的 `RUN_DEVICE`。

## 必填能力

- app path 或 bundle id。
- platform name。
- device profile。
- appium server URL。
- artifacts path。

## 当前模式

- 默认 adapter：`appium_simulated`
- adapter mode：`simulated`
- real mode：`false`
- 不进行外部设备连接，不声明真实移动端执行通过。
- 后续接入真实 Appium 时，应复用 `appium_run_request.schema.json` / `appium_run_result.schema.json`，替换 adapter 实现而不改 API、队列和执行记录结构。

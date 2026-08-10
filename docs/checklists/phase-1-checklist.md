# 第一阶段完成检查清单

## 文档

- [x] 蓝图文档存在。
- [x] 第一阶段契约说明存在。
- [x] BDD 生成规范存在。
- [x] JUnit/evidence 解析规则存在。
- [x] 风险审批策略存在。
- [x] Agent 角色契约存在。

## Schema

- [x] `test_case.schema.json`
- [x] `agent_role.schema.json`
- [x] `requirement_source_upload_request.schema.json`
- [x] `functional_case_generation_request.schema.json`
- [x] `env_profile.schema.json`
- [x] `data_bundle.schema.json`
- [x] `hercules_run_request.schema.json`
- [x] `hercules_run_result.schema.json`
- [x] `junit_parse_result.schema.json`
- [x] `execution_run.schema.json`
- [x] `evidence_manifest.schema.json`
- [x] `approval_policy.schema.json`

## Examples

- [x] 结构化测试用例示例。
- [x] 需求源上传请求示例。
- [x] 需求源生成功能用例请求示例。
- [x] BDD feature 示例。
- [x] 环境配置示例。
- [x] 数据包示例。
- [x] 审批策略示例。
- [x] Hercules 请求示例。
- [x] Hercules 结果示例。
- [x] JUnit 解析示例。
- [x] 执行记录示例。
- [x] 证据清单示例。
- [x] Agent 角色示例。

## Validation

- [x] JSON 语法校验通过。
- [x] 示例对 schema 校验通过。
- [x] 文档中的路径与文件实际存在。
- [x] `run_id/case_id` 样例链路一致性校验通过。

## 下一阶段入口

第二阶段从以下任务开始：

```text
function-case Skill 输出适配器
  -> test_case.json
  -> BDD compiler
  -> Gherkin lint
```

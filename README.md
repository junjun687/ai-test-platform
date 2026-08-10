# AI Test Platform Starter Contracts

这个目录是蓝图的首版工程契约，配合上层文档使用。上层蓝图文档不在本仓库内。

当前包含：

- `docs/contracts/`：平台边界、适配器和数据消费方必须遵守的文字契约。
- `docs/design/`：阶段设计、数据库设计、执行链路设计和模块实现规划。
- `docs/rules/`：断言复核、失败分类、风险策略、Gherkin lint 等可执行规则。
- `docs/runbooks/`：真实环境验证、需求上传证据、开发交付规范等运行手册。
- `docs/checklists/`：阶段完成检查清单。
- `docs/adr/`：架构决策记录。
- `schemas/test_case.schema.json`：结构化测试用例。
- `schemas/agent_role.schema.json`：agent 角色契约。
- `schemas/requirement_source_upload_request.schema.json`：需求源上传请求。
- `schemas/functional_case_generation_request.schema.json`：需求源生成功能用例请求。
- `schemas/function_case_skill_output.schema.json`：测试用例生成 Skill 的标准化输出。
- `schemas/testcase_repository_record.schema.json`：测试用例仓库记录。
- `schemas/bdd_compile_request.schema.json`：离线 BDD 编译完整上下文请求。
- `schemas/test_case_bdd_compile_request.schema.json`：已入库测试用例 BDD 编译请求。
- `schemas/executable_spec_bdd_compile_request.schema.json`：可执行规格 BDD 编译请求。
- `schemas/bdd_compile_result.schema.json`：BDD 编译结果。
- `schemas/gherkin_lint_result.schema.json`：Gherkin lint 结果。
- `schemas/automation_candidate_decision.schema.json`：自动化候选筛选结果。
- `schemas/hercules_project_manifest.schema.json`：Hercules project_base 目录清单。
- `schemas/env_injection_plan.schema.json`：环境变量注入计划。
- `schemas/test_data_manifest.schema.json`：test_data 生成清单。
- `schemas/junit_parser_request.schema.json`：JUnit 解析请求。
- `schemas/evidence_collection_request.schema.json`：证据采集请求。
- `schemas/run_summary.schema.json`：执行摘要。
- `schemas/assertion_review_result.schema.json`：断言复核结果。
- `schemas/failure_classification_result.schema.json`：失败分类结果。
- `schemas/expected_actual_evidence.schema.json`：expected/actual/evidence 抽取结果。
- `schemas/failure_report.schema.json`：失败报告。
- `schemas/repair_suggestion.schema.json`：修复建议。
- `schemas/dry_run_request.schema.json`：dry-run 请求。
- `schemas/dry_run_result.schema.json`：dry-run 结果。
- `schemas/approval_request.schema.json`：审核请求。
- `schemas/approval_decision.schema.json`：审核决策。
- `schemas/rbac_policy.schema.json`：RBAC 权限策略。
- `schemas/risk_policy_evaluation.schema.json`：风险策略计算结果。
- `schemas/audit_log_event.schema.json`：审计日志事件。
- `schemas/executor_registry.schema.json`：执行器注册表。
- `schemas/executor_route_decision.schema.json`：执行器路由结果。
- `schemas/appium_run_request.schema.json`：Appium 执行请求。
- `schemas/appium_run_result.schema.json`：Appium 执行结果。
- `schemas/unit_runner_request.schema.json`：单元/白盒执行请求。
- `schemas/unit_runner_result.schema.json`：单元/白盒执行结果。
- `schemas/ci_cd_integration.schema.json`：CI/CD 集成配置。
- `schemas/env_profile.schema.json`：测试环境配置。
- `schemas/data_bundle.schema.json`：测试数据包。
- `schemas/hercules_run_request.schema.json`：Hercules Adapter 运行请求。
- `schemas/hercules_run_result.schema.json`：Hercules Adapter 运行结果。
- `schemas/junit_parse_result.schema.json`：JUnit XML 解析结果。
- `schemas/execution_run.schema.json`：执行记录。
- `schemas/evidence_manifest.schema.json`：证据清单。
- `schemas/approval_policy.schema.json`：审批与风险策略。
- `examples/login.case.json`：结构化用例示例。
- `examples/login.feature`：BDD/Gherkin 示例。
- `examples/requirement_source_upload_request.json`：需求源上传请求示例。
- `examples/functional_case_generation_request.json`：需求源生成功能用例请求示例。
- `examples/function_case_skill_output.json`：Skill 标准化输出示例。
- `examples/testcase_repository_record.json`：测试用例仓库记录示例。
- `examples/bdd_compile_request.json`：离线 BDD 编译完整上下文请求示例。
- `examples/test_case_bdd_compile_request.json`：已入库测试用例 BDD 编译请求示例。
- `examples/executable_spec_bdd_compile_request.json`：可执行规格 BDD 编译请求示例。
- `examples/bdd_compile_result.json`：BDD 编译结果示例。
- `examples/gherkin_lint_result.json`：Gherkin lint 结果示例。
- `examples/automation_candidate_decision.json`：自动化候选筛选示例。
- `examples/hercules_project_manifest.json`：Hercules 运行目录清单示例。
- `examples/env_injection_plan.json`：环境变量注入计划示例。
- `examples/test_data_manifest.json`：test_data 生成清单示例。
- `examples/junit_parser_request.json`：JUnit 解析请求示例。
- `examples/evidence_collection_request.json`：证据采集请求示例。
- `examples/run_summary.json`：执行摘要示例。
- `examples/failed_run_summary.json`：失败执行摘要示例。
- `examples/failed_junit_parse_result.json`：失败 JUnit 解析示例。
- `examples/assertion_review_result.json`：断言复核结果示例。
- `examples/failure_classification_result.json`：失败分类结果示例。
- `examples/expected_actual_evidence.json`：expected/actual/evidence 示例。
- `examples/failure_report.json`：失败报告示例。
- `examples/repair_suggestion.json`：修复建议示例。
- `examples/dry_run_request.json`：dry-run 请求示例。
- `examples/dry_run_result.json`：dry-run 结果示例。
- `examples/approval_request.json`：审核请求示例。
- `examples/approval_decision.json`：审核决策示例。
- `examples/rbac_policy.json`：RBAC 策略示例。
- `examples/risk_policy_evaluation.json`：风险策略计算示例。
- `examples/audit_log_event.json`：审计日志事件示例。
- `examples/executor_registry.json`：执行器注册表示例。
- `examples/executor_route_decision.json`：执行器路由示例。
- `examples/appium_run_request.json`：Appium 请求示例。
- `examples/appium_run_result.json`：Appium 结果示例。
- `examples/unit_runner_request.json`：单元/白盒请求示例。
- `examples/unit_runner_result.json`：单元/白盒结果示例。
- `examples/ci_cd_integration.json`：CI/CD 集成示例。
- `examples/web_test_env.env_profile.json`：测试环境示例。
- `examples/normal_user_account.data_bundle.json`：测试数据包示例。
- `examples/default.approval_policy.json`：默认审批策略示例。
- `examples/agent_roles.json`：agent 角色契约示例。
- `examples/hercules_run_request.json`：Hercules 执行请求示例。
- `examples/hercules_run_result.json`：Hercules 执行结果示例。
- `examples/junit_parse_result.json`：JUnit 解析结果示例。
- `examples/execution_run.json`：执行记录示例。
- `examples/evidence_manifest.json`：证据清单示例。
- `scripts/validate_contracts.py`：契约和示例校验脚本。

推荐下一步实现顺序：

```text
test_case.schema.json
  -> BDD compiler
  -> hercules_run_request.schema.json
  -> Hercules Adapter
  -> execution_run.schema.json
  -> evidence_manifest.schema.json
```

校验命令：

```bash
python scripts/validate_contracts.py
```

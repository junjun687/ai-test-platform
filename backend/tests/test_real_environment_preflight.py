from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest


ROOT = Path(__file__).resolve().parents[2]


def test_runtimez_reports_non_sensitive_runtime_modes(client):
    """覆盖runtimezreports非sensitive运行态modes场景，断言状态码、持久化结果和副作用符合预期。"""
    response = client.get("/runtimez")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["testcase_generation"]["generation_mode"] == "deterministic_stub"
    assert payload["testcase_generation"]["api_key_configured"] is False
    assert payload["hercules"]["adapter_name"] == "hercules_contract_stub"
    assert payload["hercules"]["adapter_mode"] == "stub"
    assert payload["hercules"]["llm_api_key_configured"] is False
    assert payload["playwright_agent"]["adapter_name"] == "playwright_agent_contract_stub"
    assert payload["playwright_agent"]["adapter_mode"] == "stub"
    assert payload["playwright_agent"]["mcp_config_enabled"] is True
    assert payload["execution_adapters"]["hercules"]["adapter_name"] == "hercules_contract_stub"
    assert payload["execution_adapters"]["playwright_agent"]["adapter_name"] == "playwright_agent_contract_stub"
    assert payload["execution_adapters"]["playwright_agent"]["mcp_command"] == "npx"
    assert payload["execution_adapters"]["api_direct"]["adapter_name"] == "api_direct_http"
    assert payload["execution_adapters"]["api_direct"]["adapter_mode"] == "http"
    assert payload["execution_adapters"]["api_direct"]["fallback_adapter_name"] == "api_direct_contract_stub"
    assert payload["execution_adapters"]["unit_runner"]["adapter_name"] == "unit_runner_subprocess"
    assert payload["execution_adapters"]["unit_runner"]["adapter_mode"] == "subprocess"
    assert payload["execution_adapters"]["unit_runner"]["fallback_adapter_name"] == "unit_runner_contract_stub"
    assert payload["execution_adapters"]["appium"]["adapter_name"] == "appium_simulated"
    assert payload["execution_adapters"]["appium"]["adapter_mode"] == "simulated"
    assert payload["execution_adapters"]["appium"]["simulation_mode"] is True
    assert payload["security"]["status"] == "warning"
    assert payload["security"]["mode"] == "dev_open"
    assert payload["security"]["auth_required"] is False
    assert payload["security"]["dev_headers_enabled"] is True
    assert payload["security"]["warnings"]
    assert payload["ocr"]["engine"] == "tesseract"
    assert payload["ocr"]["language"]
    assert isinstance(payload["ocr"]["enabled"], bool)
    assert "sk-" not in json.dumps(payload["ocr"], ensure_ascii=False)
    assert "sk-" not in response.text


def test_runtimez_reports_ocr_status(client, monkeypatch):
    """覆盖runtimezreportsOCR状态场景，断言状态码、持久化结果和副作用符合预期。"""
    from ai_test_platform.api.v1 import health

    monkeypatch.setattr(health.shutil, "which", lambda name: "/usr/local/bin/tesseract" if name == "tesseract" else None)
    monkeypatch.setenv("TESTCASE_OCR_LANG", "eng")

    response = client.get("/runtimez")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ocr"] == {
        "status": "ok",
        "enabled": True,
        "engine": "tesseract",
        "language": "eng",
        "binary_path": "/usr/local/bin/tesseract",
        "warnings": [],
    }


def test_runtimez_reports_hercules_llm_generation_mode(client, app, monkeypatch):
    """覆盖runtimezreportsHerculesLLMgenerationmode场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setattr(app.state.settings, "hercules_llm_model_api_key", "rotated-secret", raising=False)
    monkeypatch.setattr(app.state.settings, "hercules_llm_model", "hercules-test-model", raising=False)
    monkeypatch.setattr(
        app.state.settings,
        "hercules_llm_model_base_url",
        "https://hercules.example.com/v1",
        raising=False,
    )

    response = client.get("/runtimez")

    assert response.status_code == 200
    payload = response.json()
    assert payload["testcase_generation"]["generation_mode"] == "hercules_llm"
    assert payload["testcase_generation"]["api_key_configured"] is True
    assert payload["testcase_generation"]["model"] == "hercules-test-model"
    assert payload["testcase_generation"]["base_url"] == "https://hercules.example.com/v1"


def test_runtimez_reports_testcase_llm_generation_mode(client, app, monkeypatch):
    """覆盖runtimezreportstestcaseLLMgenerationmode场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setattr(app.state.settings, "testcase_llm_api_key", "rotated-secret", raising=False)
    monkeypatch.setattr(app.state.settings, "testcase_llm_model", "testcase-test-model", raising=False)
    monkeypatch.setattr(
        app.state.settings,
        "testcase_llm_base_url",
        "https://testcase.example.com/v1",
        raising=False,
    )

    response = client.get("/runtimez")

    assert response.status_code == 200
    payload = response.json()
    assert payload["testcase_generation"]["generation_mode"] == "deepseek"
    assert payload["testcase_generation"]["api_key_configured"] is True
    assert payload["testcase_generation"]["model"] == "testcase-test-model"
    assert payload["testcase_generation"]["base_url"] == "https://testcase.example.com/v1"


def test_runtimez_ignores_placeholder_llm_secrets(client, app, monkeypatch):
    """覆盖runtimezignoresplaceholderLLMsecrets场景，断言状态码、持久化结果和副作用符合预期。"""
    monkeypatch.setattr(app.state.settings, "testcase_llm_api_key", "REPLACE_WITH_ROTATED_KEY", raising=False)
    monkeypatch.setattr(app.state.settings, "hercules_llm_model_api_key", "REPLACE_WITH_ROTATED_KEY", raising=False)
    monkeypatch.setattr(app.state.settings, "hercules_llm_model", "hercules-test-model", raising=False)
    monkeypatch.setattr(
        app.state.settings,
        "hercules_llm_model_base_url",
        "https://hercules.example.com/v1",
        raising=False,
    )

    response = client.get("/runtimez")

    assert response.status_code == 200
    payload = response.json()
    assert payload["testcase_generation"]["generation_mode"] == "deterministic_stub"
    assert payload["testcase_generation"]["api_key_configured"] is False
    assert payload["hercules"]["llm_api_key_configured"] is False


def test_relative_path_defaults_are_repo_scoped():
    """覆盖relative路径defaultsarereposcoped场景，断言状态码、持久化结果和副作用符合预期。"""
    start_backend = _load_script("start_real_backend")
    start_worker = _load_script("start_real_worker")
    stop_backend = _load_script("stop_backend")

    from ai_test_platform.application import functional_case_generation
    from ai_test_platform.infrastructure import runtime_env

    assert start_backend.DEFAULT_LOG_PATH == Path(".ai-test-platform/runtime/ai-test-platform-backend.log")
    assert start_backend.DEFAULT_PID_PATH == Path(".ai-test-platform/runtime/ai-test-platform-backend.pid")
    assert start_backend.DEFAULT_HERCULES_CWD == Path("../testzeus-hercules")
    assert start_worker.DEFAULT_LOG_PATH == Path(".ai-test-platform/runtime/ai-test-platform-worker.log")
    assert start_worker.DEFAULT_PID_PATH == Path(".ai-test-platform/runtime/ai-test-platform-worker.pid")
    assert start_worker.DEFAULT_HERCULES_CWD == "../testzeus-hercules"
    assert stop_backend.DEFAULT_PID_PATH == Path(".ai-test-platform/runtime/ai-test-platform-backend.pid")
    assert runtime_env.default_secrets_env_path().parts[-2:] == (".ai-test-platform", "secrets.env")
    assert "测试设计 Agent" in functional_case_generation._read_skill_text(
        "~/.claude/agents/testcase-agent.md"
    )
    assert "测试设计 Skill" in functional_case_generation._read_skill_text(
        "~/.claude/agents/function-case.md"
    )


def test_start_backend_env_maps_deepseek_key_without_exposing_alias(monkeypatch, tmp_path):
    """覆盖start后端环境变量mapsdeepseekkey无exposingalias场景，断言状态码、持久化结果和副作用符合预期。"""
    script = _load_script("start_real_backend")
    secrets_file = tmp_path / "empty.secrets.env"
    secrets_file.write_text("", encoding="utf-8")
    monkeypatch.setenv("AI_TEST_PLATFORM_SECRETS_FILE", str(secrets_file))
    for name in ("DEEPSEEK_API_KEY", "TESTCASE_LLM_API_KEY", "HERCULES_LLM_MODEL_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "rotated-secret")

    args = _start_args(tmp_path, enable_deepseek=True, enable_hercules=True)
    env = script.build_env(args)

    assert env["TESTCASE_LLM_API_KEY"] == "rotated-secret"
    assert env["HERCULES_LLM_MODEL_API_KEY"] == "rotated-secret"
    assert "DEEPSEEK_API_KEY" not in env

    summary = script.redacted_summary(env, args, pid=123)
    assert summary["env"]["TESTCASE_LLM_API_KEY"] == "<set>"
    assert summary["env"]["HERCULES_LLM_MODEL_API_KEY"] == "<set>"
    assert "rotated-secret" not in repr(summary)


def test_start_scripts_load_secrets_env_file(monkeypatch, tmp_path):
    """覆盖startscriptsloadsecrets环境变量file场景，断言状态码、持久化结果和副作用符合预期。"""
    backend_script = _load_script("start_real_backend")
    worker_script = _load_script("start_real_worker")
    secrets_file = tmp_path / "secrets.env"
    secrets_file.write_text("export DEEPSEEK_API_KEY=file-secret\n", encoding="utf-8")
    monkeypatch.setenv("AI_TEST_PLATFORM_SECRETS_FILE", str(secrets_file))
    for name in ("DEEPSEEK_API_KEY", "TESTCASE_LLM_API_KEY", "HERCULES_LLM_MODEL_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    backend_env = backend_script.build_env(_start_args(tmp_path, enable_deepseek=True, enable_hercules=True))
    worker_env = worker_script.build_env(SimpleNamespace(database_url="mysql+pymysql://root@127.0.0.1:3307/ai_test_platform_e2e"))

    assert backend_env["TESTCASE_LLM_API_KEY"] == "file-secret"
    assert backend_env["HERCULES_LLM_MODEL_API_KEY"] == "file-secret"
    assert worker_env["TESTCASE_LLM_API_KEY"] == "file-secret"
    assert worker_env["HERCULES_LLM_MODEL_API_KEY"] == "file-secret"


def test_start_scripts_prefer_shell_env_over_secrets_file(monkeypatch, tmp_path):
    """覆盖startscriptsprefershell环境变量oversecretsfile场景，断言状态码、持久化结果和副作用符合预期。"""
    backend_script = _load_script("start_real_backend")
    worker_script = _load_script("start_real_worker")
    secrets_file = tmp_path / "secrets.env"
    secrets_file.write_text("DEEPSEEK_API_KEY=file-secret\n", encoding="utf-8")
    monkeypatch.setenv("AI_TEST_PLATFORM_SECRETS_FILE", str(secrets_file))
    monkeypatch.setenv("DEEPSEEK_API_KEY", "shell-secret")
    for name in ("TESTCASE_LLM_API_KEY", "HERCULES_LLM_MODEL_API_KEY"):
        monkeypatch.delenv(name, raising=False)

    backend_env = backend_script.build_env(_start_args(tmp_path, enable_deepseek=True, enable_hercules=True))
    worker_env = worker_script.build_env(SimpleNamespace(database_url="mysql+pymysql://root@127.0.0.1:3307/ai_test_platform_e2e"))

    assert backend_env["TESTCASE_LLM_API_KEY"] == "shell-secret"
    assert backend_env["HERCULES_LLM_MODEL_API_KEY"] == "shell-secret"
    assert worker_env["TESTCASE_LLM_API_KEY"] == "shell-secret"
    assert worker_env["HERCULES_LLM_MODEL_API_KEY"] == "shell-secret"


def test_llm_config_endpoint_persists_and_syncs_without_leaking_key(client, app, monkeypatch, tmp_path):
    """覆盖LLM配置endpoint持久化和syncs无leakingkey场景，断言状态码、持久化结果和副作用符合预期。"""
    secrets_file = tmp_path / "secrets.env"
    monkeypatch.setenv("AI_TEST_PLATFORM_SECRETS_FILE", str(secrets_file))

    response = client.put(
        "/api/v1/llm-config",
        json={
            "testcase_llm": {
                "base_url": "https://llm.example.com/v1",
                "model": "deepseek-test",
                "api_key": "rotated-secret",
                "temperature": 0.2,
                "timeout_seconds": 90,
            }
        },
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )

    assert response.status_code == 200, response.text
    assert "rotated-secret" not in response.text
    payload = response.json()
    assert payload["testcase_generation"]["generation_mode"] == "deepseek"
    assert payload["testcase_llm"]["api_key_configured"] is True
    assert payload["testcase_llm"]["base_url"] == "https://llm.example.com/v1"
    assert payload["testcase_llm"]["model"] == "deepseek-test"
    assert app.state.settings.testcase_llm_api_key == "rotated-secret"
    assert app.state.settings.testcase_llm_model == "deepseek-test"
    assert "TESTCASE_LLM_API_KEY=rotated-secret" in secrets_file.read_text(encoding="utf-8")
    if os.name != "nt":
        assert secrets_file.stat().st_mode & 0o777 == 0o600

    runtime = client.get("/runtimez")
    assert runtime.status_code == 200
    assert runtime.json()["testcase_generation"]["generation_mode"] == "deepseek"
    assert "rotated-secret" not in runtime.text


def test_llm_config_endpoint_persists_project_time(client, app, monkeypatch, tmp_path):
    """覆盖LLM配置endpoint持久化项目time场景，断言状态码、持久化结果和副作用符合预期。"""
    secrets_file = tmp_path / "secrets.env"
    monkeypatch.setenv("AI_TEST_PLATFORM_SECRETS_FILE", str(secrets_file))
    monkeypatch.delenv("PROJECT_FIXED_NOW", raising=False)

    updated = client.put(
        "/api/v1/llm-config",
        json={"project_fixed_now": "2026-07-08T07:00:00+08:00"},
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )

    assert updated.status_code == 200, updated.text
    payload = updated.json()
    assert payload["project_time"]["mode"] == "fixed"
    assert payload["project_time"]["fixed_now"] == "2026-07-08T07:00:00+08:00"
    assert payload["project_time"]["effective_now"] == "2026-07-07T23:00:00Z"
    assert app.state.settings.project_fixed_now == "2026-07-08T07:00:00+08:00"
    assert os.environ["PROJECT_FIXED_NOW"] == "2026-07-08T07:00:00+08:00"
    assert "PROJECT_FIXED_NOW=2026-07-08T07:00:00+08:00" in secrets_file.read_text(encoding="utf-8")

    runtime = client.get("/runtimez")
    assert runtime.status_code == 200
    assert runtime.json()["project_time"]["mode"] == "fixed"

    cleared = client.put(
        "/api/v1/llm-config",
        json={"clear_project_fixed_now": True},
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["project_time"]["mode"] == "system"
    assert app.state.settings.project_fixed_now is None
    assert "PROJECT_FIXED_NOW" not in os.environ
    assert "PROJECT_FIXED_NOW" not in secrets_file.read_text(encoding="utf-8")


def test_llm_config_endpoint_preserves_and_clears_key(client, app, monkeypatch, tmp_path):
    """覆盖LLM配置endpointpreserves和clearskey场景，断言状态码、持久化结果和副作用符合预期。"""
    secrets_file = tmp_path / "secrets.env"
    monkeypatch.setenv("AI_TEST_PLATFORM_SECRETS_FILE", str(secrets_file))
    monkeypatch.setattr(app.state.settings, "testcase_llm_api_key", "existing-secret", raising=False)

    updated = client.put(
        "/api/v1/llm-config",
        json={"testcase_llm": {"model": "new-model"}},
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )
    assert updated.status_code == 200, updated.text
    assert app.state.settings.testcase_llm_api_key == "existing-secret"
    assert "existing-secret" not in updated.text
    assert updated.json()["testcase_llm"]["api_key_configured"] is True

    cleared = client.put(
        "/api/v1/llm-config",
        json={"testcase_llm": {"clear_api_key": True}},
        headers={"X-Actor": "user:admin", "X-Actor-Roles": "admin"},
    )
    assert cleared.status_code == 200, cleared.text
    assert app.state.settings.testcase_llm_api_key is None
    assert cleared.json()["testcase_llm"]["api_key_configured"] is False
    assert "TESTCASE_LLM_API_KEY" not in secrets_file.read_text(encoding="utf-8")


def test_start_backend_hercules_preflight_runs_help(tmp_path):
    """覆盖start后端Herculespreflight运行help场景，断言状态码、持久化结果和副作用符合预期。"""
    script = _load_script("start_real_backend")
    fake_cli = tmp_path / "fake_hercules_help.py"
    fake_cli.write_text(
        "import sys\n"
        "print('usage: fake hercules')\n"
        "raise SystemExit(0 if '--help' in sys.argv else 2)\n",
        encoding="utf-8",
    )
    args = _start_args(
        tmp_path,
        enable_hercules=True,
        hercules_command=f"{sys.executable} {fake_cli}",
        hercules_cwd=str(tmp_path),
    )

    script._preflight_hercules_cli(args, {"HERCULES_LLM_MODEL_API_KEY": "secret"})


def test_start_backend_deepseek_api_preflight_sends_model_and_key(monkeypatch, tmp_path):
    """覆盖start后端deepseekAPIpreflightsendsmodel和key场景，断言状态码、持久化结果和副作用符合预期。"""
    script = _load_script("start_real_backend")
    seen: dict[str, Any] = {}

    def fake_urlopen(request, timeout):
        """替换真实调用并返回可控的fakeurlopen结果，用于覆盖成功或异常分支。"""
        seen["url"] = request.full_url
        seen["timeout"] = timeout
        seen["authorization"] = request.get_header("Authorization")
        seen["payload"] = json.loads(request.data.decode("utf-8"))
        return _JsonResponse({"choices": [{"message": {"content": "{\"ok\": true}"}}]})

    monkeypatch.setattr(script.urllib.request, "urlopen", fake_urlopen)
    args = _start_args(tmp_path, enable_deepseek=True)

    script._preflight_deepseek_api(
        args,
        {"TESTCASE_LLM_API_KEY": "rotated-secret"},
        api_key_env_name="TESTCASE_LLM_API_KEY",
        model="deepseek-v4-flash",
        purpose="testcase generation",
    )

    assert seen["url"] == "https://api.deepseek.com/chat/completions"
    assert seen["timeout"] == 30
    assert seen["authorization"] == "Bearer rotated-secret"
    assert seen["payload"]["model"] == "deepseek-v4-flash"
    assert seen["payload"]["max_tokens"] == 16


def test_start_backend_deepseek_api_preflight_redacts_http_error(monkeypatch, tmp_path):
    """覆盖start后端deepseekAPIpreflightredactshttp错误场景，断言状态码、持久化结果和副作用符合预期。"""
    script = _load_script("start_real_backend")

    def fake_urlopen(_request, timeout):
        """替换真实调用并返回可控的fakeurlopen结果，用于覆盖成功或异常分支。"""
        raise script.urllib.error.HTTPError(
            "https://api.deepseek.com/chat/completions",
            401,
            "Unauthorized",
            {},
            io.BytesIO(b'{"error":"bad rotated-secret"}'),
        )

    monkeypatch.setattr(script.urllib.request, "urlopen", fake_urlopen)
    args = _start_args(tmp_path, enable_deepseek=True)

    with pytest.raises(RuntimeError) as exc_info:
        script._preflight_deepseek_api(
            args,
            {"TESTCASE_LLM_API_KEY": "rotated-secret"},
            api_key_env_name="TESTCASE_LLM_API_KEY",
            model="deepseek-v4-flash",
            purpose="testcase generation",
        )

    assert "rotated-secret" not in str(exc_info.value)
    assert "<redacted>" in str(exc_info.value)


def test_start_backend_hercules_preflight_rejects_missing_cwd(tmp_path):
    """覆盖start后端Herculespreflight拒绝缺失cwd场景，断言状态码、持久化结果和副作用符合预期。"""
    script = _load_script("start_real_backend")
    args = _start_args(
        tmp_path,
        enable_hercules=True,
        hercules_command=f"{sys.executable} -m this_module_does_not_matter",
        hercules_cwd=str(tmp_path / "missing"),
    )

    with pytest.raises(RuntimeError, match="HERCULES_CLI_CWD does not exist"):
        script._preflight_hercules_cli(args, {"HERCULES_LLM_MODEL_API_KEY": "secret"})


def test_real_smoke_runtime_preflight_rejects_unexpected_generation_mode(monkeypatch):
    """覆盖realsmoke运行态preflight拒绝unexpectedgenerationmode场景，断言状态码、持久化结果和副作用符合预期。"""
    script = _load_script("real_e2e_smoke")

    def fake_urlopen(_request, timeout):
        """替换真实调用并返回可控的fakeurlopen结果，用于覆盖成功或异常分支。"""
        return _JsonResponse(
            {
                "status": "ok",
                "testcase_generation": {"generation_mode": "deterministic_stub", "model": "stub"},
                "hercules": {
                    "adapter_name": "hercules_contract_stub",
                    "adapter_mode": "stub",
                    "llm_api_key_configured": False,
                },
            }
        )

    monkeypatch.setattr(script.urllib.request, "urlopen", fake_urlopen)
    args = SimpleNamespace(
        api_base="http://127.0.0.1:8000/api/v1",
        require_generation_mode="deepseek",
        require_adapter_name=None,
        require_adapter_mode=None,
        smoke_target="hercules",
    )

    with pytest.raises(RuntimeError, match="expected generation_mode=deepseek"):
        script.runtime_preflight(args)


def test_real_smoke_runtime_preflight_checks_selected_adapter(monkeypatch):
    """覆盖realsmoke运行态preflightchecksselected适配器场景，断言状态码、持久化结果和副作用符合预期。"""
    script = _load_script("real_e2e_smoke")

    def fake_urlopen(_request, timeout):
        """替换真实调用并返回可控的fakeurlopen结果，用于覆盖成功或异常分支。"""
        return _JsonResponse(
            {
                "status": "ok",
                "testcase_generation": {"generation_mode": "deterministic_stub", "model": "stub"},
                "hercules": {
                    "adapter_name": "hercules_contract_stub",
                    "adapter_mode": "stub",
                    "llm_api_key_configured": False,
                },
                "execution_adapters": {
                    "hercules": {
                        "adapter_name": "hercules_contract_stub",
                        "adapter_mode": "stub",
                    },
                    "playwright_agent": {
                        "adapter_name": "playwright_agent_cli",
                        "adapter_mode": "cli",
                    },
                    "api_direct": {
                        "adapter_name": "api_direct_http",
                        "adapter_mode": "http",
                    },
                    "unit_runner": {
                        "adapter_name": "unit_runner_subprocess",
                        "adapter_mode": "subprocess",
                    },
                },
            }
        )

    monkeypatch.setattr(script.urllib.request, "urlopen", fake_urlopen)
    args = SimpleNamespace(
        api_base="http://127.0.0.1:8000/api/v1",
        require_generation_mode=None,
        require_adapter_name="api_direct_http",
        require_adapter_mode="http",
        smoke_target="api_direct",
    )

    summary = script.runtime_preflight(args)

    assert summary["smoke_target"] == "api_direct"
    assert summary["target_adapter_name"] == "api_direct_http"
    assert summary["target_adapter_mode"] == "http"

    args.require_adapter_name = "playwright_agent_cli"
    args.require_adapter_mode = "cli"
    args.smoke_target = "playwright_agent"

    summary = script.runtime_preflight(args)

    assert summary["smoke_target"] == "playwright_agent"
    assert summary["target_adapter_name"] == "playwright_agent_cli"
    assert summary["target_adapter_mode"] == "cli"


def test_real_smoke_accepts_hercules_llm_generation_mode(monkeypatch):
    """覆盖realsmokeacceptsHerculesLLMgenerationmode场景，断言状态码、持久化结果和副作用符合预期。"""
    script = _load_script("real_e2e_smoke")
    monkeypatch.setattr(
        script.sys,
        "argv",
        ["real_e2e_smoke.py", "--require-generation-mode", "hercules_llm"],
    )

    args = script.parse_args()

    assert args.require_generation_mode == "hercules_llm"


def test_real_smoke_accepts_non_mobile_adapter_modes(monkeypatch):
    """覆盖realsmokeaccepts非移动端适配器modes场景，断言状态码、持久化结果和副作用符合预期。"""
    script = _load_script("real_e2e_smoke")
    monkeypatch.setattr(
        script.sys,
        "argv",
        [
            "real_e2e_smoke.py",
            "--smoke-target",
            "api_direct",
            "--require-adapter-name",
            "api_direct_http",
            "--require-adapter-mode",
            "http",
        ],
    )

    api_args = script.parse_args()

    assert api_args.smoke_target == "api_direct"
    assert api_args.require_adapter_mode == "http"

    monkeypatch.setattr(
        script.sys,
        "argv",
        [
            "real_e2e_smoke.py",
            "--smoke-target",
            "unit_runner",
            "--require-adapter-name",
            "unit_runner_subprocess",
            "--require-adapter-mode",
            "subprocess",
        ],
    )

    unit_args = script.parse_args()

    assert unit_args.smoke_target == "unit_runner"
    assert unit_args.require_adapter_mode == "subprocess"

    monkeypatch.setattr(
        script.sys,
        "argv",
        [
            "real_e2e_smoke.py",
            "--smoke-target",
            "playwright_agent",
            "--require-adapter-name",
            "playwright_agent_cli",
            "--require-adapter-mode",
            "cli",
        ],
    )

    playwright_args = script.parse_args()

    assert playwright_args.smoke_target == "playwright_agent"
    assert playwright_args.require_adapter_mode == "cli"


def test_real_smoke_builds_playwright_agent_ui_payload():
    """Playwright Agent smoke creates a UI spec with snapshot, screenshot, and MCP evidence requests."""
    script = _load_script("real_e2e_smoke")
    args = SimpleNamespace(
        base_url="https://example.test",
        api_expected_status_code=200,
        timeout_seconds=90,
    )

    compiled_artifact = script._non_mobile_compiled_artifact(args, "playwright_agent")
    agent_request = compiled_artifact["playwright_agent"]

    assert agent_request["url"] == "https://example.test"
    assert agent_request["commands"] == [
        {"action": "open", "url": "https://example.test"},
        {"action": "snapshot"},
        {"action": "screenshot", "filename": "screenshots/playwright-agent.png"},
    ]
    assert agent_request["mcp_config"] is True
    assert agent_request["timeout_seconds"] == 90
    assert script._non_mobile_health_checks(args, "playwright_agent") == [
        {
            "name": "homepage",
            "type": "http",
            "target": "https://example.test",
            "expected": {"status": 200},
        }
    ]
    assert script._non_mobile_assertions("playwright_agent")[0]["required_evidence"] == [
        "junit_xml",
        "agent_log",
        "screenshot",
    ]


def _load_script(name: str):
    """封装测试中的loadscript辅助步骤，让用例只关注被验证行为。"""
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _start_args(
    tmp_path: Path,
    *,
    enable_deepseek: bool = False,
    enable_hercules: bool = False,
    hercules_command: str = "uv run testzeus-hercules",
    hercules_cwd: str | None = None,
) -> SimpleNamespace:
    """封装测试中的startargs辅助步骤，让用例只关注被验证行为。"""
    return SimpleNamespace(
        host="127.0.0.1",
        port=8000,
        database_url="mysql+pymysql://root@127.0.0.1:3307/ai_test_platform_e2e",
        log_path=tmp_path / "backend.log",
        pid_path=tmp_path / "backend.pid",
        stop_existing=True,
        enable_deepseek=enable_deepseek,
        enable_hercules=enable_hercules,
        testcase_model="deepseek-v4-flash",
        hercules_model="deepseek-v4-flash",
        deepseek_base_url="https://api.deepseek.com",
        deepseek_preflight_timeout_seconds=30,
        skip_deepseek_api_preflight=False,
        hercules_command=hercules_command,
        hercules_cwd=hercules_cwd or str(tmp_path),
        hercules_timeout_seconds=1800,
        hercules_preflight_timeout_seconds=5,
        skip_hercules_cli_preflight=False,
        preflight_only=False,
        health_timeout_seconds=20,
    )


class _JsonResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        """封装测试中的init辅助步骤，让用例只关注被验证行为。"""
        self.payload = payload

    def __enter__(self):
        """封装测试中的enter辅助步骤，让用例只关注被验证行为。"""
        return self

    def __exit__(self, *_exc_info):
        """封装测试中的exit辅助步骤，让用例只关注被验证行为。"""
        return False

    def read(self) -> bytes:
        """支撑测试中的read路径，提供稳定夹具或断言辅助。"""
        return json.dumps(self.payload).encode("utf-8")

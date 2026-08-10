#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import shlex
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND / "src") not in sys.path:
    sys.path.insert(0, str(BACKEND / "src"))

from ai_test_platform.infrastructure.runtime_env import load_runtime_env

DEFAULT_DATABASE_URL = "mysql+pymysql://root@127.0.0.1:3307/ai_test_platform_e2e"
DEFAULT_HERCULES_CWD = Path("../testzeus-hercules")
DEFAULT_HERCULES_COMMAND = "uv run testzeus-hercules --disable-ublock"
DEFAULT_LOG_PATH = Path(".ai-test-platform/runtime/ai-test-platform-backend.log")
DEFAULT_PID_PATH = Path(".ai-test-platform/runtime/ai-test-platform-backend.pid")
SENSITIVE_KEYS = {
    "DEEPSEEK_API_KEY",
    "LLM_MODEL_API_KEY",
    "TESTCASE_LLM_API_KEY",
    "HERCULES_LLM_MODEL_API_KEY",
}
SENSITIVE_ARG_NAMES = {
    "--llm-model-api-key",
    "--portkey-api-key",
}


def parse_args() -> argparse.Namespace:
    """解析args输入并转换为平台内部可验证的结构化数据。"""
    parser = argparse.ArgumentParser(description="Start the backend with real MySQL and optional LLM/Hercules settings.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL)
    parser.add_argument(
        "--project-fixed-now",
        default=None,
        help="Freeze project timestamps to an ISO-8601 datetime, for example 2026-07-08T07:00:00+08:00.",
    )
    parser.add_argument("--log-path", type=Path, default=DEFAULT_LOG_PATH)
    parser.add_argument("--pid-path", type=Path, default=DEFAULT_PID_PATH)
    parser.add_argument("--stop-existing", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--enable-deepseek", action=argparse.BooleanOptionalAction, default=False)
    parser.add_argument("--enable-hercules", action=argparse.BooleanOptionalAction, default=False)
    parser.add_argument("--testcase-model", default=os.environ.get("TESTCASE_LLM_MODEL") or "deepseek-v4-flash")
    parser.add_argument("--hercules-model", default=os.environ.get("HERCULES_LLM_MODEL") or "deepseek-v4-flash")
    parser.add_argument("--deepseek-base-url", default=os.environ.get("TESTCASE_LLM_BASE_URL") or "https://api.deepseek.com")
    parser.add_argument(
        "--deepseek-preflight-timeout-seconds",
        type=int,
        default=int(os.environ.get("DEEPSEEK_PREFLIGHT_TIMEOUT_SECONDS") or "30"),
    )
    parser.add_argument("--skip-deepseek-api-preflight", action="store_true")
    parser.add_argument("--hercules-command", default=os.environ.get("HERCULES_COMMAND") or DEFAULT_HERCULES_COMMAND)
    parser.add_argument("--hercules-cwd", default=os.environ.get("HERCULES_CLI_CWD") or str(DEFAULT_HERCULES_CWD))
    parser.add_argument("--hercules-timeout-seconds", type=int, default=int(os.environ.get("HERCULES_TIMEOUT_SECONDS") or "1800"))
    parser.add_argument(
        "--hercules-preflight-timeout-seconds",
        type=int,
        default=int(os.environ.get("HERCULES_PREFLIGHT_TIMEOUT_SECONDS") or "60"),
    )
    parser.add_argument("--skip-hercules-cli-preflight", action="store_true")
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--health-timeout-seconds", type=int, default=20)
    return parser.parse_args()


def _resolve_repo_path(path: Path | str) -> Path:
    """从请求、配置、密钥引用和默认值中解析仓库路径，没有可用值时返回降级结果或显式错误。"""
    resolved = Path(path).expanduser()
    if resolved.is_absolute():
        return resolved
    return (ROOT / resolved).resolve()


def stop_existing(pid_path: Path, port: int) -> None:
    """停止existing占用的进程或运行资源，必要时执行强制终止。"""
    pid_path = _resolve_repo_path(pid_path)
    pids: set[int] = set()
    if pid_path.exists():
        try:
            value = int(pid_path.read_text(encoding="utf-8").strip())
            if value > 0:
                pids.add(value)
        except (OSError, ValueError):
            pass

    pids.update(_pids_listening_on_port(port))
    for pid in sorted(pids):
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            continue
    deadline = time.time() + 5
    while time.time() < deadline:
        if not any(_pid_exists(pid) for pid in pids):
            break
        time.sleep(0.2)
    for pid in sorted(pids):
        if _pid_exists(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def _pids_listening_on_port(port: int) -> set[int]:
    """封装平台模块中的PIDlisteningonport辅助计算，统一空值、类型和返回结构。"""
    try:
        output = subprocess.check_output(
            ["lsof", "-ti", f"TCP:{port}", "-sTCP:LISTEN"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return set()
    return {int(line) for line in output.splitlines() if line.strip().isdigit()}


def _pid_exists(pid: int) -> bool:
    """封装平台模块中的PIDexists辅助计算，统一空值、类型和返回结构。"""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def build_env(args: argparse.Namespace) -> dict[str, str]:
    """根据当前记录和输入参数生成环境变量，供后续校验、导出、回写或执行使用。"""
    source_env = load_runtime_env()
    env = dict(source_env)
    env.pop("DEEPSEEK_API_KEY", None)
    env["DATABASE_URL"] = args.database_url
    project_fixed_now = getattr(args, "project_fixed_now", None)
    if project_fixed_now:
        env["PROJECT_FIXED_NOW"] = project_fixed_now
    if args.enable_deepseek:
        api_key = source_env.get("TESTCASE_LLM_API_KEY") or source_env.get("DEEPSEEK_API_KEY")
        if not api_key:
            raise RuntimeError(
                "enable-deepseek requires TESTCASE_LLM_API_KEY or DEEPSEEK_API_KEY in the shell environment or secrets file"
            )
        env["TESTCASE_LLM_BASE_URL"] = args.deepseek_base_url
        env["TESTCASE_LLM_MODEL"] = args.testcase_model
        env["TESTCASE_LLM_API_KEY"] = api_key
    else:
        env.pop("TESTCASE_LLM_API_KEY", None)

    if args.enable_hercules:
        api_key = (
            source_env.get("HERCULES_LLM_MODEL_API_KEY")
            or source_env.get("DEEPSEEK_API_KEY")
            or source_env.get("TESTCASE_LLM_API_KEY")
        )
        if not api_key:
            raise RuntimeError(
                "enable-hercules requires HERCULES_LLM_MODEL_API_KEY, DEEPSEEK_API_KEY, or TESTCASE_LLM_API_KEY in the shell environment or secrets file"
            )
        env["HERCULES_ENABLED"] = "true"
        env["HERCULES_COMMAND"] = args.hercules_command
        env["HERCULES_CLI_CWD"] = args.hercules_cwd
        env["HERCULES_TIMEOUT_SECONDS"] = str(args.hercules_timeout_seconds)
        env["HERCULES_LLM_MODEL"] = args.hercules_model
        env["HERCULES_LLM_MODEL_API_TYPE"] = "openai"
        env["HERCULES_LLM_MODEL_BASE_URL"] = args.deepseek_base_url
        env["HERCULES_LLM_MODEL_API_KEY"] = api_key
    else:
        env["HERCULES_ENABLED"] = "false"
        env.pop("HERCULES_LLM_MODEL_API_KEY", None)
    return env


def run_preflight(args: argparse.Namespace, env: dict[str, str]) -> None:
    """串联当前函数主流程中的准备、调用、等待和结果检查步骤。"""
    backend_python = BACKEND / ".venv/bin/python"
    if not backend_python.exists():
        raise RuntimeError(f"backend virtualenv python not found: {backend_python}")
    if not args.database_url:
        raise RuntimeError("DATABASE_URL cannot be empty")
    if args.enable_deepseek:
        if not env.get("TESTCASE_LLM_API_KEY"):
            raise RuntimeError("DeepSeek generation is enabled but TESTCASE_LLM_API_KEY is not configured")
        if not args.skip_deepseek_api_preflight:
            _preflight_deepseek_api(
                args,
                env,
                api_key_env_name="TESTCASE_LLM_API_KEY",
                model=args.testcase_model,
                purpose="testcase generation",
            )
    if args.enable_hercules:
        if not args.skip_deepseek_api_preflight:
            _preflight_deepseek_api(
                args,
                env,
                api_key_env_name="HERCULES_LLM_MODEL_API_KEY",
                model=args.hercules_model,
                purpose="Hercules execution",
            )
        _preflight_hercules_cli(args, env)


def _preflight_deepseek_api(
    args: argparse.Namespace,
    env: dict[str, str],
    *,
    api_key_env_name: str,
    model: str,
    purpose: str,
) -> None:
    """封装平台模块中的preflightdeepseekAPI辅助计算，统一空值、类型和返回结构。"""
    api_key = env.get(api_key_env_name)
    if not api_key:
        raise RuntimeError(f"{purpose} requires {api_key_env_name} in the backend environment")

    url = f"{args.deepseek_base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "Return JSON only."},
            {"role": "user", "content": "Return {\"ok\": true}."},
        ],
        "temperature": 0,
        "max_tokens": 16,
        "response_format": {"type": "json_object"},
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=max(args.deepseek_preflight_timeout_seconds, 1)) as response:
            response_body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = _redact_and_trim(exc.read().decode("utf-8", errors="replace"), env)
        raise RuntimeError(
            f"DeepSeek API preflight failed for {purpose} "
            f"(model={model}, status={exc.code}, detail={detail!r})"
        ) from exc
    except urllib.error.URLError as exc:
        detail = _redact_and_trim(str(exc.reason), env)
        raise RuntimeError(
            f"DeepSeek API preflight failed for {purpose} "
            f"(model={model}, reason={detail})"
        ) from exc
    except TimeoutError as exc:
        raise RuntimeError(
            f"DeepSeek API preflight timed out for {purpose} "
            f"after {args.deepseek_preflight_timeout_seconds}s"
        ) from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"DeepSeek API preflight returned non-JSON response for {purpose}") from exc

    choices = response_body.get("choices")
    if not isinstance(choices, list) or not choices:
        safe_body = _redact_and_trim(json.dumps(response_body, ensure_ascii=False), env)
        raise RuntimeError(f"DeepSeek API preflight returned no choices for {purpose}: {safe_body}")


def _preflight_hercules_cli(args: argparse.Namespace, env: dict[str, str]) -> None:
    """封装平台模块中的preflightHerculesCLI辅助计算，统一空值、类型和返回结构。"""
    command = shlex.split(args.hercules_command)
    if not command:
        raise RuntimeError("HERCULES_COMMAND cannot be empty")

    cwd = _resolve_repo_path(args.hercules_cwd)
    if not cwd.exists():
        raise RuntimeError(f"HERCULES_CLI_CWD does not exist: {cwd}")
    if not cwd.is_dir():
        raise RuntimeError(f"HERCULES_CLI_CWD is not a directory: {cwd}")
    if not env.get("HERCULES_LLM_MODEL_API_KEY"):
        raise RuntimeError("Hercules is enabled but HERCULES_LLM_MODEL_API_KEY is not configured")
    if args.skip_hercules_cli_preflight:
        return

    help_command = [*command, "--help"]
    try:
        completed = subprocess.run(
            help_command,
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=max(args.hercules_preflight_timeout_seconds, 1),
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"Hercules CLI command was not found: {command[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"Hercules CLI preflight timed out after {args.hercules_preflight_timeout_seconds}s"
        ) from exc

    if completed.returncode != 0:
        stdout = _redact_and_trim(completed.stdout, env)
        stderr = _redact_and_trim(completed.stderr, env)
        safe_command = _redacted_command(help_command)
        raise RuntimeError(
            "Hercules CLI preflight failed "
            f"(exit_code={completed.returncode}, cwd={cwd}, command={safe_command}, "
            f"stdout={stdout!r}, stderr={stderr!r})"
        )


def _redact_and_trim(text: str, env: dict[str, str], max_length: int = 2000) -> str:
    """对trim中的密钥、token、账号或敏感片段做脱敏，避免进入日志和响应。"""
    redacted = text
    for key in SENSITIVE_KEYS:
        value = env.get(key)
        if value:
            redacted = redacted.replace(value, "<redacted>")
    if len(redacted) <= max_length:
        return redacted
    return redacted[:max_length] + "...<truncated>"


def _redacted_command(command: list[str]) -> str:
    """对脱敏后命令中的密钥、token、账号或敏感片段做脱敏，避免进入日志和响应。"""
    redacted: list[str] = []
    previous_sensitive = False
    for token in command:
        if previous_sensitive:
            redacted.append("***")
            previous_sensitive = False
            continue
        if token in SENSITIVE_ARG_NAMES:
            redacted.append(token)
            previous_sensitive = True
            continue
        if any(token.startswith(f"{name}=") for name in SENSITIVE_ARG_NAMES):
            name, _value = token.split("=", 1)
            redacted.append(f"{name}=***")
            continue
        redacted.append(token)
    return shlex.join(redacted)


def start_backend(args: argparse.Namespace, env: dict[str, str]) -> subprocess.Popen[bytes]:
    """启动backend运行进程，并返回后续健康检查需要的上下文。"""
    log_path = _resolve_repo_path(args.log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    stdout = log_path.open("ab")
    command = [
        str(BACKEND / ".venv/bin/python"),
        "-m",
        "uvicorn",
        "ai_test_platform.main:app",
        "--host",
        args.host,
        "--port",
        str(args.port),
    ]
    return subprocess.Popen(
        command,
        cwd=str(BACKEND),
        env=env,
        stdout=stdout,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )


def wait_ready(host: str, port: int, timeout_seconds: int) -> None:
    """轮询等待ready达到终态，超时或异常时抛出清晰错误。"""
    url = f"http://{host}:{port}/readyz"
    deadline = time.time() + timeout_seconds
    last_error: Exception | None = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                body = response.read().decode("utf-8", errors="replace")
                if response.status == 200 and '"status":"ok"' in body:
                    return
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
        time.sleep(0.5)
    raise RuntimeError(f"backend did not become ready at {url}: {last_error}")


def redacted_summary(env: dict[str, str], args: argparse.Namespace, pid: int) -> dict[str, object]:
    """汇总redacted 摘要摘要，保留关键数量、状态、错误和引用信息。"""
    keys = [
        "DATABASE_URL",
        "TESTCASE_LLM_BASE_URL",
        "TESTCASE_LLM_MODEL",
        "TESTCASE_LLM_API_KEY",
        "HERCULES_ENABLED",
        "HERCULES_COMMAND",
        "HERCULES_CLI_CWD",
        "HERCULES_LLM_MODEL",
        "HERCULES_LLM_MODEL_API_KEY",
    ]
    values: dict[str, object] = {}
    for key in keys:
        value = env.get(key)
        values[key] = "<set>" if key in SENSITIVE_KEYS and value else value
    return {
        "pid": pid,
        "url": f"http://{args.host}:{args.port}",
        "log_path": str(args.log_path),
        "pid_path": str(args.pid_path),
        "env": values,
    }


def main() -> int:
    """解析命令行参数并串联脚本主流程，异常时以非零退出码暴露给调用方。"""
    args = parse_args()
    env = build_env(args)
    run_preflight(args, env)
    if args.preflight_only:
        summary = redacted_summary(env, args, pid=0)
        summary["preflight_only"] = True
        print(summary)
        return 0
    if args.stop_existing:
        stop_existing(args.pid_path, args.port)
    process = start_backend(args, env)
    pid_path = _resolve_repo_path(args.pid_path)
    pid_path.write_text(f"{process.pid}\n", encoding="utf-8")
    wait_ready(args.host, args.port, args.health_timeout_seconds)
    print(redacted_summary(env, args, process.pid))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"start_real_backend failed: {exc}", file=sys.stderr)
        raise SystemExit(1)

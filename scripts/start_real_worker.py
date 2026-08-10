#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND / "src") not in sys.path:
    sys.path.insert(0, str(BACKEND / "src"))

from ai_test_platform.infrastructure.runtime_env import load_runtime_env

DEFAULT_DATABASE_URL = "mysql+pymysql://root@127.0.0.1:3307/ai_test_platform_e2e"
DEFAULT_HERCULES_CWD = "../testzeus-hercules"
DEFAULT_HERCULES_COMMAND = "uv run testzeus-hercules --disable-ublock"
DEFAULT_LOG_PATH = Path(".ai-test-platform/runtime/ai-test-platform-worker.log")
DEFAULT_PID_PATH = Path(".ai-test-platform/runtime/ai-test-platform-worker.pid")
SENSITIVE_KEYS = {
    "DEEPSEEK_API_KEY",
    "TESTCASE_LLM_API_KEY",
    "HERCULES_LLM_MODEL_API_KEY",
}


def parse_args() -> argparse.Namespace:
    """解析args输入并转换为平台内部可验证的结构化数据。"""
    parser = argparse.ArgumentParser(description="Start the real worker against MySQL and optional PR/MR status sync.")
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL)
    parser.add_argument("--worker-id", default=os.environ.get("WORKER_ID") or "real-worker")
    parser.add_argument("--poll-interval", type=float, default=float(os.environ.get("WORKER_POLL_INTERVAL_SECONDS") or "1"))
    parser.add_argument(
        "--sync-code-repair-statuses-interval",
        type=float,
        default=float(os.environ.get("CODE_REPAIR_STATUS_SYNC_INTERVAL_SECONDS") or "0"),
    )
    parser.add_argument(
        "--sync-code-repair-statuses-limit",
        type=int,
        default=int(os.environ.get("CODE_REPAIR_STATUS_SYNC_LIMIT") or "50"),
    )
    parser.add_argument("--log-path", type=Path, default=DEFAULT_LOG_PATH)
    parser.add_argument("--pid-path", type=Path, default=DEFAULT_PID_PATH)
    parser.add_argument("--stop-existing", action=argparse.BooleanOptionalAction, default=True)
    return parser.parse_args()


def _resolve_repo_path(path: Path | str) -> Path:
    """从请求、配置、密钥引用和默认值中解析仓库路径，没有可用值时返回降级结果或显式错误。"""
    resolved = Path(path).expanduser()
    if resolved.is_absolute():
        return resolved
    return (ROOT / resolved).resolve()


def stop_existing(pid_path: Path) -> None:
    """停止existing占用的进程或运行资源，必要时执行强制终止。"""
    pid_path = _resolve_repo_path(pid_path)
    if not pid_path.exists():
        return
    try:
        pid = int(pid_path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return
    if pid <= 0:
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.time() + 5
    while time.time() < deadline:
        if not _pid_exists(pid):
            return
        time.sleep(0.2)
    if _pid_exists(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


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
    env["DATABASE_URL"] = args.database_url
    env["TESTCASE_LLM_BASE_URL"] = env.get("TESTCASE_LLM_BASE_URL") or "https://api.deepseek.com"
    env["TESTCASE_LLM_MODEL"] = env.get("TESTCASE_LLM_MODEL") or "deepseek-v4-flash"
    if not env.get("TESTCASE_LLM_API_KEY") and source_env.get("DEEPSEEK_API_KEY"):
        env["TESTCASE_LLM_API_KEY"] = source_env["DEEPSEEK_API_KEY"]

    env["HERCULES_ENABLED"] = env.get("HERCULES_ENABLED") or "true"
    env["HERCULES_COMMAND"] = env.get("HERCULES_COMMAND") or DEFAULT_HERCULES_COMMAND
    env["HERCULES_CLI_CWD"] = env.get("HERCULES_CLI_CWD") or DEFAULT_HERCULES_CWD
    env["HERCULES_LLM_MODEL"] = env.get("HERCULES_LLM_MODEL") or "deepseek-v4-pro"
    env["HERCULES_LLM_MODEL_API_TYPE"] = env.get("HERCULES_LLM_MODEL_API_TYPE") or "openai"
    env["HERCULES_LLM_MODEL_BASE_URL"] = env.get("HERCULES_LLM_MODEL_BASE_URL") or env["TESTCASE_LLM_BASE_URL"]
    if not env.get("HERCULES_LLM_MODEL_API_KEY"):
        env["HERCULES_LLM_MODEL_API_KEY"] = source_env.get("DEEPSEEK_API_KEY") or env.get("TESTCASE_LLM_API_KEY") or ""
    env.pop("DEEPSEEK_API_KEY", None)
    return env


def redacted_env(env: dict[str, str]) -> dict[str, str]:
    """生成redacted 环境变量映射，并避免敏感值直接进入日志或响应。"""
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
        "CODE_REPAIR_STATUS_SYNC_INTERVAL_SECONDS",
        "CODE_REPAIR_STATUS_SYNC_LIMIT",
    ]
    return {key: ("<set>" if key in SENSITIVE_KEYS and env.get(key) else env.get(key, "")) for key in keys}


def main() -> int:
    """解析命令行参数并串联脚本主流程，异常时以非零退出码暴露给调用方。"""
    args = parse_args()
    backend_python = BACKEND / ".venv/bin/python"
    if not backend_python.exists():
        raise RuntimeError(f"backend virtualenv python not found: {backend_python}")
    if args.stop_existing:
        stop_existing(args.pid_path)

    env = build_env(args)
    env["CODE_REPAIR_STATUS_SYNC_INTERVAL_SECONDS"] = str(args.sync_code_repair_statuses_interval)
    env["CODE_REPAIR_STATUS_SYNC_LIMIT"] = str(args.sync_code_repair_statuses_limit)
    command = [
        str(backend_python),
        "-m",
        "ai_test_platform.workers.execution",
        "--worker-id",
        args.worker_id,
        "--poll-interval",
        str(args.poll_interval),
        "--sync-code-repair-statuses-interval",
        str(args.sync_code_repair_statuses_interval),
        "--sync-code-repair-statuses-limit",
        str(args.sync_code_repair_statuses_limit),
    ]
    log_path = _resolve_repo_path(args.log_path)
    pid_path = _resolve_repo_path(args.pid_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = log_path.open("ab")
    process = subprocess.Popen(
        command,
        cwd=ROOT,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    time.sleep(1)
    if process.poll() is not None:
        raise RuntimeError(f"worker exited during startup with code {process.returncode}; see {log_path}")
    pid_path.write_text(str(process.pid), encoding="utf-8")
    print(
        {
            "pid": process.pid,
            "log_path": str(args.log_path),
            "pid_path": str(args.pid_path),
            "worker_id": args.worker_id,
            "sync_interval_seconds": args.sync_code_repair_statuses_interval,
            "env": redacted_env(env),
        }
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PID_PATH = Path(".ai-test-platform/runtime/ai-test-platform-backend.pid")


def parse_args() -> argparse.Namespace:
    """解析args输入并转换为平台内部可验证的结构化数据。"""
    parser = argparse.ArgumentParser(description="Stop the local ai-test-platform backend.")
    parser.add_argument("--pid-path", type=Path, default=DEFAULT_PID_PATH)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--timeout-seconds", type=float, default=5.0)
    return parser.parse_args()


def _resolve_repo_path(path: Path | str) -> Path:
    """从请求、配置、密钥引用和默认值中解析仓库路径，没有可用值时返回降级结果或显式错误。"""
    resolved = Path(path).expanduser()
    if resolved.is_absolute():
        return resolved
    return (ROOT / resolved).resolve()


def pids_listening_on_port(port: int) -> set[int]:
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


def pid_exists(pid: int) -> bool:
    """封装平台模块中的PIDexists辅助计算，统一空值、类型和返回结构。"""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_pid(path: Path) -> int | None:
    """读取PID内容并做空值、编码或格式兼容处理，供后续解析步骤使用。"""
    if not path.exists():
        return None
    try:
        value = int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    return value if value > 0 else None


def stop_pids(pids: set[int], timeout_seconds: float) -> None:
    """停止PID占用的进程或运行资源，必要时执行强制终止。"""
    for pid in sorted(pids):
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if not any(pid_exists(pid) for pid in pids):
            return
        time.sleep(0.2)
    for pid in sorted(pids):
        if pid_exists(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def main() -> int:
    """解析命令行参数并串联脚本主流程，异常时以非零退出码暴露给调用方。"""
    args = parse_args()
    pid_path = _resolve_repo_path(args.pid_path)
    pids = pids_listening_on_port(args.port)
    pid = read_pid(pid_path)
    if pid:
        pids.add(pid)
    stop_pids(pids, args.timeout_seconds)
    if pid_path.exists():
        pid_path.unlink()
    print({"stopped_pids": sorted(pids), "port": args.port})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

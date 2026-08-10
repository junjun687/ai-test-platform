"""Helpers for the mutable runtime secrets env file.

LLM configuration updates are written to a project-owned env file instead of
editing source-controlled .env files. Process environment variables still win
when loading runtime values.
"""

from __future__ import annotations

import os
import shlex
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_SECRETS_ENV_DIR = ".ai-test-platform"
DEFAULT_SECRETS_ENV_FILENAME = "secrets.env"
SECRETS_ENV_OVERRIDE = "AI_TEST_PLATFORM_SECRETS_FILE"


def default_secrets_env_path() -> Path:
    """生成默认 secrets 环境变量路径映射，并避免敏感值直接进入日志或响应。"""

    override = os.environ.get(SECRETS_ENV_OVERRIDE)
    if override:
        path = Path(override).expanduser()
        return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()
    return PROJECT_ROOT / DEFAULT_SECRETS_ENV_DIR / DEFAULT_SECRETS_ENV_FILENAME


def load_secrets_env(path: Path | None = None) -> dict[str, str]:
    """从数据库、配置或文件中加载密钥环境变量，并把缺失情况转换成调用方可处理的结果。"""

    resolved = (path or default_secrets_env_path()).expanduser()
    if not resolved.is_absolute():
        resolved = (PROJECT_ROOT / resolved).resolve()
    if not resolved.exists():
        return {}
    if not resolved.is_file():
        raise RuntimeError(f"secrets env path is not a file: {resolved}")

    try:
        content = resolved.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"failed to read secrets env file: {resolved}") from exc

    values: dict[str, str] = {}
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line.removeprefix("export ").lstrip()
        if not line or "=" not in line:
            continue

        lexer = shlex.shlex(line, posix=True)
        lexer.whitespace_split = True
        lexer.commenters = "#"
        tokens = list(lexer)
        if len(tokens) != 1:
            continue

        key, value = tokens[0].split("=", maxsplit=1)
        key = key.strip()
        if not key:
            continue
        values[key] = value
    return values


def load_runtime_env() -> dict[str, str]:
    """从数据库、配置或文件中加载运行态环境变量，并把缺失情况转换成调用方可处理的结果。"""

    env = load_secrets_env()
    env.update(os.environ)
    return env


def write_secrets_env(updates: dict[str, str | None], path: Path | None = None) -> Path:
    """把密钥环境变量写入受控文件、产物目录或数据库记录，并返回后续可追踪的信息。"""

    resolved = (path or default_secrets_env_path()).expanduser()
    if not resolved.is_absolute():
        resolved = (PROJECT_ROOT / resolved).resolve()
    if resolved.exists() and not resolved.is_file():
        raise RuntimeError(f"secrets env path is not a file: {resolved}")

    lines = resolved.read_text(encoding="utf-8").splitlines() if resolved.exists() else []
    written_keys: set[str] = set()
    output: list[str] = []

    for raw_line in lines:
        key = _env_line_key(raw_line)
        if key is None or key not in updates:
            output.append(raw_line)
            continue
        written_keys.add(key)
        value = updates[key]
        if value is None:
            continue
        output.append(f"{key}={shlex.quote(value)}")

    for key in sorted(set(updates) - written_keys):
        value = updates[key]
        if value is not None:
            output.append(f"{key}={shlex.quote(value)}")

    resolved.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(output).rstrip()
    resolved.write_text(f"{content}\n" if content else "", encoding="utf-8")
    if os.name != "nt":
        resolved.chmod(0o600)
    return resolved


def _env_line_key(raw_line: str) -> str | None:
    """生成环境变量 linekey映射，并避免敏感值直接进入日志或响应。"""
    line = raw_line.strip()
    if not line or line.startswith("#"):
        return None
    if line.startswith("export "):
        line = line.removeprefix("export ").lstrip()
    if "=" not in line:
        return None
    key = line.split("=", maxsplit=1)[0].strip()
    return key or None

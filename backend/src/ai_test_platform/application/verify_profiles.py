from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path


class VerifyProfileError(ValueError):
    pass


@dataclass(slots=True)
class VerifyProfile:
    name: str
    executors: tuple[str, ...] = field(default_factory=tuple)
    required_artifacts: tuple[str, ...] = field(default_factory=tuple)
    required_non_empty_artifacts: tuple[str, ...] = field(default_factory=tuple)
    checklist_notes: tuple[str, ...] = field(default_factory=tuple)
    requires_approval_gate: bool = True

    @classmethod
    def from_dict(cls, name: str, data: dict[str, object]) -> "VerifyProfile":
        """从字典恢复 verify profile 配置，并补齐缺省字段。"""
        executors = tuple(
            _normalize_value(item)
            for item in _coerce_sequence(data.get("executors"), [name])
            if _normalize_value(item)
        )
        if not executors:
            executors = (_normalize_name(name),)
        required_artifacts = tuple(
            _normalize_value(item)
            for item in _coerce_sequence(data.get("required_artifacts"), [])
            if _normalize_value(item)
        )
        required_non_empty_artifacts = tuple(
            _normalize_value(item)
            for item in _coerce_sequence(data.get("required_non_empty_artifacts"), [])
            if _normalize_value(item)
        )
        checklist_notes = tuple(
            str(item).strip()
            for item in _coerce_sequence(data.get("checklist_notes"), [])
            if str(item).strip()
        )
        return cls(
            name=_normalize_name(name),
            executors=executors,
            required_artifacts=required_artifacts,
            required_non_empty_artifacts=required_non_empty_artifacts,
            checklist_notes=checklist_notes,
            requires_approval_gate=bool(data.get("requires_approval_gate", True)),
        )

    def to_dict(self) -> dict[str, object]:
        """把 verify profile 配置转换为可持久化字典。"""
        return {
            "name": self.name,
            "executors": list(self.executors),
            "required_artifacts": list(self.required_artifacts),
            "required_non_empty_artifacts": list(self.required_non_empty_artifacts),
            "checklist_notes": list(self.checklist_notes),
            "requires_approval_gate": self.requires_approval_gate,
        }


@dataclass(slots=True)
class VerifyProfileRegistry:
    profiles: dict[str, VerifyProfile] = field(default_factory=dict)

    def profile_for(self, executor: str) -> VerifyProfile:
        """按执行器名称选择对应 verify profile，缺失时返回默认 profile。"""
        executor_name = _normalize_name(executor)
        for profile in self.profiles.values():
            if executor_name in profile.executors:
                return profile
        manual_profile = self.profiles.get("manual")
        if manual_profile is not None:
            return manual_profile
        if self.profiles:
            return next(iter(self.profiles.values()))
        raise VerifyProfileError("verify profile registry is empty")

    def to_dict(self) -> dict[str, object]:
        """把 verify profile 配置转换为可持久化字典。"""
        return {"profiles": {name: profile.to_dict() for name, profile in self.profiles.items()}}

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "VerifyProfileRegistry":
        """从字典恢复 verify profile 配置，并补齐缺省字段。"""
        raw_profiles = data.get("profiles", data)
        if not isinstance(raw_profiles, dict):
            raise VerifyProfileError("verify profile payload must contain a profiles mapping")
        profiles: dict[str, VerifyProfile] = {}
        executor_index: dict[str, str] = {}
        for name, payload in raw_profiles.items():
            if not isinstance(payload, dict):
                raise VerifyProfileError(f"verify profile must be an object: {name}")
            profile_name = _normalize_name(name)
            if not profile_name:
                raise VerifyProfileError("verify profile is missing a name")
            profile = VerifyProfile.from_dict(profile_name, payload)
            for executor in profile.executors:
                previous = executor_index.get(executor)
                if previous is not None and previous != profile_name:
                    raise VerifyProfileError(f"duplicate verify profile mapping for executor: {executor}")
                executor_index[executor] = profile_name
            profiles[profile_name] = profile
        return cls(profiles=profiles)

    @classmethod
    def from_file(cls, path: str | Path) -> "VerifyProfileRegistry":
        """从 JSON 文件读取 verify profile 配置。"""
        resolved = Path(path)
        payload = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise VerifyProfileError("verify profile file must contain a mapping")
        return cls.from_dict(payload)

    @classmethod
    @lru_cache(maxsize=1)
    def default(cls) -> "VerifyProfileRegistry":
        """返回平台内置默认 verify profile。"""
        default_path = Path(__file__).resolve().parents[3] / "configs" / "verify_profiles.json"
        if default_path.exists():
            try:
                return cls.from_file(default_path)
            except (OSError, json.JSONDecodeError, VerifyProfileError):
                pass
        return cls.from_dict(
            {
                "profiles": {
                    "hercules": {
                        "executors": ["hercules"],
                        "required_artifacts": ["junit_xml", "html_report", "agent_log", "evidence_manifest"],
                        "required_non_empty_artifacts": ["junit_xml", "html_report", "evidence_manifest"],
                        "checklist_notes": [
                            "需要保留 JUnit、HTML 报告和执行日志。",
                            "若启用网络抓取，证据清单应能回指到截图或视频。",
                        ],
                    },
                    "playwright_agent": {
                        "executors": ["playwright_agent"],
                        "required_artifacts": ["junit_xml", "agent_log", "planner_log", "trace", "evidence_manifest"],
                        "required_non_empty_artifacts": ["junit_xml", "agent_log", "planner_log", "trace", "evidence_manifest"],
                        "checklist_notes": [
                            "Playwright Agent 执行必须保留 JUnit、CLI 日志、MCP 配置、结构化结果和证据清单。",
                            "accessibility snapshot 是页面证据输入，写操作仍需遵守环境风险策略与审批。",
                        ],
                    },
                    "api_direct": {
                        "executors": ["api_direct"],
                        "required_artifacts": ["junit_xml", "network_log", "evidence_manifest"],
                        "required_non_empty_artifacts": ["junit_xml", "network_log", "evidence_manifest"],
                        "checklist_notes": [
                            "API 直连执行至少要保留 JUnit、网络日志和证据清单。",
                            "响应断言应能从网络日志或 JUnit 结果中复核。",
                        ],
                    },
                    "unit_runner": {
                        "executors": ["unit_runner"],
                        "required_artifacts": ["junit_xml", "agent_log", "evidence_manifest"],
                        "required_non_empty_artifacts": ["junit_xml", "evidence_manifest"],
                        "checklist_notes": [
                            "单测/集成执行应保留 JUnit 和执行日志。",
                            "失败时要能从证据清单回到原始输出。",
                        ],
                    },
                    "appium": {
                        "executors": ["appium"],
                        "required_artifacts": [
                            "junit_xml",
                            "appium_request",
                            "appium_result",
                            "agent_log",
                            "screenshot",
                            "video",
                            "evidence_manifest",
                        ],
                        "required_non_empty_artifacts": [
                            "junit_xml",
                            "appium_request",
                            "appium_result",
                            "agent_log",
                            "screenshot",
                            "video",
                            "evidence_manifest",
                        ],
                        "checklist_notes": [
                            "Appium 执行必须保留请求、结果、设备日志、截图、视频和 JUnit。",
                            "模拟模式不得声明真实设备执行通过，但证据结构必须满足移动端治理闭环。",
                        ],
                    },
                    "manual": {
                        "executors": ["manual"],
                        "required_artifacts": [],
                        "required_non_empty_artifacts": [],
                        "checklist_notes": [
                            "人工执行不强制要求自动化产物。",
                            "结果需要人工复核或补充证据时再进入回写闭环。",
                        ],
                    },
                }
            }
        )


def _coerce_sequence(value: object | None, fallback: list[object]) -> list[object]:
    """把sequence转换为平台期望的类型和默认值，避免下游处理分支反复兼容。"""
    if value is None:
        return list(fallback)
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _normalize_name(value: object) -> str:
    """把name统一到平台契约允许的字段、枚举和默认值范围内。"""
    return str(value).strip().lower().replace("-", "_")


def _normalize_value(value: object) -> str:
    """把value统一到平台契约允许的字段、枚举和默认值范围内。"""
    return str(value).strip()

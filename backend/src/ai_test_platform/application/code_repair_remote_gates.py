"""Pure summaries for GitHub and GitLab merge gates."""

from __future__ import annotations

from typing import Any

def _github_approval_policy_summary(
    *,
    branch_protection: dict[str, Any],
    reviews: list[dict[str, Any]] | None,
    head_sha: str,
) -> dict[str, Any]:
    """解析GitHub 审批策略摘要提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    required_reviews = dict(branch_protection.get("required_pull_request_reviews") or {})
    required_approving_review_count = required_reviews.get("required_approving_review_count")
    if required_approving_review_count is None:
        required_approving_review_count_int = 0
    else:
        try:
            required_approving_review_count_int = int(required_approving_review_count)
        except (TypeError, ValueError):
            required_approving_review_count_int = 0
    dismiss_stale_reviews = _github_enabled_value(required_reviews.get("dismiss_stale_reviews"))
    require_code_owner_reviews = _github_enabled_value(required_reviews.get("require_code_owner_reviews"))
    require_last_push_approval = _github_enabled_value(required_reviews.get("require_last_push_approval"))
    required = bool(
        required_approving_review_count_int > 0
        or dismiss_stale_reviews
        or require_code_owner_reviews
        or require_last_push_approval
    )

    if reviews is None:
        status = "unknown" if required else "not_required"
        return {
            "status": status,
            "required": required,
            "required_approving_review_count": required_approving_review_count_int,
            "dismiss_stale_reviews": dismiss_stale_reviews,
            "require_code_owner_reviews": require_code_owner_reviews,
            "require_last_push_approval": require_last_push_approval,
            "approving_review_count": 0,
            "approving_reviewers": [],
            "blocking_reviewers": [],
            "stale_approvals": [],
            "review_count": 0,
            "latest_reviews": [],
            "blocking_reasons": ["reviews_unavailable"] if required else [],
            "source": "github_reviews",
        }

    latest_reviews: dict[str, dict[str, Any]] = {}
    for review in sorted(reviews, key=_github_review_sort_key):
        reviewer = _github_review_login(review)
        if not reviewer:
            continue
        latest_reviews[reviewer] = {
            "reviewer": reviewer,
            "state": _github_review_state(review),
            "commit_id": review.get("commit_id"),
            "submitted_at": review.get("submitted_at"),
            "author_association": review.get("author_association"),
        }
    approving_reviews = [item for item in latest_reviews.values() if item["state"] == "approved"]
    blocking_reviews = [item for item in latest_reviews.values() if item["state"] == "changes_requested"]
    stale_approvals = [
        item
        for item in approving_reviews
        if head_sha and item.get("commit_id") and str(item["commit_id"]) != head_sha
    ]

    blocking_reasons: list[str] = []
    if blocking_reviews:
        blocking_reasons.append("changes_requested")
    if required_approving_review_count_int > 0 and len(approving_reviews) < required_approving_review_count_int:
        blocking_reasons.append(
            f"missing_approvals:{required_approving_review_count_int - len(approving_reviews)}"
        )
    if stale_approvals and (dismiss_stale_reviews or require_last_push_approval):
        blocking_reasons.append("stale_approvals")

    if not required:
        status = "not_required"
    elif blocking_reasons:
        status = "blocked"
    else:
        status = "passed"
    return {
        "status": status,
        "required": required,
        "required_approving_review_count": required_approving_review_count_int,
        "dismiss_stale_reviews": dismiss_stale_reviews,
        "require_code_owner_reviews": require_code_owner_reviews,
        "require_last_push_approval": require_last_push_approval,
        "approving_review_count": len(approving_reviews),
        "approving_reviewers": [item["reviewer"] for item in approving_reviews],
        "blocking_reviewers": [item["reviewer"] for item in blocking_reviews],
        "stale_approvals": [item["reviewer"] for item in stale_approvals],
        "review_count": len(latest_reviews),
        "latest_reviews": list(latest_reviews.values()),
        "blocking_reasons": blocking_reasons,
        "source": "github_reviews",
    }


def _github_review_sort_key(review: Any) -> tuple[str, int]:
    """解析GitHub 复核 sortkey提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not isinstance(review, dict):
        return ("", 0)
    submitted_at = str(review.get("submitted_at") or "")
    review_id = review.get("id")
    try:
        review_id_int = int(review_id)
    except (TypeError, ValueError):
        review_id_int = 0
    return (submitted_at, review_id_int)


def _github_review_login(review: Any) -> str | None:
    """解析GitHub 复核 login提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not isinstance(review, dict):
        return None
    user = review.get("user") if isinstance(review.get("user"), dict) else {}
    login = user.get("login") if isinstance(user, dict) else None
    if login:
        return str(login)
    author = review.get("author")
    if isinstance(author, dict) and author.get("login"):
        return str(author["login"])
    return None


def _github_review_state(review: Any) -> str:
    """解析GitHub 复核 state提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not isinstance(review, dict):
        return "unknown"
    return str(review.get("state") or "unknown").strip().lower()


def _github_branch_protection_summary(
    protection: dict[str, Any] | None,
    *,
    required_signatures: dict[str, Any] | None = None,
    required_signatures_raw: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """解析GitHub 分支保护摘要提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    required_signatures_summary = dict(required_signatures or {})
    if protection is None:
        return {
            "status": "unknown",
            "required_status_checks_enabled": None,
            "required_pull_request_reviews_enabled": None,
            "required_linear_history_enabled": None,
            "required_conversation_resolution_enabled": None,
            "enforce_admins_enabled": None,
            "allow_force_pushes_enabled": None,
            "allow_deletions_enabled": None,
            "block_creations_enabled": None,
            "lock_branch_enabled": None,
            "allow_fork_syncing_enabled": None,
            "required_signatures_enabled": None,
            "required_status_checks": {},
            "required_pull_request_reviews": {},
            "restrictions": {},
            "required_signatures": required_signatures_summary,
            "raw": {},
        }
    required_status_checks = protection.get("required_status_checks")
    required_pull_request_reviews = protection.get("required_pull_request_reviews")
    restrictions = protection.get("restrictions")
    raw = {
        key: value
        for key, value in protection.items()
        if key
        in {
            "required_status_checks",
            "required_pull_request_reviews",
            "restrictions",
            "required_linear_history",
            "required_conversation_resolution",
            "enforce_admins",
            "allow_force_pushes",
            "allow_deletions",
            "block_creations",
            "lock_branch",
            "allow_fork_syncing",
            "required_signatures",
        }
    }
    if required_signatures_raw is not None:
        raw["required_signatures"] = required_signatures_raw
    return {
        "status": "protected",
        "required_status_checks_enabled": isinstance(required_status_checks, dict),
        "required_status_checks": _github_required_status_checks_summary(required_status_checks),
        "required_pull_request_reviews_enabled": isinstance(required_pull_request_reviews, dict),
        "required_pull_request_reviews": _github_required_pull_request_reviews_summary(required_pull_request_reviews),
        "required_linear_history_enabled": _github_enabled_value(protection.get("required_linear_history")),
        "required_conversation_resolution_enabled": _github_enabled_value(
            protection.get("required_conversation_resolution")
        ),
        "enforce_admins_enabled": _github_enabled_value(protection.get("enforce_admins")),
        "allow_force_pushes_enabled": _github_enabled_value(protection.get("allow_force_pushes")),
        "allow_deletions_enabled": _github_enabled_value(protection.get("allow_deletions")),
        "block_creations_enabled": _github_enabled_value(protection.get("block_creations")),
        "lock_branch_enabled": _github_enabled_value(protection.get("lock_branch")),
        "allow_fork_syncing_enabled": _github_enabled_value(protection.get("allow_fork_syncing")),
        "required_signatures_enabled": required_signatures_summary.get("enabled"),
        "required_signatures": required_signatures_summary,
        "restrictions": _github_branch_restrictions_summary(restrictions),
        "raw": raw,
    }


def _github_required_signatures_summary(
    *,
    required_signatures: dict[str, Any] | None,
    commit_signature: dict[str, Any] | None,
) -> dict[str, Any]:
    """解析GitHubrequired 签名摘要提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if required_signatures is None and commit_signature is None:
        return {}
    enabled = _github_enabled_value(required_signatures.get("enabled")) if isinstance(required_signatures, dict) else None
    if enabled is True:
        if commit_signature is None:
            status = "unknown"
        elif commit_signature.get("verified") is True:
            status = "passed"
        elif commit_signature.get("verified") is False:
            status = "blocked"
        else:
            status = "unknown"
    elif enabled is False:
        status = "not_required"
    else:
        status = "unknown"
    return {
        "status": status,
        "required": bool(enabled),
        "enabled": enabled,
        "url": required_signatures.get("url") if isinstance(required_signatures, dict) else None,
        "verified": commit_signature.get("verified") if commit_signature else None,
        "reason": commit_signature.get("reason") if commit_signature else None,
        "verified_at": commit_signature.get("verified_at") if commit_signature else None,
        "commit_sha": commit_signature.get("sha") if commit_signature else None,
        "source": "github_required_signatures",
    }


def _github_commit_signature_summary(commit_response: dict[str, Any] | None) -> dict[str, Any] | None:
    """解析GitHub 提交签名摘要提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not isinstance(commit_response, dict):
        return None
    commit = commit_response.get("commit") if isinstance(commit_response.get("commit"), dict) else {}
    verification = commit.get("verification") if isinstance(commit, dict) else {}
    if not isinstance(verification, dict):
        return None
    return {
        "sha": commit_response.get("sha"),
        "verified": verification.get("verified"),
        "reason": verification.get("reason"),
        "verified_at": verification.get("verified_at"),
    }


def _github_required_status_checks_summary(required_status_checks: dict[str, Any] | None) -> dict[str, Any]:
    """解析GitHubrequired 状态检查摘要提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not isinstance(required_status_checks, dict):
        return {}
    return {
        "enforcement_level": required_status_checks.get("enforcement_level"),
        "contexts": [str(item) for item in required_status_checks.get("contexts") or [] if item],
        "checks": _github_required_status_checks_checks(required_status_checks.get("checks")),
        "url": required_status_checks.get("url"),
    }


def _github_required_status_checks_checks(checks: Any) -> list[dict[str, Any]]:
    """解析GitHubrequired 状态检查检查提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not isinstance(checks, list):
        return []
    results: list[dict[str, Any]] = []
    for item in checks:
        if not isinstance(item, dict):
            continue
        results.append(
            {
                "context": item.get("context"),
                "app_id": item.get("app_id"),
                "app_slug": item.get("app_slug"),
                "integration_id": item.get("integration_id"),
                "strict": item.get("strict"),
            }
        )
    return results


def _github_required_pull_request_reviews_summary(required_pull_request_reviews: dict[str, Any] | None) -> dict[str, Any]:
    """解析GitHubrequired 拉取请求复核摘要提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not isinstance(required_pull_request_reviews, dict):
        return {}
    return {
        "required_approving_review_count": required_pull_request_reviews.get("required_approving_review_count"),
        "dismiss_stale_reviews": required_pull_request_reviews.get("dismiss_stale_reviews"),
        "require_code_owner_reviews": required_pull_request_reviews.get("require_code_owner_reviews"),
        "require_last_push_approval": required_pull_request_reviews.get("require_last_push_approval"),
        "bypass_pull_request_allowances": required_pull_request_reviews.get("bypass_pull_request_allowances") or {},
        "dismissal_restrictions": required_pull_request_reviews.get("dismissal_restrictions") or {},
        "url": required_pull_request_reviews.get("url"),
    }


def _github_branch_restrictions_summary(restrictions: Any) -> dict[str, Any]:
    """解析GitHub 分支 restrictions 摘要提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not isinstance(restrictions, dict):
        return {}
    return {
        "users": restrictions.get("users") or [],
        "teams": restrictions.get("teams") or [],
        "apps": restrictions.get("apps") or [],
    }


def _github_required_contexts(protection: dict[str, Any] | None) -> list[str]:
    """解析GitHubrequired 上下文提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not isinstance(protection, dict):
        return []
    required_status_checks = protection.get("required_status_checks")
    if not isinstance(required_status_checks, dict):
        return []
    values: list[str] = []
    contexts = required_status_checks.get("contexts")
    if isinstance(contexts, list):
        values.extend(str(item) for item in contexts if item)
    checks = required_status_checks.get("checks")
    if isinstance(checks, list):
        for check in checks:
            if isinstance(check, dict) and check.get("context"):
                values.append(str(check["context"]))
    return list(dict.fromkeys(values))


def _gitlab_approval_policy_summary(
    *,
    protected_branch: dict[str, Any],
    approvals_response: dict[str, Any] | None,
) -> dict[str, Any]:
    """解析GitLab 审批策略摘要提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    code_owner_approval_required = protected_branch.get("code_owner_approval_required")
    approvals_required_raw = approvals_response.get("approvals_required") if approvals_response else None
    if approvals_required_raw is None:
        approvals_required = 0
    else:
        try:
            approvals_required = int(approvals_required_raw)
        except (TypeError, ValueError):
            approvals_required = 0
    approvals_left_raw = approvals_response.get("approvals_left") if approvals_response else None
    approvals_left = None
    if approvals_left_raw is not None:
        try:
            approvals_left = int(approvals_left_raw)
        except (TypeError, ValueError):
            approvals_left = None
    approved_by = _gitlab_approval_people_summary(approvals_response.get("approved_by") if approvals_response else None)
    approval_rules = _gitlab_approval_rules_summary(approvals_response.get("rules") if approvals_response else None)
    required = bool(approvals_required > 0 or code_owner_approval_required)
    if approvals_response is None:
        status = "unknown" if required else "not_required"
        blocking_reasons = ["approvals_unavailable"] if required else []
    else:
        if approvals_left is None and approvals_required > 0:
            approvals_left = max(approvals_required - len(approved_by), 0)
        blocking_reasons = []
        if approvals_left is not None and approvals_left > 0:
            blocking_reasons.append(f"missing_approvals:{approvals_left}")
        status = "blocked" if blocking_reasons else ("passed" if required else "not_required")
    return {
        "status": status,
        "required": required,
        "approvals_required": approvals_required,
        "approvals_left": approvals_left,
        "approved_by": approved_by,
        "approval_rules": approval_rules,
        "approval_rules_count": len(approval_rules),
        "code_owner_approval_required": code_owner_approval_required,
        "blocking_reasons": blocking_reasons,
        "source": "gitlab_approvals",
    }


def _gitlab_approval_people_summary(people: Any) -> list[dict[str, Any]]:
    """解析GitLab 审批 people 摘要提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not isinstance(people, list):
        return []
    summary: list[dict[str, Any]] = []
    for item in people:
        if not isinstance(item, dict):
            continue
        user = item.get("user") if isinstance(item.get("user"), dict) else item
        summary.append(
            {
                "user_id": user.get("id"),
                "username": user.get("username"),
                "name": user.get("name"),
                "state": item.get("state") or user.get("state"),
                "web_url": user.get("web_url"),
                "avatar_url": user.get("avatar_url"),
            }
        )
    return summary


def _gitlab_approval_groups_summary(groups: Any) -> list[dict[str, Any]]:
    """解析GitLab 审批 groups 摘要提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not isinstance(groups, list):
        return []
    summary: list[dict[str, Any]] = []
    for item in groups:
        if not isinstance(item, dict):
            continue
        summary.append(
            {
                "group_id": item.get("id"),
                "name": item.get("name"),
                "full_path": item.get("full_path"),
                "path": item.get("path"),
                "state": item.get("state"),
            }
        )
    return summary


def _gitlab_approval_rules_summary(rules: Any) -> list[dict[str, Any]]:
    """解析GitLab 审批 rules 摘要提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not isinstance(rules, list):
        return []
    summary: list[dict[str, Any]] = []
    for item in rules:
        if not isinstance(item, dict):
            continue
        summary.append(
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "rule_type": item.get("rule_type"),
                "report_type": item.get("report_type"),
                "approvals_required": item.get("approvals_required"),
                "approved": item.get("approved"),
                "eligible_approvers": _gitlab_approval_people_summary(item.get("eligible_approvers")),
                "users": _gitlab_approval_people_summary(item.get("users")),
                "groups": _gitlab_approval_groups_summary(item.get("groups")),
                "contains_hidden_groups": item.get("contains_hidden_groups"),
                "applies_to_all_protected_branches": item.get("applies_to_all_protected_branches"),
                "protected_branches": item.get("protected_branches") or [],
            }
        )
    return summary


def _code_repair_remote_gate_summary(
    *,
    provider: str,
    pull_request_status: str,
    branch_protection: dict[str, Any],
    required_checks: dict[str, Any],
    approval_policy: dict[str, Any],
    required_signatures: dict[str, Any] | None = None,
    mergeable: bool | None = None,
    mergeable_state: str | None = None,
    detailed_merge_status: str | None = None,
) -> dict[str, Any]:
    """把远端状态检查、审批和分支保护汇总成代码修复合并门禁摘要。"""
    branch_status = str(branch_protection.get("status") or "unknown")
    checks_state = str(required_checks.get("state") or "unknown")
    approval_status = str(approval_policy.get("status") or "not_required")
    approval_required = bool(approval_policy.get("required"))
    signature_status = str((required_signatures or {}).get("status") or "unknown")
    signature_required = bool((required_signatures or {}).get("required"))

    blockers: list[str] = []
    if branch_status == "unknown":
        blockers.append("branch_protection_unavailable")
    if checks_state != "passed":
        blockers.append(f"required_checks:{checks_state}")
    if approval_required and approval_status in {"blocked", "unknown"}:
        blockers.append(f"approval_policy:{approval_status}")
    if signature_required and signature_status in {"blocked", "unknown"}:
        blockers.append(f"required_signatures:{signature_status}")
    active_pull_request = pull_request_status in {"open", "opened"}
    if active_pull_request:
        if mergeable is False:
            blockers.append("mergeable:false")
        if provider == "github" and mergeable_state in {"blocked", "dirty", "behind", "draft", "unstable"}:
            blockers.append(f"mergeable_state:{mergeable_state}")
        if provider == "gitlab" and detailed_merge_status and detailed_merge_status not in {
            "mergeable",
            "can_be_merged",
            "unchecked",
        }:
            blockers.append(f"detailed_merge_status:{detailed_merge_status}")

    status = "passed" if not blockers else "blocked"
    return {
        "provider": provider,
        "status": status,
        "can_merge": status == "passed",
        "blockers": blockers,
        "pull_request_status": pull_request_status,
        "branch_protection_status": branch_status,
        "required_checks_state": checks_state,
        "approval_policy_status": approval_status,
        "approval_required": approval_required,
        "required_signatures_status": signature_status,
        "required_signatures_required": signature_required,
        "mergeable": mergeable,
        "mergeable_state": mergeable_state,
        "detailed_merge_status": detailed_merge_status,
        "branch_protection": branch_protection,
        "required_checks": required_checks,
        "approval_policy": approval_policy,
        "required_signatures": required_signatures or {},
    }


def _gitlab_branch_protection_summary(protected_branch: dict[str, Any] | None) -> dict[str, Any]:
    """解析GitLab 分支保护摘要提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if protected_branch is None:
        return {
            "status": "unknown",
            "name": None,
            "push_access_levels": [],
            "merge_access_levels": [],
            "unprotect_access_levels": [],
            "allowed_to_push": [],
            "allowed_to_merge": [],
            "allowed_to_unprotect": [],
            "allow_force_push": None,
            "code_owner_approval_required": None,
            "merge_method": None,
            "deploy_key_id": None,
            "raw": {},
        }
    return {
        "status": "protected",
        "name": protected_branch.get("name"),
        "push_access_levels": protected_branch.get("push_access_levels") or [],
        "merge_access_levels": protected_branch.get("merge_access_levels") or [],
        "unprotect_access_levels": protected_branch.get("unprotect_access_levels") or [],
        "allowed_to_push": protected_branch.get("allowed_to_push") or [],
        "allowed_to_merge": protected_branch.get("allowed_to_merge") or [],
        "allowed_to_unprotect": protected_branch.get("allowed_to_unprotect") or [],
        "allow_force_push": protected_branch.get("allow_force_push"),
        "code_owner_approval_required": protected_branch.get("code_owner_approval_required"),
        "merge_method": protected_branch.get("merge_method"),
        "deploy_key_id": protected_branch.get("deploy_key_id"),
        "raw": {
            key: value
            for key, value in protected_branch.items()
            if key
            in {
                "name",
                "push_access_levels",
                "merge_access_levels",
                "unprotect_access_levels",
                "allowed_to_push",
                "allowed_to_merge",
                "allowed_to_unprotect",
                "allow_force_push",
                "code_owner_approval_required",
                "merge_method",
                "deploy_key_id",
            }
        },
    }


def _github_enabled_value(value: Any) -> bool | None:
    """解析GitHubenabledvalue提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if isinstance(value, dict):
        enabled = value.get("enabled")
        return bool(enabled) if enabled is not None else None
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    return bool(value)


def _github_check_runs_state(details: dict[str, dict[str, Any]]) -> str | None:
    """解析GitHub 检查运行 state提供方返回的数据，提取平台门禁和状态同步需要的字段。"""
    if not details:
        return None
    states = [str(detail.get("state") or "").lower() for detail in details.values() if detail.get("source") == "check_run"]
    if not states:
        return None
    if any(state in {"failure", "cancelled", "timed_out", "action_required", "startup_failure", "stale"} for state in states):
        return "failed"
    if any(state in {"queued", "in_progress", "pending", "waiting"} for state in states):
        return "pending"
    if any(state in {"success", "passed", "skipped", "neutral"} for state in states):
        return "success"
    return "unknown"


def _check_state_passed(value: Any) -> bool:
    """判断远端检查状态是否属于通过集合。"""
    return str(value or "").lower() in {"success", "passed", "skipped", "neutral"}


def _check_state_failed(value: Any) -> bool:
    """判断远端检查状态是否属于失败集合。"""
    return not _check_state_passed(value)


def _all_optional_check_runs_passed(details: dict[str, dict[str, Any]]) -> bool:
    """确认所有可选检查都没有失败或取消状态。"""
    return all(_check_state_passed(detail.get("state")) for detail in details.values())



"""Versioned API router composition.

Each v1 module owns its resource-level paths; this file only mounts them under
stable prefixes so frontend clients have a single /api/v1 surface.
"""

from __future__ import annotations

from fastapi import APIRouter

from ai_test_platform.api.v1.code_repair import router as code_repair_router
from ai_test_platform.api.v1.code_repositories import router as code_repository_router
from ai_test_platform.api.v1.data_bundles import router as data_bundle_router
from ai_test_platform.api.v1.audit import router as audit_router
from ai_test_platform.api.v1.env_profiles import router as env_profile_router
from ai_test_platform.api.v1.ci import router as ci_router
from ai_test_platform.api.v1.execution_batches import router as execution_batch_router
from ai_test_platform.api.v1.execution import router as execution_router
from ai_test_platform.api.v1.governance import router as governance_router
from ai_test_platform.api.v1.jobs import router as job_router
from ai_test_platform.api.v1.llm_config import router as llm_config_router
from ai_test_platform.api.v1.mainline import router as mainline_router
from ai_test_platform.api.v1.observability import router as observability_router
from ai_test_platform.api.v1.platform import router as platform_router
from ai_test_platform.api.v1.workbench import router as workbench_router
from ai_test_platform.api.v1.test_cases import router as test_case_router
from ai_test_platform.api.v1.test_suites import router as test_suite_router


api_router = APIRouter()

# Resource routers.
api_router.include_router(env_profile_router, prefix="/env-profiles", tags=["env-profiles"])
api_router.include_router(data_bundle_router, prefix="/data-bundles", tags=["data-bundles"])
api_router.include_router(code_repository_router, prefix="/code-repositories", tags=["code-repositories"])
api_router.include_router(code_repair_router, prefix="/code-repair", tags=["code-repair"])
api_router.include_router(test_case_router, prefix="/test-cases", tags=["test-cases"])
api_router.include_router(test_suite_router, prefix="/test-suites", tags=["test-suites"])

# Mainline keeps legacy/high-traffic test-case generation endpoints at their
# historical paths.
api_router.include_router(mainline_router, tags=["mainline"])

# Cross-cutting operational surfaces.
api_router.include_router(governance_router, tags=["governance"])
api_router.include_router(execution_router, prefix="/execution-runs", tags=["execution-runs"])
api_router.include_router(execution_batch_router, prefix="/execution-batches", tags=["execution-batches"])
api_router.include_router(job_router, prefix="/jobs", tags=["jobs"])
api_router.include_router(audit_router, prefix="/audit-events", tags=["audit-events"])
api_router.include_router(observability_router, prefix="/observability", tags=["observability"])
api_router.include_router(ci_router, prefix="/ci", tags=["ci"])
api_router.include_router(llm_config_router, prefix="/llm-config", tags=["llm-config"])
api_router.include_router(platform_router, tags=["platform"])
api_router.include_router(workbench_router, prefix="/workbench", tags=["workbench"])

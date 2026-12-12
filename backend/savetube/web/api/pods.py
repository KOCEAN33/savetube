"""The recorder Jobs, read from the Kubernetes API."""

import os
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import Field

from savetube import k8s
from savetube.web.api.schemas import _Out

router = APIRouter()


class RecorderOut(_Out):
    job_id: int
    video_id: str | None
    name: str
    status: Literal["succeeded", "failed", "running", "pending"] = Field(
        description="`running` while a pod is active."
    )
    pod_phase: str | None = Field(
        description="The newest pod's phase. "
        "Null before the pod exists or after the TTL removed it."
    )
    restarts: int = Field(description="Failed pods, one per retry.")
    started_at: datetime | None


class PodsOut(_Out):
    available: bool = Field(
        description="False outside a cluster, where no Kubernetes API answers "
        "and the list is empty."
    )
    recorders: list[RecorderOut]


@router.get("/pods")
async def pods(request: Request) -> PodsOut:
    # Kubernetes sets this in every pod. compose.yaml and a local serve have no API.
    if not os.environ.get("KUBERNETES_SERVICE_HOST"):
        return PodsOut(available=False, recorders=[])
    found = await k8s.cluster_pods(request.app.state.namespace)
    return PodsOut(available=True, **found)

"""Pipeline execution history and manual trigger."""
from __future__ import annotations

import threading

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_dq_service, require
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import ConflictError, InsufficientResourcesError
from app.core.logging import get_logger
from app.core.storage import memory_limit_mb, memory_problem
from app.models import User
from app.repositories.pipeline_repository import PipelineRepository
from app.schemas.data_quality import PipelineRunDetail, PipelineRunOut, PipelineRunsResponse, TriggerResponse
from app.services import audit_service
from app.services.data_quality_service import DataQualityService
from app.services.warmup import warm_in_background

router = APIRouter(prefix="/pipeline", tags=["pipeline"], dependencies=[Depends(require("data"))])
log = get_logger(__name__)
_lock = threading.Lock()


@router.get("/runs", response_model=PipelineRunsResponse, summary="Pipeline execution history (newest first)")
def runs(limit: int = Query(50, ge=1, le=500), svc: DataQualityService = Depends(get_dq_service), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    PipelineRepository(db).active_run(settings.pipeline_stale_minutes)  # close runs whose process died, so they do not look alive
    db.commit()
    return {"runs": [PipelineRunOut.model_validate(r) for r in svc.runs(limit)]}


@router.get("/runs/{run_id}", response_model=PipelineRunOut, summary="One pipeline run")
def run(run_id: int, svc: DataQualityService = Depends(get_dq_service)):
    return PipelineRunOut.model_validate(svc.run(run_id))


@router.get("/runs/{run_id}/details", response_model=PipelineRunDetail, summary="Files, rejected values and stage results of one run")
def run_details(run_id: int, svc: DataQualityService = Depends(get_dq_service)):
    return svc.run_details(run_id)


@router.post("/runs", response_model=TriggerResponse, status_code=202, summary="Start a pipeline run in the background")
def trigger(force: bool = False, user: User = Depends(require("data")), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> TriggerResponse:
    """Files whose checksum is unchanged are not ingested again unless ``force`` is set; results replace the old ones and never add to them."""
    # The run happens inside this process. Where memory is too small it would be killed and take the API with it.
    problem = memory_problem(memory_limit_mb(), settings.pipeline_min_memory_mb)
    if problem:
        raise InsufficientResourcesError(f"This server cannot run the pipeline: {problem}. The data shipped with this deployment was built "
                                         "when the image was built; deploy again to rebuild it.", details={"memory_limit_mb": memory_limit_mb(),
                                                                                                            "needed_mb": settings.pipeline_min_memory_mb})
    active = PipelineRepository(db).active_run(settings.pipeline_stale_minutes)
    db.commit()
    if active is not None or not _lock.acquire(blocking=False):
        raise ConflictError("A pipeline run is already in progress.", details={"run_id": active.id if active else None})

    def _work() -> None:
        from app.pipelines.run import run_pipeline
        try:
            run_pipeline(force=force, trigger="api")
            warm_in_background(settings)
        except Exception:
            log.exception("api-triggered pipeline failed")
        finally:
            _lock.release()

    audit_service.record("pipeline_run", user, detail={"force": force})
    threading.Thread(target=_work, daemon=True).start()
    return TriggerResponse(accepted=True, message="Pipeline run started")

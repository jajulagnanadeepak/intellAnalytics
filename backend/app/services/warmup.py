"""Runs the slow analyses once in the background, so the first visitor does not wait for them."""
from __future__ import annotations

import threading

from app.analytics.warehouse import AnalyticsWarehouse
from app.core.config import Settings
from app.core.exceptions import DataNotReadyError
from app.core.logging import get_logger
from app.services.analytics import BusinessInsightsService, InsightDetectionService

log = get_logger(__name__)


def warm(settings: Settings) -> None:
    try:
        w = AnalyticsWarehouse(settings)
        BusinessInsightsService(w).summary()
        InsightDetectionService(w).detect()
        BusinessInsightsService(w).answer_table()
        log.info("analysis cache is warm")
    except DataNotReadyError:
        log.warning("no warehouse yet; run the pipeline")
    except Exception:
        log.exception("could not warm the analysis cache")


def warm_in_background(settings: Settings) -> None:
    if settings.warm_cache:
        threading.Thread(target=warm, args=(settings,), daemon=True, name="warm-cache").start()

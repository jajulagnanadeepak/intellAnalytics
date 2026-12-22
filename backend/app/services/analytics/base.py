"""Shared base class: every analytical service reads the same warehouse."""
from __future__ import annotations

from app.analytics.warehouse import AnalyticsWarehouse


class AnalyticsService:
    def __init__(self, warehouse: AnalyticsWarehouse) -> None:
        self.warehouse = warehouse
        self.settings = warehouse.settings

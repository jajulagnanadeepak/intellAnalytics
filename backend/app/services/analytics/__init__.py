"""Analytical services. SQL does the aggregation, Python does the statistics."""
from app.services.analytics.customers import CustomerRetentionService
from app.services.analytics.dashboard import DashboardService
from app.services.analytics.detection import InsightDetectionService
from app.services.analytics.experiment import ExperimentAnalysisService
from app.services.analytics.forecasting import ForecastingService
from app.services.analytics.insights import BusinessInsightsService
from app.services.analytics.orders import OrderAnalyticsService
from app.services.analytics.scenarios import ScenarioSimulationService
from app.services.analytics.unit_economics import UnitEconomicsService

__all__ = ["OrderAnalyticsService", "UnitEconomicsService", "ExperimentAnalysisService", "CustomerRetentionService",
           "ForecastingService", "ScenarioSimulationService", "BusinessInsightsService",
           "DashboardService", "InsightDetectionService"]

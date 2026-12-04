"""高速绿通查验复核入口实验后端服务包。"""

from tollappeal.db_store import TollAuditLedger, resolve_tol_db_path
from tollappeal.pipeline import AppealRouterPipeline
from tollappeal.seed_loader import load_tol_baseline_seed, load_tol_dirty_bundle

PACKAGE_NAME = "tollappeal"
SERVICE_TITLE = "高速绿通查验复核入口实验"
DEFAULT_PORT = 18250
DEFAULT_ENDPOINT = "/api/v1/appeals"
METRIC_FIELD = "pass_latency_ms"
METRIC_UNIT = "ms"
ALT_METRIC_UNIT = "sec"
ZONE_FIELD = "plaza_region"
ARCHETYPE_MODE = "experiment"
RESULT_COLLECTION_KEY = "routed_entries"


def describe_tol_package() -> dict[str, object]:
    """返回服务包元信息，便于自检与路由清单核对。"""
    return {
        "package": PACKAGE_NAME,
        "title": SERVICE_TITLE,
        "port": DEFAULT_PORT,
        "endpoint": DEFAULT_ENDPOINT,
        "metric": METRIC_FIELD,
        "unit": METRIC_UNIT,
        "zone_field": ZONE_FIELD,
        "mode": ARCHETYPE_MODE,
    }


__all__ = [
    "ARCHETYPE_MODE",
    "DEFAULT_ENDPOINT",
    "DEFAULT_PORT",
    "METRIC_FIELD",
    "METRIC_UNIT",
    "PACKAGE_NAME",
    "RESULT_COLLECTION_KEY",
    "SERVICE_TITLE",
    "ZONE_FIELD",
    "TollAuditLedger",
    "AppealRouterPipeline",
    "describe_tol_package",
    "load_tol_baseline_seed",
    "load_tol_dirty_bundle",
    "resolve_tol_db_path",
]

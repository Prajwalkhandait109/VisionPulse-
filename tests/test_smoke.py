"""Smoke test — ensures imports work and routes register cleanly."""
import sys
from pathlib import Path

# Allow running directly: `python tests/test_smoke.py`
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_imports():
    """All routers must import without errors."""
    from src.db.database import Base, engine, get_db
    from src.db.models import (
        User, Cameras, CameraConfig, AICameraMapping,
        AIServices, AIEventMapping, AIEventsTransactions,
        OccupancyAlert, ZoneAlert, ScheduleConfig, ScheduleAlert,
        PanelInfo, CloudIntegrationDetails,
    )
    from src.routes.all_routes import router
    assert len(router.routes) > 30, "expected at least 30 routes"


def test_route_paths():
    """Critical paths must be registered."""
    from src.routes.all_routes import router
    paths = {r.path for r in router.routes}
    required = {
        "/auth/login",
        "/auth/me",
        "/cameras/",
        "/camera-config/{camera_id}",
        "/ai-events-transactions/",
        "/ai-inference/status",
        "/ai-inference/detect",
        "/occupancy/",
        "/zone-alerts/",
        "/schedule-configs/",
        "/schedule-alerts/",
        "/health",
    }
    missing = required - paths
    assert not missing, f"missing routes: {missing}"


if __name__ == "__main__":
    test_imports()
    test_route_paths()
    print("All smoke tests passed")
    sys.exit(0)

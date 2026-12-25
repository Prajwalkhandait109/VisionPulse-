from fastapi import APIRouter, Depends
from src.routes.Cameras.cameras import router as cameras_router
from src.routes.Cameras.ai_camera_mapping import router as ai_camera_mapping_router
from src.routes.Cameras.camera_config import router as camera_config_router
from src.routes.Cameras.occupancy import router as occupancy_router
from src.routes.Cameras.zone_alerts import router as zone_alerts_router
from src.routes.Panels.panel_info import router as panel_info_router
from src.routes.Cloud.cloud_integration_details import router as cloud_router
from src.routes.Ai.ai_events_transactions import router as ai_events_transactions_router
from src.routes.Ai.ai_services import router as ai_services_router
from src.routes.Ai.ai_event_mapping import router as ai_event_mapping_router
from src.routes.Ai.ai_inference import router as ai_inference_router, public_router as ai_inference_public_router
from src.routes.System.health import router as health_router
from src.routes.System.schedule import router as schedule_router
from src.routes.Auth import auth_router, get_current_user

router = APIRouter()

# Public — no auth required
router.include_router(auth_router)
router.include_router(health_router)
router.include_router(ai_inference_public_router)   # GET /ai-inference/status — public

# Protected — all CRUD routes require valid JWT
_auth_dep = [Depends(get_current_user)]
router.include_router(cameras_router, dependencies=_auth_dep)
router.include_router(ai_camera_mapping_router, dependencies=_auth_dep)
router.include_router(camera_config_router, dependencies=_auth_dep)
router.include_router(occupancy_router, dependencies=_auth_dep)
router.include_router(zone_alerts_router, dependencies=_auth_dep)
router.include_router(panel_info_router, dependencies=_auth_dep)
router.include_router(cloud_router, dependencies=_auth_dep)
router.include_router(ai_services_router, dependencies=_auth_dep)
router.include_router(ai_event_mapping_router, dependencies=_auth_dep)
router.include_router(ai_events_transactions_router, dependencies=_auth_dep)
router.include_router(ai_inference_router, dependencies=_auth_dep)   # POST /ai-inference/detect — protected
router.include_router(schedule_router, dependencies=_auth_dep)

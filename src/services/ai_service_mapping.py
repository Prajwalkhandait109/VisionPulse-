from sqlalchemy.orm import Session

from src.db.models import AICameraMapping, AIServices


def camera_has_ai_service(db: Session, camera_id: int, ai_code: str) -> bool:
    return (
        db.query(AICameraMapping.ai_cam_map_id)
        .join(AIServices, AIServices.ai_id == AICameraMapping.ai_id)
        .filter(
            AICameraMapping.camera_id == camera_id,
            AIServices.ai_code == ai_code,
            AIServices.is_deleted == False,
        )
        .first()
        is not None
    )


def camera_ids_for_ai_service(db: Session, ai_code: str) -> list[int]:
    rows = (
        db.query(AICameraMapping.camera_id)
        .join(AIServices, AIServices.ai_id == AICameraMapping.ai_id)
        .filter(
            AIServices.ai_code == ai_code,
            AIServices.is_deleted == False,
        )
        .distinct()
        .all()
    )
    return [row[0] for row in rows]

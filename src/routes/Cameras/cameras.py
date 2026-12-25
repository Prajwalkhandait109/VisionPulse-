import subprocess
import time
from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session
from typing import List, Optional
from loguru import logger

from src.db.database import get_db
from src.db.models import Cameras
from .camera_models import CamerasCreate, CamerasUpdate, CamerasResponse

router = APIRouter()


def _snapshot_ffmpeg_args(rtsp_link: str) -> List[str]:
    return [
        "ffmpeg",
        "-rtsp_transport", "tcp",
        "-i", rtsp_link,
        "-frames:v", "1",
        "-q:v", "2",
        "-f", "image2",
        "pipe:1",
    ]


def _mjpeg_ffmpeg_args(rtsp_link: str, fps: int = 8) -> List[str]:
    return [
        "ffmpeg",
        "-rtsp_transport", "tcp",
        "-i", rtsp_link,
        "-an",
        "-vf", f"fps={fps},scale=1280:-2",
        "-q:v", "5",
        "-f", "mjpeg",
        "pipe:1",
    ]


def _capture_snapshot_opencv(rtsp_link: str) -> bytes:
    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError("OpenCV is not installed") from exc

    cap = cv2.VideoCapture(rtsp_link, cv2.CAP_FFMPEG)
    try:
        if not cap.isOpened():
            raise RuntimeError("Could not open RTSP stream")

        frame = None
        # Drain up to 10 buffered frames so we return the latest (live) frame
        # rather than the first stale frame from the buffer.
        for _ in range(10):
            ok, current = cap.read()
            if ok and current is not None:
                frame = current   # keep updating — no break
        if frame is None:
            raise RuntimeError("Could not read a frame from RTSP stream")

        ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        if not ok:
            raise RuntimeError("Could not encode snapshot")
        return encoded.tobytes()
    finally:
        cap.release()


@router.post("/cameras/", response_model=CamerasResponse, status_code=status.HTTP_201_CREATED)
async def create_camera(camera: CamerasCreate, db: Session = Depends(get_db)):
    try:
        existing = db.query(Cameras).filter(Cameras.camera_code == camera.camera_code).first()
        if existing:
            raise HTTPException(status_code=400, detail=f"Camera code '{camera.camera_code}' already exists")

        db_camera = Cameras(**camera.dict())
        db.add(db_camera)
        db.commit()
        db.refresh(db_camera)
        logger.info(f"Camera created: {db_camera.camera_id}")
        return db_camera
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error creating camera: {e}")
        raise HTTPException(status_code=500, detail="Failed to create camera")


@router.get("/cameras/", response_model=List[CamerasResponse])
async def get_cameras(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    include_deleted: bool = Query(False),
    db: Session = Depends(get_db),
):
    try:
        query = db.query(Cameras)
        if not include_deleted:
            query = query.filter(Cameras.is_deleted == False)
        cameras = query.offset(skip).limit(limit).all()
        logger.info(f"Retrieved {len(cameras)} cameras")
        return cameras
    except Exception as e:
        logger.error(f"Error fetching cameras: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch cameras")


@router.get("/cameras/{camera_id}", response_model=CamerasResponse)
async def get_camera(camera_id: int, db: Session = Depends(get_db)):
    try:
        camera = db.query(Cameras).filter(Cameras.camera_id == camera_id).first()
        if not camera:
            raise HTTPException(status_code=404, detail="Camera not found")
        return camera
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching camera {camera_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch camera")


@router.put("/cameras/{camera_id}", response_model=CamerasResponse)
async def update_camera(camera_id: int, camera: CamerasUpdate, db: Session = Depends(get_db)):
    try:
        db_camera = db.query(Cameras).filter(Cameras.camera_id == camera_id).first()
        if not db_camera:
            raise HTTPException(status_code=404, detail="Camera not found")

        update_data = camera.dict(exclude_unset=True)
        for key, value in update_data.items():
            setattr(db_camera, key, value)

        db.commit()
        db.refresh(db_camera)
        logger.info(f"Camera {camera_id} updated")
        return db_camera
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error updating camera {camera_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to update camera")


@router.delete("/cameras/{camera_id}")
async def delete_camera(camera_id: int, hard_delete: bool = Query(False), db: Session = Depends(get_db)):
    try:
        db_camera = db.query(Cameras).filter(Cameras.camera_id == camera_id).first()
        if not db_camera:
            raise HTTPException(status_code=404, detail="Camera not found")

        if hard_delete:
            db.delete(db_camera)
            logger.info(f"Camera {camera_id} hard deleted")
        else:
            db_camera.is_deleted = True
            logger.info(f"Camera {camera_id} soft deleted")

        db.commit()
        return {"message": f"Camera {camera_id} deleted successfully"}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error deleting camera {camera_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete camera")


@router.get("/cameras/{camera_id}/snapshot")
async def get_camera_snapshot(camera_id: int, db: Session = Depends(get_db)):
    try:
        camera = db.query(Cameras).filter(Cameras.camera_id == camera_id).first()
        if not camera:
            raise HTTPException(status_code=404, detail="Camera not found")
        if not camera.rtsp_link:
            raise HTTPException(status_code=400, detail="Camera has no RTSP link configured")

        try:
            return Response(content=_capture_snapshot_opencv(camera.rtsp_link), media_type="image/jpeg")
        except RuntimeError:
            result = subprocess.run(_snapshot_ffmpeg_args(camera.rtsp_link), capture_output=True, timeout=15)
            if result.returncode != 0 or not result.stdout:
                raise HTTPException(status_code=502, detail="Failed to capture snapshot from camera")
            return Response(content=result.stdout, media_type="image/jpeg")
    except HTTPException:
        raise
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="Camera snapshot timed out")
    except Exception as e:
        logger.error(f"Error fetching snapshot for camera {camera_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch snapshot")


@router.get("/cameras/{camera_id}/stream")
async def get_camera_stream(
    camera_id: int,
    fps: int = Query(8, ge=1, le=15),
    db: Session = Depends(get_db),
):
    camera = db.query(Cameras).filter(Cameras.camera_id == camera_id).first()
    if not camera:
        raise HTTPException(status_code=404, detail="Camera not found")
    if not camera.rtsp_link:
        raise HTTPException(status_code=400, detail="Camera has no RTSP link configured")

    def frame_generator():
        try:
            import cv2
        except ImportError:
            return

        cap = cv2.VideoCapture(camera.rtsp_link, cv2.CAP_FFMPEG)
        delay = 1.0 / max(fps, 1)
        try:
            if not cap.isOpened():
                return

            while True:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
                if not ok:
                    continue
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    b"Cache-Control: no-cache\r\n\r\n" + encoded.tobytes() + b"\r\n"
                )
                time.sleep(delay)
        finally:
            cap.release()

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store"},
    )

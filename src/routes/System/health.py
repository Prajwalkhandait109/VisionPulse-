import time
from fastapi import APIRouter
from loguru import logger

router = APIRouter()

_start_time = time.time()


@router.get("/health", tags=["system"])
async def health_check():
    """System health, resource usage, and AI model status."""
    uptime_secs = int(time.time() - _start_time)
    days, rem = divmod(uptime_secs, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    uptime_str = f"{days}d {hours}h {mins}m"

    result = {
        "status": "ok",
        "uptime_seconds": uptime_secs,
        "uptime": uptime_str,
        "cpu_percent": None,
        "ram_used_gb": None,
        "ram_total_gb": None,
        "ram_percent": None,
        "disk_percent": None,
        "temp_celsius": None,
        # AI model status — included here so it's always public
        "ai_model": {
            "model_path": None,
            "model_exists": False,
            "loaded": False,
            "input_size": None,
            "confidence_threshold": None,
        },
    }

    try:
        import psutil

        result["cpu_percent"] = psutil.cpu_percent(interval=0.2)

        mem = psutil.virtual_memory()
        result["ram_used_gb"] = round(mem.used / 1_073_741_824, 2)
        result["ram_total_gb"] = round(mem.total / 1_073_741_824, 2)
        result["ram_percent"] = mem.percent

        disk = psutil.disk_usage("/")
        result["disk_percent"] = round(disk.used / disk.total * 100, 1)

        try:
            temps = psutil.sensors_temperatures()
            if temps:
                for entries in temps.values():
                    if entries:
                        result["temp_celsius"] = round(entries[0].current, 1)
                        break
        except (AttributeError, Exception):
            pass

    except ImportError:
        logger.warning("psutil not installed — system metrics unavailable")

    # AI model status
    try:
        from src.services.ai_inference import ai_inference_service
        result["ai_model"] = ai_inference_service.status()
    except Exception as exc:
        result["ai_model"]["error"] = str(exc)

    return result

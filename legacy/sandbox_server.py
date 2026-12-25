"""
AI Gateway — Hugging Face Space Entry Point
Compatible launcher for Spaces (port 7860).
Also serves the full UI when running locally on RPi4.
"""
import os
import sys
import subprocess
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

def ensure_deps():
    """Auto-install missing packages."""
    required = {
        "fastapi": "fastapi>=0.110.0",
        "uvicorn": "uvicorn[standard]>=0.27.0",
        "cv2": "opencv-python-headless>=4.9.0",
        "sqlalchemy": "sqlalchemy>=2.0.0",
        "numpy": "numpy>=1.26.0",
        "redis": "redis>=5.0.0",
        "onnxruntime": "onnxruntime>=1.17.0",
        "pydantic": "pydantic>=2.6.0",
    }
    missing = []
    for module, pkg in required.items():
        try:
            __import__(module)
        except ImportError:
            missing.append(pkg)
    
    if missing:
        logger.info(f"Installing missing packages: {missing}")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", *missing])
        logger.info("Dependencies installed.")

if __name__ == "__main__":
    import uvicorn
    from pathlib import Path
    
    # Space port
    PORT = int(os.getenv("PORT", "7860"))
    
    logger.info("=" * 60)
    logger.info("   AI Gateway — Camera Analytics Pipeline")
    logger.info("   Hugging Face Space / RPi4 (ARM64)")
    logger.info("=" * 60)
    
    # Ensure UI file exists
    ui_path = Path(__file__).parent / "gateway-ui.html"
    if not ui_path.exists():
        logger.warning("gateway-ui.html not found — UI won't be served")
    
    # Try to import the FastAPI app
    try:
        import api
        logger.info("FastAPI app loaded successfully")
    except ImportError as e:
        logger.error(f"Failed to load api.py: {e}")
        logger.info("Attempting to install dependencies...")
        ensure_deps()
        import api
    
    logger.info(f"Starting server at http://0.0.0.0:{PORT}")
    logger.info(f"API Docs: http://0.0.0.0:{PORT}/docs")
    logger.info(f"UI: http://0.0.0.0:{PORT}/")
    
    uvicorn.run(
        "api:app",
        host="0.0.0.0",
        port=PORT,
        log_level="info",
        reload=False,
        access_log=True,
    )

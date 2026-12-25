"""
AI Gateway — Launcher Script
Run: python app.py
"""
import os
import sys
import logging

from dotenv import load_dotenv

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

def check_deps():
    """Verify key dependencies are installed. Fails fast in production."""
    required = {
        "fastapi": "fastapi",
        "uvicorn": "uvicorn[standard]",
        "sqlalchemy": "sqlalchemy",
        "pymysql": "pymysql",
        "jose": "python-jose[cryptography]",
        "dotenv": "python-dotenv",
        "loguru": "loguru",
        "psutil": "psutil",
        "numpy": "numpy",
        "cv2": "opencv-python-headless",
        "onnxruntime": "onnxruntime",
    }
    missing = []
    for module, pkg in required.items():
        try:
            __import__(module)
        except ImportError:
            missing.append(pkg)

    if missing:
        logger.error(f"Missing required packages: {', '.join(missing)}")
        logger.error("Install them with:  pip install -r requirements.txt")
        # Opt-in auto-install for local dev only
        if os.getenv("AUTO_INSTALL_DEPS", "").lower() in ("1", "true", "yes"):
            import subprocess
            logger.warning("AUTO_INSTALL_DEPS is set — installing missing packages...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", *missing])
            logger.info("Dependencies installed.")
        else:
            sys.exit(1)

if __name__ == "__main__":
    import uvicorn

    load_dotenv()

    logger.info("=" * 60)
    logger.info("   AI Gateway — Camera Analytics Pipeline")
    logger.info("   FastAPI | MySQL | JWT Auth")
    logger.info("=" * 60)

    check_deps()

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))

    display_host = "localhost" if host in ("0.0.0.0", "::") else host
    display_url = f"http://{display_host}:{port}"

    logger.info(f"Starting server at {display_url}")
    if display_host != host:
        logger.info(f"Binding interface: {host}:{port}")
    logger.info(f"API Docs: {display_url}/docs")
    logger.info(f"UI:       {display_url}")

    uvicorn.run(
        "main:app",
        host=host,
        port=port,
        log_level="info",
        reload=False,
        access_log=True,
    )

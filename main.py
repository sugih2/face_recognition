from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from loguru import logger
from dotenv import load_dotenv
import sys
import os

load_dotenv()

from app.routers import face_router
from app.services.face_service import FaceService

# ─── Setup logger ────────────────────────────────────────────────────────────
ENV       = os.getenv("ENV", "local")
LOG_LEVEL = os.getenv("LOG_LEVEL", "debug").upper()

logger.remove()
logger.add(
    sys.stdout,
    format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}",
    level=LOG_LEVEL,
    colorize=True,
)
logger.add(
    "logs/face_service.log",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}",
    rotation="10 MB",
    retention="7 days" if ENV == "local" else "30 days",
    level="INFO",
)


# ─── Startup: pre-load model ─────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Load model DeepFace saat startup agar request pertama tidak lambat.
    Model Facenet512 ~90MB — download otomatis ke volume deepface-models jika belum ada.
    Download hanya terjadi sekali, selanjutnya dari cache volume Docker.
    """
    logger.info(f"Starting Face Recognition Service [{ENV.upper()}]")
    logger.info("Loading DeepFace Facenet512 model (pertama kali ~30 detik untuk download)...")
    FaceService.warmup_model()
    logger.info("✓ Model siap. Service berjalan di http://localhost:8001")
    logger.info("✓ API docs: http://localhost:8001/docs")
    yield
    logger.info("Service shutdown.")


# ─── App ─────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Face Recognition Service",
    description="Microservice untuk extract face embedding — Attendance System",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",    # aktif di local, bisa dimatikan di production
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if ENV == "local" else ["http://localhost:8000"],
    allow_methods=["POST", "GET"],
    allow_headers=["*"],
)

app.include_router(face_router.router, prefix="", tags=["face"])


@app.get("/health", tags=["health"])
async def health_check():
    return {
        "status"  : "ok",
        "service" : "face-recognition",
        "env"     : ENV,
        "model"   : os.getenv("FACE_MODEL", "Facenet512"),
    }

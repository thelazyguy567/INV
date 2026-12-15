# === FastAPI Application Core ===
import os
os.environ.setdefault('FLAGS_use_mkldnn', '0')
os.environ.setdefault('PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT', '0')

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from contextlib import asynccontextmanager
import logging

from app.api.dependencies import init_db_pool, close_db_pool, preload_ocr_models
from app.tasks.processing import _run_pipeline

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Configurable origins/hosts. Wildcard origins cannot be combined with
# credentialed requests per the CORS spec, so we use an explicit allow-list
# (localhost dev defaults) and only enable credentials when origins are pinned.
_default_origins = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:8000,http://127.0.0.1:8000"
ALLOWED_ORIGINS = [o.strip() for o in os.environ.get("CORS_ORIGINS", _default_origins).split(",") if o.strip()]
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("TRUSTED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown lifecycle management."""
    # Startup
    logger.info("Initializing database connection pool...")
    await init_db_pool()
    logger.info("Preloading OCR / model assets...")
    await preload_ocr_models()
    logger.info("Application ready.")
    yield
    # Shutdown
    logger.info("Closing database connections...")
    await close_db_pool()
    # Best-effort shutdown of the local LLM server if it was started.
    try:
        from app.services.llama_extractor import shutdown_llama
        shutdown_llama()
    except Exception:  # noqa: BLE001
        pass

app = FastAPI(
    title="Invoice Processing API",
    version="1.0.0",
    description="Intelligent Invoice Processing & Inventory Automation",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

# === Middleware Stack ===
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=ALLOWED_HOSTS,
)

# === Route Registration ===
from app.api.routes import auth, ingestion, dashboard

app.include_router(auth.router)
app.include_router(ingestion.router)
app.include_router(dashboard.router)

# === Health Check ===
@app.get("/health", tags=["system"])
async def health_check():
    db_status = "healthy"
    try:
        import sqlite3
        from app.api.dependencies import DB_PATH
        conn = sqlite3.connect(DB_PATH)
        conn.execute("SELECT 1")
        conn.close()
    except Exception:
        db_status = "unhealthy"

    return {
        "status": "healthy" if db_status == "healthy" else "unhealthy",
        "service": "invoice-processing-api",
        "version": "1.0.0",
        "dependencies": {
            "database": db_status
        }
    }

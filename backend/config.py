"""
ScanSaarthi Backend — Configuration

All settings are loaded from environment variables with sensible defaults.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Resolve paths relative to backend/ directory
BACKEND_DIR = Path(__file__).resolve().parent

# Load .env file from backend or root directory if present
load_dotenv(BACKEND_DIR / ".env")
load_dotenv(BACKEND_DIR.parent / ".env")

# --- Database ---
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"sqlite:///{BACKEND_DIR / 'scansaarthi.db'}"
)
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()

# --- Security / JWT ---
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "").strip()
if len(JWT_SECRET_KEY) < 32:
    raise RuntimeError("JWT_SECRET_KEY is required and must be at least 32 characters.")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRATION_SECONDS = int(os.getenv("JWT_EXPIRATION_SECONDS", 86400))  # 24 hours
SESSION_COOKIE_NAME = "scansaarthi_session"

# --- SMTP login OTP ---
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USERNAME = os.getenv("SMTP_USERNAME", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", "").strip()
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").strip().lower() in {"1", "true", "yes"}
SMTP_TIMEOUT_SECONDS = int(os.getenv("SMTP_TIMEOUT_SECONDS", "10"))
LOGIN_OTP_TTL_SECONDS = int(os.getenv("LOGIN_OTP_TTL_SECONDS", "600"))
LOGIN_OTP_MAX_ATTEMPTS = int(os.getenv("LOGIN_OTP_MAX_ATTEMPTS", "5"))
LOGIN_OTP_RESEND_COOLDOWN_SECONDS = int(os.getenv("LOGIN_OTP_RESEND_COOLDOWN_SECONDS", "30"))
CARETAKER_OTP_DEMO_ENABLED = (
    ENVIRONMENT == "development"
    and os.getenv("CARETAKER_OTP_DEMO_ENABLED", "false").strip().lower() in {"1", "true", "yes"}
)

# --- Gemini API ---
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

# --- Hugging Face Hub ---
# Public repos → no token needed. For private repos set HF_TOKEN in .env.
HF_TOKEN: str | None = os.getenv("HF_TOKEN") or None

HF_MODEL1_REPO     = os.getenv("HF_MODEL1_REPO",     "epsrbtcs/model1_mri_vs_nonmri")
HF_MODEL1_FILENAME = os.getenv("HF_MODEL1_FILENAME", "best_model1.pth")

HF_MODEL2_REPO     = os.getenv("HF_MODEL2_REPO",     "epsrbtcs/model2_mri_classifier")
HF_MODEL2_FILENAME = os.getenv("HF_MODEL2_FILENAME", "best_model2.pth")

# --- Model local-fallback paths ---
# Used only when HF Hub is unreachable or HF_MODEL*_REPO is set to empty string.
def _resolve_backend_path(raw_val: str, default_path: Path) -> str:
    if not raw_val:
        return str(default_path)
    p = Path(raw_val)
    if not p.is_absolute():
        p = (BACKEND_DIR / p).resolve()
    return str(p)

MODEL1_PATH = _resolve_backend_path(
    os.getenv("MODEL1_PATH", ""),
    BACKEND_DIR.parent / "model1_things" / "checkpoints" / "best_model1.pth"
)
MODEL2_PATH = _resolve_backend_path(
    os.getenv("MODEL2_PATH", ""),
    BACKEND_DIR.parent / "model2_things" / "checkpoints" / "best_model2.pth"
)

# --- Directories ---
_upload_raw = os.getenv("UPLOAD_DIR", "uploads")
_results_raw = os.getenv("RESULTS_DIR", "results")

UPLOAD_DIR = Path(_resolve_backend_path(_upload_raw, BACKEND_DIR / "uploads"))
RESULTS_DIR = Path(_resolve_backend_path(_results_raw, BACKEND_DIR / "results"))


# Create directories on import so they always exist
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# --- Upload limits ---
MAX_UPLOAD_SIZE = min(
    int(os.getenv("MAX_UPLOAD_SIZE", 10 * 1024 * 1024)),
    10 * 1024 * 1024,
)

# --- CORS ---
_cors_raw = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000,http://127.0.0.1:5173")
CORS_ORIGINS: list[str] = [origin.strip() for origin in _cors_raw.split(",") if origin.strip()]

# --- Device ---
DEVICE_SETTING = os.getenv("DEVICE", "auto")  # "cuda", "cpu", or "auto"

# --- Supported image extensions ---
IMAGE_FORMATS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".bmp": "BMP",
    ".tif": "TIFF",
    ".tiff": "TIFF",
}
ALLOWED_EXTENSIONS = set(IMAGE_FORMATS)

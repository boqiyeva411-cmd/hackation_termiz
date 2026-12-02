import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env", override=True)


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "agroaiot-dev-secret-change-me")
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash"
    GEMINI_VISION_MODEL = os.getenv("GEMINI_VISION_MODEL", GEMINI_MODEL).strip() or GEMINI_MODEL
    DEMO_MODE = env_bool("DEMO_MODE", True)
    SERIAL_PORT = os.getenv("SERIAL_PORT", "").strip()
    SERIAL_BAUD = int(os.getenv("SERIAL_BAUD", "9600"))
    DATABASE_PATH = ROOT_DIR / "database" / "agroaiot.db"

    SQLALCHEMY_DATABASE_URI = f"sqlite:///{DATABASE_PATH.as_posix()}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "connect_args": {
            "timeout": 30,
            "check_same_thread": False,
        }
    }

    MAX_CONTENT_LENGTH = 8 * 1024 * 1024
    AVATAR_UPLOAD_DIR = ROOT_DIR / "static" / "uploads" / "avatars"
    DIAGNOSIS_UPLOAD_DIR = ROOT_DIR / "static" / "uploads" / "diagnoses"
    ALLOWED_DIAGNOSIS_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
    ALLOWED_AVATAR_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
    ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")

    # Geolocation / weather fallback
    DEFAULT_LATITUDE = float(os.getenv("DEFAULT_LATITUDE", "41.2995"))
    DEFAULT_LONGITUDE = float(os.getenv("DEFAULT_LONGITUDE", "69.2401"))
    DEFAULT_LOCATION_NAME = os.getenv("DEFAULT_LOCATION_NAME", "Toshkent")
    WEATHER_API_URL = os.getenv("WEATHER_API_URL", "https://api.open-meteo.com/v1/forecast")
import base64
import hashlib
import json
import re
import sqlite3
import time

from datetime import datetime, timezone

from sqlalchemy import Engine, event, inspect
from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import Text
from werkzeug.security import check_password_hash, generate_password_hash
from cryptography.fernet import Fernet, InvalidToken

from .config import Config


db = SQLAlchemy()

SQLITE_BUSY_TIMEOUT_MS = 30_000
SQLITE_WRITE_RETRIES = 6


@event.listens_for(Engine, "connect")
def _sqlite_connection_setup(dbapi_connection, connection_record):
    """Configure every SQLite connection for safe light concurrency."""
    try:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA synchronous=NORMAL")
        finally:
            cursor.close()
    except Exception:
        # Non-SQLite engines or unusual connection wrappers can ignore this.
        pass


def _is_locked_error(exc):
    message = str(exc).lower()
    return "database is locked" in message or "database table is locked" in message


def _sqlite_retry(operation, attempts=SQLITE_WRITE_RETRIES):
    delay = 0.15
    for attempt in range(attempts):
        try:
            return operation()
        except sqlite3.OperationalError as exc:
            if not _is_locked_error(exc) or attempt == attempts - 1:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 1.5)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(160), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="farmer")
    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    phone = db.Column(db.String(40), nullable=True)
    avatar_filename = db.Column(db.String(255), nullable=True)
    two_factor_enabled = db.Column(db.Boolean, nullable=False, default=False)
    two_factor_secret = db.Column(db.String(64), nullable=True)
    notification_frequency = db.Column(db.String(24), nullable=False, default="immediate")
    serial_port = db.Column(db.String(120), nullable=True)
    gemini_api_key_encrypted = db.Column(Text, nullable=True)

    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    location_label = db.Column(db.String(160), nullable=True)
    subscription_plan = db.Column(db.String(32), nullable=False, default="free_virtual")

    @property
    def gemini_api_key(self):
        if not self.gemini_api_key_encrypted:
            return ""
        try:
            return _get_fernet().decrypt(
                self.gemini_api_key_encrypted.encode("utf-8")
            ).decode("utf-8")
        except (InvalidToken, ValueError, TypeError):
            return ""

    @gemini_api_key.setter
    def gemini_api_key(self, value):
        value = (value or "").strip()
        self.gemini_api_key_encrypted = (
            _get_fernet().encrypt(value.encode("utf-8")).decode("utf-8")
            if value
            else None
        )

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    @property
    def initials(self):
        parts = [part for part in self.full_name.strip().split() if part]
        return "".join(part[0] for part in parts[:2]).upper() if parts else "U"

    @property
    def avatar_url(self):
        return (
            f"/static/uploads/avatars/{self.avatar_filename}"
            if self.avatar_filename
            else ""
        )


class Crop(db.Model):
    __tablename__ = "crops"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    crop_name = db.Column(db.String(120), nullable=False)
    planting_date = db.Column(db.Date, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=False, index=True)

    user = db.relationship(
        "User",
        backref=db.backref("crops", lazy=True, cascade="all, delete-orphan"),
    )


class PlantDiagnosis(db.Model):
    __tablename__ = "plant_diagnoses"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    image_path = db.Column(db.String(500), nullable=False)
    crop_name = db.Column(db.String(120), nullable=False)
    disease_name = db.Column(db.String(255), nullable=False)
    recommendations = db.Column(Text, nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )

    user = db.relationship(
        "User",
        backref=db.backref("plant_diagnoses", lazy=True, cascade="all, delete-orphan"),
    )


def _get_fernet():
    digest = hashlib.sha256(Config.SECRET_KEY.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def get_connection():
    Config.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        Config.DATABASE_PATH,
        timeout=SQLITE_BUSY_TIMEOUT_MS / 1000,
    )
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    Config.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    Config.AVATAR_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    Config.DIAGNOSIS_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    with get_connection() as conn:
        # WAL allows readers and a writer to coexist more gracefully for this MVP.
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")

        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sensors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sensor_id TEXT NOT NULL UNIQUE,
                sensor_type TEXT NOT NULL,
                location TEXT DEFAULT 'Demo Field',
                status TEXT DEFAULT 'ONLINE'
            );

            CREATE TABLE IF NOT EXISTS sensor_readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sensor_id TEXT NOT NULL,
                soil_moisture REAL NOT NULL,
                temperature REAL,
                humidity REAL,
                water_level REAL,
                soil_temp REAL, air_temp REAL, air_humidity REAL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT DEFAULT 'ACTIVE',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS recommendations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sensor_data TEXT NOT NULL,
                recommendation TEXT NOT NULL,
                source TEXT DEFAULT 'local',
                created_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO sensors(sensor_id, sensor_type, location, status)
            VALUES (?, ?, ?, ?)
            """,
            ("SM-001", "Soil Moisture", "Demo Field", "ONLINE"),
        )
        conn.commit()

    _migrate_user_columns()
    _migrate_crop_columns()
    with get_connection() as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(sensor_readings)")}
        for name in ("soil_temp", "air_temp", "air_humidity"):
            if name not in cols:
                conn.execute(f"ALTER TABLE sensor_readings ADD COLUMN {name} REAL")
        conn.commit()


def _migrate_user_columns():
    inspector = inspect(db.engine)
    if "users" not in inspector.get_table_names():
        return

    existing = {column["name"] for column in inspector.get_columns("users")}
    migrations = {
        "phone": "ALTER TABLE users ADD COLUMN phone VARCHAR(40)",
        "avatar_filename": "ALTER TABLE users ADD COLUMN avatar_filename VARCHAR(255)",
        "two_factor_enabled": "ALTER TABLE users ADD COLUMN two_factor_enabled BOOLEAN NOT NULL DEFAULT 0",
        "two_factor_secret": "ALTER TABLE users ADD COLUMN two_factor_secret VARCHAR(64)",
        "notification_frequency": "ALTER TABLE users ADD COLUMN notification_frequency VARCHAR(24) NOT NULL DEFAULT 'immediate'",
        "serial_port": "ALTER TABLE users ADD COLUMN serial_port VARCHAR(120)",
        "gemini_api_key_encrypted": "ALTER TABLE users ADD COLUMN gemini_api_key_encrypted TEXT",
        "latitude": "ALTER TABLE users ADD COLUMN latitude REAL",
        "longitude": "ALTER TABLE users ADD COLUMN longitude REAL",
        "location_label": "ALTER TABLE users ADD COLUMN location_label VARCHAR(160)",
        "subscription_plan": "ALTER TABLE users ADD COLUMN subscription_plan VARCHAR(32) NOT NULL DEFAULT 'free_virtual'",
    }
    with db.engine.begin() as connection:
        for name, statement in migrations.items():
            if name not in existing:
                connection.exec_driver_sql(statement)


def _migrate_crop_columns():
    inspector = inspect(db.engine)
    if "crops" not in inspector.get_table_names():
        return

    existing = {column["name"] for column in inspector.get_columns("crops")}
    if "is_active" not in existing:
        with db.engine.begin() as connection:
            connection.exec_driver_sql(
                "ALTER TABLE crops ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 0"
            )


def ensure_bootstrap_admin():
    if not Config.ADMIN_EMAIL or not Config.ADMIN_PASSWORD:
        return

    existing = User.query.filter_by(email=Config.ADMIN_EMAIL).first()
    if existing:
        return

    user = User(
        full_name="AgroAIoT Administrator",
        email=Config.ADMIN_EMAIL,
        role="admin",
    )
    user.set_password(Config.ADMIN_PASSWORD)
    db.session.add(user)
    db.session.commit()


def insert_reading(reading):
    now = datetime.now().isoformat(timespec="seconds")

    def _write():
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO sensor_readings
                (sensor_id, soil_moisture, temperature, humidity, water_level, soil_temp, air_temp, air_humidity, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    reading["sensor_id"],
                    reading["soil_moisture"],
                    reading.get("temperature"),
                    reading.get("humidity"),
                    reading.get("water_level"),
                    reading.get("soil_temp", reading.get("soil_temperature")),
                    reading.get("air_temp", reading.get("temperature")),
                    reading.get("air_humidity", reading.get("humidity")),
                    now,
                ),
            )
            conn.commit()

    return _sqlite_retry(_write)


def latest_reading(sensor_id="SM-001"):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM sensor_readings WHERE sensor_id=? ORDER BY id DESC LIMIT 1",
            (sensor_id,),
        ).fetchone()
    return dict(row) if row else None


def recent_readings(limit=24, sensor_id="SM-001"):
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM sensor_readings WHERE sensor_id=? ORDER BY id DESC LIMIT ?",
            (sensor_id, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def create_alert(alert_type, message, status="ACTIVE"):
    def _write():
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO alerts(type, message, status, created_at) VALUES (?, ?, ?, ?)",
                (alert_type, message, status, datetime.now().isoformat(timespec="seconds")),
            )
            conn.commit()

    return _sqlite_retry(_write)


def _localized_alert_message(message):
    message = str(message)
    patterns = [
        (
            r"Soil moisture is low at ([0-9.]+)%\.",
            r"Tuproq namligi juda past: \1%. Sug‘orish holatini tekshiring.",
        ),
        (
            r"Soil moisture is high at ([0-9.]+)%\.",
            r"Tuproq namligi yuqori: \1%. Ortiqcha sug‘orishni tekshiring.",
        ),
        (
            r"Soil moisture returned to the normal range at ([0-9.]+)%\.",
            r"Tuproq namligi me’yoriy diapazonga qaytdi: \1%.",
        ),
    ]
    for pattern, replacement in patterns:
        if re.fullmatch(pattern, message):
            return re.sub(pattern, replacement, message)
    return message


def list_alerts(limit=30):
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [
        {**dict(row), "message": _localized_alert_message(row["message"])}
        for row in rows
    ]


def save_recommendation(data, recommendation, source):
    payload = json.dumps(data, ensure_ascii=False)

    def _write():
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO recommendations(sensor_data, recommendation, source, created_at) VALUES (?, ?, ?, ?)",
                (
                    payload,
                    recommendation,
                    source,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            conn.commit()

    return _sqlite_retry(_write)


def list_recommendations(limit=30):
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM recommendations ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()

    result = []
    for row in rows:
        item = dict(row)
        try:
            item["sensor_data"] = json.loads(item["sensor_data"])
        except json.JSONDecodeError:
            pass
        result.append(item)
    return result
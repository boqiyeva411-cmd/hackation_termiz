from datetime import date, datetime, timedelta
import time
import json
import mimetypes
import secrets
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

import pyotp
from flask import (
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import OperationalError
from werkzeug.utils import secure_filename

from .config import Config
from .database import (
    Crop,
    PlantDiagnosis,
    User,
    db,
    list_alerts,
    list_recommendations,
    recent_readings,
    save_recommendation,
)
from .services.ai_service import analyze_plant_image, generate_ai_recommendation, predict_disease_risk
from .services.sensor_service import get_current_reading, seed_demo_history
from .services.weather_service import get_weather


def _risk_forecast(risk):
    """Create a simple 4-day display forecast from the current risk estimate."""
    base = max(0, min(100, int(risk.get("risk_percent", 0) or 0)))
    labels = ("Bugun", "1-kun", "2-kun", "3-kun")
    values = [max(0, min(100, base + delta)) for delta in (0, 3, -2, 5)]
    return [
        {
            "day": label,
            "percent": value,
            "label": "Yuqori" if value >= 70 else "O‘rtacha" if value >= 40 else "Past",
        }
        for label, value in zip(labels, values)
    ]


def _safe_next_url(target):
    if not target:
        return None
    parsed = urlparse(target)
    if parsed.netloc or parsed.scheme or not target.startswith("/"):
        return None
    return target


def _valid_email(email):
    email = email.strip().lower()
    return "@" in email and "." in email.rsplit("@", 1)[-1] and len(email) <= 255


def _allowed_avatar(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in Config.ALLOWED_AVATAR_EXTENSIONS
    )


def _allowed_diagnosis_image(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in Config.ALLOWED_DIAGNOSIS_EXTENSIONS
    )


def _looks_like_image(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            header = handle.read(16)
    except OSError:
        return False

    return (
        header.startswith(b"\xff\xd8\xff")
        or header.startswith(b"\x89PNG\r\n\x1a\n")
        or (header.startswith(b"RIFF") and header[8:12] == b"WEBP")
    )


def _safe_crop_name(value):
    return " ".join((value or "").strip().split())[:120]


def _parse_planting_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _diagnosis_to_text(result):
    parts = [
        f"Kasallik/muammo: {result.get('disease_name', 'Aniq tashxis aniqlanmadi')}",
        f"Ishonchlilik: {result.get('confidence', 'past')}",
        f"Namlik xavfi: {result.get('moisture_risk_label', 'aniqlanmadi')}",
        f"Namlik tahlili: {result.get('moisture_analysis', '')}",
        f"Kasallik xavfi: {result.get('disease_risk', '')}",
    ]
    findings = result.get("visual_findings") or []
    if findings:
        parts.append("Rasmda ko‘ringan belgilar: " + "; ".join(findings))
    differentials = result.get("differential_diagnoses") or []
    if differentials:
        parts.append("Muqobil ehtimollar: " + "; ".join(differentials))
    treatments = result.get("local_treatments") or []
    if treatments:
        parts.append("Mahalliy vositalar: " + "; ".join(treatments))
    recommendations = result.get("practical_recommendations") or []
    if recommendations:
        parts.append("Amaliy tavsiyalar:\n- " + "\n- ".join(recommendations))
    if result.get("crop_advice"):
        parts.append("Ekin tavsiyasi: " + str(result["crop_advice"]))
    if result.get("warning"):
        parts.append("Ogohlantirish: " + str(result["warning"]))
    return "\n".join(parts)


def _parse_coordinate(raw, minimum, maximum):
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if minimum <= value <= maximum:
        return value
    return None


def _get_location_from_request():
    latitude = _parse_coordinate(request.form.get("latitude"), -90, 90)
    longitude = _parse_coordinate(request.form.get("longitude"), -180, 180)
    if latitude is None or longitude is None:
        return Config.DEFAULT_LATITUDE, Config.DEFAULT_LONGITUDE, Config.DEFAULT_LOCATION_NAME
    return round(latitude, 6), round(longitude, 6), "Brauzer lokatsiyasi"


def _commit_db(retries=4):
    delay = 0.15
    for attempt in range(retries):
        try:
            db.session.commit()
            return
        except OperationalError as exc:
            db.session.rollback()
            message = str(exc).lower()
            if "database is locked" not in message and "database table is locked" not in message:
                raise
            if attempt == retries - 1:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 1.0)


def _save_user_location(user, latitude, longitude, label=None):
    user.latitude = latitude
    user.longitude = longitude
    user.location_label = label or "Brauzer lokatsiyasi"
    _commit_db()


def _get_active_crop(user):
    return (
        Crop.query
        .filter_by(user_id=user.id, is_active=True)
        .order_by(Crop.id.desc())
        .first()
    )


def _set_active_crop(user, crop, commit=True):
    Crop.query.filter_by(user_id=user.id).update({"is_active": False})
    crop.is_active = True
    if commit:
        _commit_db()


def register_routes(app):
    seed_demo_history()

    @app.get("/")
    def index():
        return render_template("index.html", public_page=True)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard"))

        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            remember = request.form.get("remember") == "on"
            latitude, longitude, location_label = _get_location_from_request()

            user = User.query.filter_by(email=email).first()
            if not user or not user.check_password(password):
                flash("Email yoki parol noto‘g‘ri.", "error")
                return render_template("login.html", public_page=True), 401

            _save_user_location(user, latitude, longitude, location_label)

            if user.two_factor_enabled:
                session["pending_2fa_user_id"] = user.id
                session["pending_2fa_remember"] = remember
                next_url = _safe_next_url(request.form.get("next"))
                if next_url:
                    session["pending_2fa_next"] = next_url
                return redirect(url_for("verify_2fa"))

            login_user(user, remember=remember)
            next_url = _safe_next_url(request.form.get("next"))
            return redirect(next_url or url_for("dashboard"))

        return render_template(
            "login.html",
            public_page=True,
            next_url=_safe_next_url(request.args.get("next")) or "",
        )

    @app.route("/signup", methods=["GET", "POST"])
    def signup():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard"))

        if request.method == "POST":
            full_name = request.form.get("full_name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            confirm = request.form.get("confirm_password", "")
            latitude, longitude, location_label = _get_location_from_request()

            if len(full_name) < 2:
                flash("Ism-sharif kamida 2 belgidan iborat bo‘lishi kerak.", "error")
            elif not _valid_email(email):
                flash("To‘g‘ri email manzil kiriting.", "error")
            elif len(password) < 8:
                flash("Parol kamida 8 belgidan iborat bo‘lishi kerak.", "error")
            elif password != confirm:
                flash("Parollar mos kelmadi.", "error")
            elif User.query.filter_by(email=email).first():
                flash("Bu email bilan foydalanuvchi allaqachon mavjud.", "error")
            else:
                user = User(
                    full_name=full_name,
                    email=email,
                    role="farmer",
                    latitude=latitude,
                    longitude=longitude,
                    location_label=location_label,
                    subscription_plan="free_virtual",
                )
                user.set_password(password)
                db.session.add(user)
                _commit_db()
                login_user(user)
                flash("Hisob muvaffaqiyatli yaratildi.", "success")
                return redirect(url_for("dashboard"))

        return render_template("signup.html", public_page=True)

    @app.route("/verify-2fa", methods=["GET", "POST"])
    def verify_2fa():
        user_id = session.get("pending_2fa_user_id")
        if not user_id:
            return redirect(url_for("login"))

        user = db.session.get(User, user_id)
        if not user or not user.two_factor_enabled or not user.two_factor_secret:
            session.pop("pending_2fa_user_id", None)
            session.pop("pending_2fa_remember", None)
            session.pop("pending_2fa_next", None)
            return redirect(url_for("login"))

        if request.method == "POST":
            code = request.form.get("code", "").strip().replace(" ", "")
            if pyotp.TOTP(user.two_factor_secret).verify(code, valid_window=1):
                remember = bool(session.pop("pending_2fa_remember", False))
                next_url = session.pop("pending_2fa_next", None)
                session.pop("pending_2fa_user_id", None)
                login_user(user, remember=remember)
                return redirect(next_url or url_for("dashboard"))

            flash("Tasdiqlash kodi noto‘g‘ri yoki eskirgan.", "error")

        return render_template("verify_2fa.html", public_page=True)

    @app.post("/logout")
    @login_required
    def logout():
        logout_user()
        session.pop("pending_2fa_user_id", None)
        session.pop("pending_2fa_remember", None)
        session.pop("pending_2fa_next", None)
        flash("Tizimdan chiqildi.", "success")
        return redirect(url_for("login"))

    @app.get("/dashboard")
    @login_required
    def dashboard():
        latest = get_current_reading(current_user.serial_port)
        history = recent_readings(24)
        weather = get_weather(current_user.latitude, current_user.longitude)
        disease_risk = predict_disease_risk(latest, weather)
        disease_forecast = _risk_forecast(disease_risk)
        active_crop = _get_active_crop(current_user)
        crop_name = active_crop.crop_name if active_crop else ""
        if active_crop:
            recommendation, source = generate_ai_recommendation(
                latest,
                api_key=current_user.gemini_api_key,
                weather=weather,
                crop_name=crop_name,
            )
        else:
            recommendation = "AI tavsiyasi olishdan oldin quyidagi bo‘limda faol ekinni saqlang."
            source = "setup"
        latest["created_at"] = datetime.now().isoformat(timespec="seconds")
        return render_template(
            "dashboard.html",
            latest=latest,
            history=history,
            recommendation=recommendation,
            ai_source=source,
            weather=weather,
            disease_risk=disease_risk,
            disease_forecast=disease_forecast,
            active_crop=active_crop,
            crops=Crop.query.filter_by(user_id=current_user.id).order_by(Crop.crop_name.asc()).all(),
        )

    @app.post("/crops")
    @login_required
    def create_crop():
        crop_name = _safe_crop_name(request.form.get("crop_name"))
        planting_date = _parse_planting_date(request.form.get("planting_date", ""))
        if not crop_name:
            flash("Ekin nomini kiriting.", "error")
            return redirect(url_for("dashboard"))

        crop = Crop.query.filter(
            Crop.user_id == current_user.id,
            db.func.lower(Crop.crop_name) == crop_name.lower(),
        ).first()
        if crop:
            if planting_date and not crop.planting_date:
                crop.planting_date = planting_date
            _set_active_crop(current_user, crop)
            flash("Mavjud ekin faol qilindi.", "success")
            return redirect(url_for("dashboard"))

        crop = Crop(
            user_id=current_user.id,
            crop_name=crop_name,
            planting_date=planting_date,
            is_active=True,
        )
        try:
            Crop.query.filter_by(user_id=current_user.id).update({"is_active": False})
            db.session.add(crop)
            _commit_db()
        except OperationalError:
            db.session.rollback()
            flash("Ekinni saqlashda ma’lumotlar bazasi band bo‘ldi. Qayta urinib ko‘ring.", "error")
            return redirect(url_for("dashboard"))
        flash(f"{crop_name} faol ekin sifatida saqlandi.", "success")
        return redirect(url_for("dashboard"))

    @app.post("/crops/<int:crop_id>/activate")
    @login_required
    def activate_crop(crop_id):
        crop = Crop.query.filter_by(id=crop_id, user_id=current_user.id).first_or_404()
        try:
            _set_active_crop(current_user, crop)
        except OperationalError:
            db.session.rollback()
            flash("Ekinni almashtirishda ma’lumotlar bazasi band bo‘ldi.", "error")
            return redirect(url_for("dashboard"))
        flash(f"{crop.crop_name} faol ekin qilindi.", "success")
        return redirect(url_for("dashboard"))

    @app.get("/sensors")
    @login_required
    def sensors():
        latest = get_current_reading(current_user.serial_port)
        sensor_rows = [
            {
                "id": "SM-001",
                "type": "Soil Moisture",
                "value": f"{latest['soil_moisture']}%",
                "status": latest["status"],
                "last_update": latest.get("created_at", "Now"),
                "mode": latest.get("mode", "demo"),
            },
            {
                "id": "TMP-001",
                "type": "Temperature",
                "value": f"{latest['temperature']}°C",
                "status": "NORMAL",
                "last_update": latest.get("created_at", "Now"),
                "mode": latest.get("mode", "demo"),
            },
            {
                "id": "HUM-001",
                "type": "Humidity",
                "value": f"{latest['humidity']}%",
                "status": "NORMAL",
                "last_update": latest.get("created_at", "Now"),
                "mode": latest.get("mode", "demo"),
            },
            {
                "id": "WTR-001",
                "type": "Water Level",
                "value": f"{latest['water_level']}%",
                "status": "NORMAL",
                "last_update": latest.get("created_at", "Now"),
                "mode": latest.get("mode", "demo"),
            },
        ]
        return render_template("sensors.html", sensors=sensor_rows)

    @app.get("/analytics")
    @login_required
    def analytics():
        history = recent_readings(72)
        return render_template("analytics.html", history=history)

    @app.get("/alerts")
    @login_required
    def alerts():
        reading = get_current_reading(current_user.serial_port)
        weather = get_weather(current_user.latitude, current_user.longitude)
        risk = predict_disease_risk(reading, weather)
        forecast = _risk_forecast(risk)
        extra = {
            "type": "Warning",
            "message": f"{risk.get('title')}: {risk.get('risk_percent')}%. {risk.get('recommendation')}",
            "status": "ACTIVE",
            "created_at": "Hozir",
        }
        return render_template(
            "alerts.html",
            alerts=[extra] + list_alerts(),
            disease_risk=risk,
            disease_forecast=forecast,
        )

    @app.get("/recommendations")
    @login_required
    def recommendations():
        return render_template(
            "recommendations.html",
            recommendations=list_recommendations(),
        )

    @app.route("/diagnose", methods=["GET", "POST"])
    @login_required
    def diagnose():
        crops = (
            Crop.query
            .filter_by(user_id=current_user.id)
            .order_by(Crop.crop_name.asc())
            .all()
        )
        active_crop = _get_active_crop(current_user)

        if request.method == "POST":
            crop_name = _safe_crop_name(request.form.get("crop_name"))
            if not crop_name and active_crop:
                crop_name = active_crop.crop_name
            planting_date = _parse_planting_date(request.form.get("planting_date", ""))
            image = request.files.get("plant_image")

            if not crop_name:
                flash("Avval faol ekinni tanlang yoki ekin nomini kiriting.", "error")
                return render_template("diagnose.html", crops=crops, active_crop=active_crop, latest=get_current_reading(current_user.serial_port)), 400

            if not image or not image.filename:
                flash("O‘simlik rasmini yuklang.", "error")
                return render_template("diagnose.html", crops=crops, active_crop=active_crop, latest=get_current_reading(current_user.serial_port)), 400

            if not _allowed_diagnosis_image(image.filename):
                flash("Rasm PNG, JPG, JPEG yoki WEBP formatida bo‘lishi kerak.", "error")
                return render_template("diagnose.html", crops=crops, active_crop=active_crop, latest=get_current_reading(current_user.serial_port)), 400

            # Save/update Crop in a short transaction. Never hold this transaction while Gemini is running.
            crop = Crop.query.filter(
                db.func.lower(Crop.crop_name) == crop_name.lower(),
                Crop.user_id == current_user.id,
            ).first()
            try:
                if not crop:
                    Crop.query.filter_by(user_id=current_user.id).update({"is_active": False})
                    crop = Crop(
                        user_id=current_user.id,
                        crop_name=crop_name,
                        planting_date=planting_date,
                        is_active=True,
                    )
                    db.session.add(crop)
                    _commit_db()
                else:
                    changed = False
                    if planting_date and not crop.planting_date:
                        crop.planting_date = planting_date
                        changed = True
                    if not crop.is_active:
                        Crop.query.filter_by(user_id=current_user.id).update({"is_active": False})
                        crop.is_active = True
                        changed = True
                    if changed:
                        _commit_db()
            except OperationalError:
                db.session.rollback()
                flash("Ekin ma’lumotlarini saqlashda baza vaqtincha band bo‘ldi. Qayta urinib ko‘ring.", "error")
                return render_template("diagnose.html", crops=crops, active_crop=active_crop, latest=get_current_reading(current_user.serial_port)), 503

            filename_ext = image.filename.rsplit(".", 1)[1].lower()
            safe_filename = f"{uuid4().hex}.{filename_ext}"
            Config.DIAGNOSIS_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            absolute_path = Config.DIAGNOSIS_UPLOAD_DIR / safe_filename

            try:
                image.save(absolute_path)
            except OSError:
                flash("Rasmni saqlashda xatolik yuz berdi.", "error")
                return render_template("diagnose.html", crops=crops, active_crop=crop, latest=get_current_reading(current_user.serial_port)), 500

            if not _looks_like_image(absolute_path):
                absolute_path.unlink(missing_ok=True)
                flash("Yuklangan fayl haqiqiy rasm emas.", "error")
                return render_template("diagnose.html", crops=crops, active_crop=crop, latest=get_current_reading(current_user.serial_port)), 400

            # No sensor DB write here; get_current_reading() defaults to persist=False.
            reading = get_current_reading(current_user.serial_port)

            try:
                result = analyze_plant_image(
                    absolute_path,
                    crop_name,
                    reading.get("soil_moisture", 0),
                    api_key=current_user.gemini_api_key,
                )
            except Exception as exc:
                app.logger.exception("Plant diagnosis AI error: %s", exc)
                result = {
                    "analysis_status": "error",
                    "error_message": f"{type(exc).__name__}: {exc}",
                }

            if result.get("analysis_status") != "success":
                error_message = result.get("error_message") or result.get("warning") or "Gemini Vision tahlili bajarilmadi."
                app.logger.error("Vision diagnosis failed: %s", error_message)
                absolute_path.unlink(missing_ok=True)
                flash(f"Rasm tahlil qilinmadi: {error_message}", "error")
                return render_template(
                    "diagnose.html",
                    crops=(
                        Crop.query
                        .filter_by(user_id=current_user.id)
                        .order_by(Crop.crop_name.asc())
                        .all()
                    ),
                    active_crop=_get_active_crop(current_user),
                    latest=reading,
                ), 502

            recommendations_text = _diagnosis_to_text(result)
            diagnosis = PlantDiagnosis(
                user_id=current_user.id,
                image_path=f"uploads/diagnoses/{safe_filename}",
                crop_name=crop_name,
                disease_name=str(result.get("disease_name", "Aniq tashxis aniqlanmadi"))[:255],
                recommendations=recommendations_text,
            )

            try:
                db.session.add(diagnosis)
                _commit_db()
            except OperationalError as exc:
                db.session.rollback()
                app.logger.exception("Diagnosis DB save error: %s", exc)
                flash("Tahlil natijasini saqlashda baza vaqtincha band bo‘ldi. Qayta urinib ko‘ring.", "error")
                absolute_path.unlink(missing_ok=True)
                return render_template(
                    "diagnose.html",
                    crops=(
                        Crop.query
                        .filter_by(user_id=current_user.id)
                        .order_by(Crop.crop_name.asc())
                        .all()
                    ),
                    active_crop=_get_active_crop(current_user),
                    latest=reading,
                ), 503

            return render_template(
                "diagnosis_result.html",
                diagnosis=diagnosis,
                result=result,
                reading=reading,
            )

        return render_template(
            "diagnose.html",
            crops=crops,
            active_crop=active_crop,
            latest=get_current_reading(current_user.serial_port),
        )

    @app.get("/diagnoses")
    @login_required
    def diagnoses():
        items = (
            PlantDiagnosis.query
            .filter_by(user_id=current_user.id)
            .order_by(PlantDiagnosis.created_at.desc())
            .limit(30)
            .all()
        )
        return render_template("diagnoses.html", diagnoses=items)

    @app.get("/settings")
    @login_required
    def settings():
        two_factor_uri = ""
        if current_user.two_factor_secret:
            two_factor_uri = pyotp.TOTP(current_user.two_factor_secret).provisioning_uri(
                name=current_user.email,
                issuer_name="AgroAIoT",
            )
        return render_template(
            "settings.html",
            gemini_configured=bool(Config.GEMINI_API_KEY),
            user_api_configured=bool(current_user.gemini_api_key),
            system_serial_configured=bool(Config.SERIAL_PORT),
            two_factor_uri=two_factor_uri,
            default_latitude=Config.DEFAULT_LATITUDE,
            default_longitude=Config.DEFAULT_LONGITUDE,
            default_location_name=Config.DEFAULT_LOCATION_NAME,
        )

    @app.post("/settings/change-plan")
    @login_required
    def change_plan():
        plan = request.form.get("subscription_plan", "free_virtual").strip()
        if plan not in ("free_virtual", "pro_iot"):
            plan = "free_virtual"

        current_user.subscription_plan = plan
        _commit_db()

        if plan == "pro_iot":
            flash("Rejim 'To‘liq IoT (Datchikli) — $49/yil' ga o‘tkazildi.", "success")
        else:
            flash("Rejim 'Virtual IoT (Datchiksiz) — Bepul' ga o‘tkazildi.", "success")
        return redirect(url_for("settings"))

    @app.post("/settings/profile")
    @login_required
    def update_profile():
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()

        if len(full_name) < 2:
            flash("Ism-sharif noto‘g‘ri.", "error")
            return redirect(url_for("settings") + "#profile")

        if not _valid_email(email):
            flash("To‘g‘ri email manzil kiriting.", "error")
            return redirect(url_for("settings") + "#profile")

        duplicate = User.query.filter(
            User.email == email, User.id != current_user.id
        ).first()
        if duplicate:
            flash("Bu email boshqa akkauntga tegishli.", "error")
            return redirect(url_for("settings") + "#profile")

        current_user.full_name = full_name
        current_user.email = email
        current_user.phone = phone or None

        uploaded = request.files.get("avatar")
        if uploaded and uploaded.filename:
            if not _allowed_avatar(uploaded.filename):
                flash("Avatar faqat PNG, JPG, JPEG yoki WEBP bo‘lishi mumkin.", "error")
                return redirect(url_for("settings") + "#profile")

            extension = uploaded.filename.rsplit(".", 1)[1].lower()
            filename = f"user_{current_user.id}_{secrets.token_hex(8)}.{extension}"
            clean_name = secure_filename(filename)
            Config.AVATAR_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            uploaded.save(Config.AVATAR_UPLOAD_DIR / clean_name)

            old_avatar = current_user.avatar_filename
            current_user.avatar_filename = clean_name
            if old_avatar:
                old_path = Config.AVATAR_UPLOAD_DIR / old_avatar
                if old_path.exists():
                    old_path.unlink()

        _commit_db()
        flash("Shaxsiy ma’lumotlar saqlandi.", "success")
        return redirect(url_for("settings") + "#profile")

    @app.post("/settings/security")
    @login_required
    def update_security():
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_new_password", "")
        enable_2fa = request.form.get("two_factor_enabled") == "on"
        otp_code = request.form.get("otp_code", "").strip().replace(" ", "")

        if not current_user.check_password(current_password):
            flash("Joriy parol noto‘g‘ri.", "error")
            return redirect(url_for("settings") + "#security")

        if new_password:
            if len(new_password) < 8:
                flash("Yangi parol kamida 8 belgidan iborat bo‘lishi kerak.", "error")
                return redirect(url_for("settings") + "#security")
            if new_password != confirm_password:
                flash("Yangi parollar mos kelmadi.", "error")
                return redirect(url_for("settings") + "#security")
            current_user.set_password(new_password)

        if enable_2fa and not current_user.two_factor_enabled:
            if not current_user.two_factor_secret:
                current_user.two_factor_secret = pyotp.random_base32()

            if not otp_code:
                _commit_db()
                flash("2FA ni yoqish uchun authenticator ilovasidagi kodni kiriting.", "warning")
                return redirect(url_for("settings") + "#security")

            if not pyotp.TOTP(current_user.two_factor_secret).verify(otp_code, valid_window=1):
                db.session.rollback()
                flash("2FA tasdiqlash kodi noto‘g‘ri.", "error")
                return redirect(url_for("settings") + "#security")

            current_user.two_factor_enabled = True

        elif not enable_2fa:
            current_user.two_factor_enabled = False

        _commit_db()
        flash("Xavfsizlik sozlamalari saqlandi.", "success")
        return redirect(url_for("settings") + "#security")

    @app.post("/settings/system")
    @login_required
    def update_system_settings():
        notification_frequency = request.form.get("notification_frequency", "immediate")
        allowed_frequencies = {"immediate", "5m", "15m", "1h", "off"}

        if notification_frequency not in allowed_frequencies:
            notification_frequency = "immediate"

        current_user.notification_frequency = notification_frequency
        current_user.serial_port = request.form.get("serial_port", "").strip() or None

        api_key = request.form.get("gemini_api_key", "").strip()
        if api_key:
            current_user.gemini_api_key = api_key
        elif request.form.get("clear_gemini_api") == "on":
            current_user.gemini_api_key = ""

        _commit_db()
        flash("Tizim va AI sozlamalari saqlandi.", "success")
        return redirect(url_for("settings") + "#system")

    @app.get("/api/sensors")
    @login_required
    def api_sensors():
        reading = get_current_reading(current_user.serial_port)
        reading["created_at"] = datetime.now().isoformat(timespec="seconds")
        return jsonify(reading)

    @app.get("/api/monitoring")
    @login_required
    def api_monitoring():
        reading = get_current_reading(current_user.serial_port)
        reading["created_at"] = datetime.now().isoformat(timespec="seconds")
        weather = get_weather(current_user.latitude, current_user.longitude)
        risk = predict_disease_risk(reading, weather)
        return jsonify({
            "latest": reading,
            "history": recent_readings(24),
            "weather": weather,
            "disease_risk": risk,
            "disease_forecast": _risk_forecast(risk),
            "subscription_plan": getattr(current_user, "subscription_plan", "free_virtual"),
        })

    @app.post("/api/demo-danger")
    @login_required
    def api_demo_danger():
        # Client-side demo only: no database write and no hardware command.
        reading = get_current_reading(current_user.serial_port)
        demo = dict(reading)
        demo.update({
            "soil_moisture": 12,
            "status": "DRY",
            "temperature": 31.5,
            "air_temp": 31.5,
            "humidity": 88,
            "air_humidity": 88,
            "soil_temp": 34.0,
            "soil_temperature": 34.0,
            "light": 120.0,
            "water_level": 15,
            "mode": "demo-simulation",
            "created_at": datetime.now().isoformat(timespec="seconds"),
        })
        weather = get_weather(current_user.latitude, current_user.longitude)
        risk = predict_disease_risk(demo, weather)
        return jsonify({
            "latest": demo,
            "weather": weather,
            "disease_risk": risk,
            "disease_forecast": _risk_forecast(risk),
            "simulation": True,
        })

    @app.post("/api/location")
    @login_required
    def api_location():
        payload = request.get_json(silent=True) or {}
        latitude = _parse_coordinate(payload.get("latitude"), -90, 90)
        longitude = _parse_coordinate(payload.get("longitude"), -180, 180)
        if latitude is None or longitude is None:
            return jsonify({"ok": False, "message": "Koordinatalar noto‘g‘ri."}), 400
        current_user.latitude = round(latitude, 6)
        current_user.longitude = round(longitude, 6)
        current_user.location_label = "Brauzer lokatsiyasi"
        _commit_db()
        return jsonify({
            "ok": True,
            "latitude": current_user.latitude,
            "longitude": current_user.longitude,
            "location_label": current_user.location_label,
        })

    @app.get("/api/readings")
    @login_required
    def api_readings():
        try:
            limit = max(1, min(int(request.args.get("limit", 24)), 200))
        except ValueError:
            limit = 24
        return jsonify(recent_readings(limit))

    @app.post("/api/ai")
    @login_required
    def api_ai():
        payload = request.get_json(silent=True) or {}
        reading = payload or get_current_reading(current_user.serial_port)
        weather = get_weather(current_user.latitude, current_user.longitude)
        active_crop = _get_active_crop(current_user)
        crop_name = active_crop.crop_name if active_crop else ""
        if not active_crop:
            return jsonify({
                "message": "AI tavsiyasi olish uchun avval faol ekinni tanlang."
            }), 400

        recommendation, source = generate_ai_recommendation(
            reading,
            api_key=current_user.gemini_api_key,
            weather=weather,
            crop_name=crop_name,
        )
        save_recommendation(
            {**reading, "crop_name": crop_name, "weather": weather},
            recommendation,
            source,
        )
        return jsonify({"recommendation": recommendation, "source": source, "crop_name": crop_name})
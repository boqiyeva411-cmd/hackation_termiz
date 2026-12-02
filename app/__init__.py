import secrets
from pathlib import Path
from flask import Flask, abort, request, session
from flask_login import LoginManager

from .config import Config
from .database import User, db, ensure_bootstrap_admin, init_db
from .routes import register_routes


PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = PROJECT_ROOT / "templates"
STATIC_DIR = PROJECT_ROOT / "static"

login_manager = LoginManager()
login_manager.login_view = "login"
login_manager.login_message = "Iltimos, avval tizimga kiring."
login_manager.login_message_category = "warning"


@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None



def create_app():
    app = Flask(
        __name__,
        template_folder=str(TEMPLATES_DIR),
        static_folder=str(STATIC_DIR),
    )
    app.config.from_object(Config)

    db.init_app(app)
    login_manager.init_app(app)

    with app.app_context():
        db.create_all()
        init_db()
        ensure_bootstrap_admin()

    @app.context_processor
    def inject_ui_helpers():
        def csrf_token():
            token = session.get("_csrf_token")
            if not token:
                token = secrets.token_urlsafe(32)
                session["_csrf_token"] = token
            return token

        return {"csrf_token": csrf_token, "config": Config}

    @app.before_request
    def protect_state_changing_requests():
        if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return None

        supplied = request.form.get("_csrf_token") or request.headers.get("X-CSRFToken")
        expected = session.get("_csrf_token")
        if not expected or not supplied or not secrets.compare_digest(supplied, expected):
            abort(400, description="CSRF token is missing or invalid.")
        return None

    @app.template_filter("status_uz")
    def status_uz(value):
        return {
            "DRY": "QURUQ",
            "NORMAL": "ME’YORIDA",
            "WET": "NAM",
            "ONLINE": "ONLAYN",
            "ACTIVE": "FAOL",
        }.get(str(value).upper(), str(value))

    @app.template_filter("role_uz")
    def role_uz(value):
        return {"admin": "Administrator", "farmer": "Fermer"}.get(str(value).lower(), str(value))

    register_routes(app)
    return app

# ============================================================
# KEYSEC Nexus Intelligence — Flask Application Factory
# File: app.py
# ============================================================

import os
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from flask import Flask, render_template, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, current_user
from flask_wtf.csrf import CSRFProtect
from config import get_config

# Extensions (created here, bound to app in create_app)
db            = SQLAlchemy()
login_manager = LoginManager()
csrf          = CSRFProtect()


_BAD_KEYS = {"keysec-nexus-stable-key-v1-do-not-change", "changeme", "secret", "dev"}


def _load_or_create_secret() -> str:
    import secrets
    p = Path("instance/secret_key")
    p.parent.mkdir(exist_ok=True)
    if not p.exists():
        p.write_text(secrets.token_hex(32))
        p.chmod(0o600)
    return p.read_text().strip()


def create_app(config_class=None):
    app = Flask(__name__)

    # Config
    if config_class is None:
        config_class = get_config()
    app.config.from_object(config_class)

    # Keep session alive — prevent logout during long transcriptions
    from datetime import timedelta
    app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=8)
    app.config['SESSION_COOKIE_SECURE'] = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SAMESITE'] = "Lax"
    app.config['SESSION_COOKIE_NAME'] = "keysec_session"
    app.config['REMEMBER_COOKIE_HTTPONLY'] = True
    app.config['REMEMBER_COOKIE_SAMESITE'] = "Lax"

    # Never run with a built-in/default signing key: generate one and persist it
    if not app.config.get("SECRET_KEY") or app.config["SECRET_KEY"] in _BAD_KEYS:
        app.config["SECRET_KEY"] = _load_or_create_secret()

    # Ensure required directories exist
    for d in ["logs", "uploads/audio", "uploads/documents", "uploads/images", "exports"]:
        Path(d).mkdir(parents=True, exist_ok=True)

    # Extensions
    db.init_app(app)
    csrf.init_app(app)

    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please sign in to access KEYSEC Nexus."
    login_manager.login_message_category = "warning"

    @login_manager.user_loader
    def load_user(user_id):
        from models.user import User
        return db.session.get(User, int(user_id))

    # Logging
    _configure_logging(app)

    # Database — import ALL models first so SQLAlchemy registers every table
    with app.app_context():
        import models  # noqa triggers models/__init__.py which loads all models
        db.create_all()
        _seed_admin()
        _seed_default_slang()

    _register_security(app)

    # Blueprints
    from routes.reports        import reports_bp
    from routes.auth           import auth_bp
    from routes.dashboard      import dashboard_bp
    from routes.entities       import entities_bp
    from routes.communications import comms_bp
    from routes.intelligence   import intel_bp
    from routes.incidents      import incidents_bp
    from routes.admin          import admin_bp
    from routes.api            import api_bp

    app.register_blueprint(auth_bp,       url_prefix="/auth")
    app.register_blueprint(reports_bp,    url_prefix="/reports")
    app.register_blueprint(dashboard_bp,  url_prefix="/dashboard")
    app.register_blueprint(entities_bp,   url_prefix="/entities")
    app.register_blueprint(comms_bp,      url_prefix="/comms")
    app.register_blueprint(intel_bp,      url_prefix="/intel")
    app.register_blueprint(incidents_bp,  url_prefix="/incidents")
    app.register_blueprint(admin_bp,      url_prefix="/admin")
    app.register_blueprint(api_bp,        url_prefix="/api/v1")

    # Root route — send to dashboard if logged in, otherwise login
    @app.route("/")
    def index():
        if current_user.is_authenticated:
            return redirect(url_for("dashboard.index"))
        return redirect(url_for("auth.login"))

    # Error handlers
    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/403.html", error=e), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html", error=e), 404

    @app.errorhandler(500)
    def server_error(e):
        app.logger.error(f"500: {e}")
        return render_template("errors/500.html", error=e), 500

    # Custom Jinja2 filters
    import os as _os
    app.jinja_env.filters["basename"] = lambda p: _os.path.basename(str(p)) if p else ""

    # Inject variables into every template
    @app.context_processor
    def inject_globals():
        return {
            "app_name":      app.config.get("APP_NAME", "KEYSEC Nexus"),
            "app_version":   app.config.get("APP_VERSION", "1.0.0"),
            "facility_name": app.config.get("FACILITY_NAME", ""),
            "facility_id":   app.config.get("FACILITY_ID", ""),
            "llm_model":     app.config.get("LLM_MODEL_NAME", ""),
            "llm_provider":  app.config.get("LLM_PROVIDER_NAME", ""),
            "cjis_mode":     app.config.get("CJIS_MODE", True),
        }

    app.logger.info(f"KEYSEC Nexus started | model={app.config.get('LLM_MODEL_NAME')}")
    return app


def _register_security(app):
    from flask import request, abort

    CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com "
           "https://unpkg.com https://cdnjs.cloudflare.com https://cdn.jsdelivr.net; "
           "style-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com https://fonts.googleapis.com; "
           "font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data: blob:; "
           "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")

    @app.after_request
    def headers(resp):
        resp.headers.setdefault("Content-Security-Policy", CSP)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        resp.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if current_user.is_authenticated or request.path.startswith(("/auth", "/api")):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.before_request
    def enforce_password_change():
        if (current_user.is_authenticated and getattr(current_user, "must_change_password", False)
                and request.endpoint not in ("auth.change_password", "auth.logout", "static")):
            return redirect(url_for("auth.change_password"))


def _seed_admin():
    from models.user import User
    if not User.query.filter_by(username="admin").first():
        admin = User(
            username="admin",
            email="admin@keysec.local",
            full_name="System Administrator",
            role="admin",
            is_active=True,
            must_change_password=True,
        )
        admin.set_password("ChangeMe123!")
        db.session.add(admin)
        db.session.commit()
        print("[DB] Default admin created (forced password change on first login). See README.")
    else:
        print("[DB] Admin already exists.")


def _seed_default_slang():
    from models.slang import SlangTerm
    terms = [
        ("green",       "marijuana",         "drug",          "high"),
        ("butter",      "heroin",            "drug",          "high"),
        ("ice",         "methamphetamine",   "drug",          "high"),
        ("ticket",      "contraband item",   "contraband",    "medium"),
        ("kite",        "written note",      "communication", "low"),
        ("shank",       "weapon/knife",      "weapon",        "critical"),
        ("shiv",        "weapon/knife",      "weapon",        "critical"),
        ("strap",       "weapon/firearm",    "weapon",        "critical"),
        ("click",       "gang affiliation",  "gang",          "high"),
        ("homie",       "gang associate",    "gang",          "medium"),
        ("the man",     "authority/officer", "evasion",       "medium"),
        ("po-po",       "law enforcement",   "evasion",       "low"),
        ("five-oh",     "law enforcement",   "evasion",       "low"),
        ("drop a kite", "send a message",    "communication", "low"),
        ("city",        "cigarettes",        "contraband",    "medium"),
        ("rocket fuel", "pruno/alcohol",     "drug",          "high"),
    ]
    added = 0
    for term, meaning, category, risk in terms:
        if not SlangTerm.query.filter_by(term=term).first():
            db.session.add(SlangTerm(
                term=term, meaning=meaning,
                category=category, risk_level=risk,
                confirmed=True, source="system_default",
            ))
            added += 1
    if added:
        db.session.commit()
        print(f"[DB] Seeded {added} slang terms.")


def _configure_logging(app):
    fmt = logging.Formatter(
        "[%(asctime)s] %(levelname)s %(module)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    fh = RotatingFileHandler("logs/app.log", maxBytes=5*1024*1024, backupCount=5)
    fh.setFormatter(fmt)
    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    app.logger.addHandler(fh)
    app.logger.addHandler(ch)
    app.logger.setLevel(logging.DEBUG if app.debug else logging.INFO)

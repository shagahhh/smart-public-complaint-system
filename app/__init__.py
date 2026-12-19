import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import text

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()

CATEGORIES = [
    "Road and Transportation",
    "Water Supply",
    "Electricity",
    "Waste Management",
    "Drainage",
    "Public Safety",
    "Street Lights",
    "Other Public Issues",
]
STATUSES = ["Submitted", "Under Review", "Assigned", "In Progress", "Resolved", "Rejected"]
DEPARTMENTS = [
    "Roads & Transport", "Water Supply", "Electricity", "Sanitation",
    "Drainage", "Public Safety", "Street Lighting", "General Services",
]


def create_app(test_config=None):
    load_dotenv()
    app = Flask(__name__, instance_relative_config=True,
                template_folder="../templates", static_folder="../static")
    app.config.from_mapping(
        SECRET_KEY=os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32),
        SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL", "sqlite:///complaints.db"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        MAX_CONTENT_LENGTH=int(os.getenv("MAX_CONTENT_LENGTH", "25165824")),
        UPLOAD_FOLDER=os.getenv("UPLOAD_FOLDER", os.path.join(app.instance_path, "uploads")),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true",
        REMEMBER_COOKIE_HTTPONLY=True,
        WTF_CSRF_TIME_LIMIT=3600,
        DEBUG=False,
    )
    if test_config:
        app.config.update(test_config)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message_category = "warning"

    from app.models import Admin, Department
    from app.auth import bp as auth_bp
    from app.citizen import bp as citizen_bp
    from app.admin import bp as admin_bp
    from app.main import bp as main_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(citizen_bp)
    app.register_blueprint(admin_bp)

    @app.context_processor
    def inject_navigation():
        return {"categories": CATEGORIES, "statuses": STATUSES}

    @app.errorhandler(413)
    def file_too_large(_error):
        from flask import flash, redirect, url_for
        flash("The selected request is too large. Maximum request size is 24 MB.", "danger")
        return redirect(url_for("citizen.new_complaint"))

    with app.app_context():
        db.create_all()
        for name in DEPARTMENTS:
            if not Department.query.filter_by(name=name).first():
                db.session.add(Department(name=name))
        admin_email = os.getenv("ADMIN_EMAIL", "").strip().lower()
        admin_password = os.getenv("ADMIN_PASSWORD", "")
        if admin_email and admin_password and (
            len(admin_password) < 12
            or not any(char.isupper() for char in admin_password)
            or not any(char.islower() for char in admin_password)
            or not any(char.isdigit() for char in admin_password)
        ):
            raise ValueError("Initial administrator password must be at least 12 characters with uppercase, lowercase, and a number.")
        if admin_email and admin_password and not Admin.query.filter_by(email=admin_email).first():
            admin = Admin(name=os.getenv("ADMIN_NAME", "System Administrator"), email=admin_email)
            admin.set_password(admin_password)
            db.session.add(admin)
        db.session.commit()
        try:
            db.session.execute(text("SELECT 1"))
        except Exception:
            db.session.rollback()
            raise

    return app


@login_manager.user_loader
def load_user(user_id):
    from app.models import Admin, User
    if not user_id or ":" not in user_id:
        return None
    kind, record_id = user_id.split(":", 1)
    model = Admin if kind == "a" else User if kind == "c" else None
    return db.session.get(model, int(record_id)) if model else None

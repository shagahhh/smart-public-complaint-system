from flask import Blueprint, current_app, jsonify, render_template, send_from_directory
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.models import Complaint, User
bp = Blueprint("main", __name__)


@bp.get("/favicon.ico")
def favicon():
    return send_from_directory(current_app.static_folder, "favicon.svg", mimetype="image/svg+xml")


@bp.get("/")
def home():
    try:
        stats = {
            "complaints": Complaint.query.count(),
            "resolved": Complaint.query.filter_by(status="Resolved").count(),
            "citizens": User.query.filter_by(is_active_account=True).count(),
        }
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Homepage statistics could not be loaded.")
        stats = None
    return render_template("home.html", stats=stats)


@bp.get("/health")
def health():
    try:
        db.session.execute(text("SELECT 1 FROM users LIMIT 1"))
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Health check failed because the database is unavailable.")
        return jsonify(status="degraded", database="unavailable"), 503
    return jsonify(status="ok", database="ok")

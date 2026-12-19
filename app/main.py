from flask import Blueprint, render_template

from app.models import Complaint, User
bp = Blueprint("main", __name__)


@bp.get("/")
def home():
    stats = {
        "complaints": Complaint.query.count(),
        "resolved": Complaint.query.filter_by(status="Resolved").count(),
        "citizens": User.query.filter_by(is_active_account=True).count(),
    }
    return render_template("home.html", stats=stats)

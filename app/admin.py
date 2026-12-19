import csv
import io

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func, or_

from app import STATUSES, db
from app.models import Complaint, ComplaintUpdate, Department, User
from app.security import admin_required

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.get("/")
@admin_required
def dashboard():
    counts = {status: Complaint.query.filter_by(status=status).count() for status in STATUSES}
    total = Complaint.query.count()
    by_category = db.session.query(Complaint.category, func.count(Complaint.id)).group_by(Complaint.category).all()
    recent = Complaint.query.order_by(Complaint.created_at.desc()).limit(8).all()
    return render_template("admin/dashboard.html", counts=counts, total=total,
                           by_category=by_category, recent=recent)


@bp.get("/complaints")
@admin_required
def complaints():
    query = Complaint.query.join(User)
    term = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    category = request.args.get("category", "")
    if term:
        like = "%" + term + "%"
        query = query.filter(or_(Complaint.tracking_id.ilike(like), Complaint.title.ilike(like),
                                 Complaint.district.ilike(like), User.name.ilike(like), User.email.ilike(like)))
    if status in STATUSES:
        query = query.filter(Complaint.status == status)
    if category:
        query = query.filter(Complaint.category == category)
    results = query.order_by(Complaint.created_at.desc()).all()
    return render_template("admin/complaints.html", complaints=results, term=term, selected_status=status,
                           selected_category=category)


@bp.route("/complaints/<int:complaint_id>", methods=["GET", "POST"])
@admin_required
def complaint_detail(complaint_id):
    complaint = db.session.get(Complaint, complaint_id)
    if not complaint:
        abort(404)
    departments = Department.query.order_by(Department.name).all()
    if request.method == "POST":
        status = request.form.get("status", "")
        department_id = request.form.get("department_id", "").strip()
        remarks = request.form.get("remarks", "").strip()
        department = db.session.get(Department, int(department_id)) if department_id.isdigit() else None
        if status not in STATUSES:
            flash("Choose a valid complaint status.", "danger")
        elif department_id and not department:
            flash("Choose a valid department.", "danger")
        elif len(remarks) > 3000:
            flash("Remarks must be 3,000 characters or fewer.", "danger")
        else:
            old_status = complaint.status
            old_department_id = complaint.department_id
            complaint.status = status
            complaint.department = department
            assignment_changed = (department.id if department else None) != old_department_id
            if status != old_status or remarks or assignment_changed:
                if assignment_changed and not remarks:
                    remarks = "Assigned to " + department.name + "." if department else "Department assignment removed."
                elif status != old_status and not remarks:
                    remarks = "Status updated to " + status + "."
                db.session.add(ComplaintUpdate(complaint_id=complaint.id, admin_id=current_user.id,
                                               status=status, remarks=remarks))
            db.session.commit()
            flash("Complaint update saved.", "success")
            return redirect(url_for("admin.complaint_detail", complaint_id=complaint.id))
    return render_template("admin/detail.html", complaint=complaint, departments=departments)


@bp.get("/users")
@admin_required
def users():
    term = request.args.get("q", "").strip()
    query = User.query
    if term:
        like = "%" + term + "%"
        query = query.filter(or_(User.name.ilike(like), User.email.ilike(like), User.district.ilike(like)))
    return render_template("admin/users.html", users=query.order_by(User.created_at.desc()).all(), term=term)


@bp.post("/users/<int:user_id>/toggle")
@admin_required
def toggle_user(user_id):
    user = db.session.get(User, user_id)
    if not user:
        abort(404)
    user.is_active_account = not user.is_active_account
    db.session.commit()
    flash(("Account enabled." if user.is_active_account else "Account disabled."), "success")
    return redirect(url_for("admin.users"))


@bp.get("/report.csv")
@admin_required
def report():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Tracking ID", "Title", "Category", "Status", "District", "Citizen", "Department", "Created"])
    for complaint in Complaint.query.order_by(Complaint.created_at.desc()).all():
        writer.writerow([complaint.tracking_id, complaint.title, complaint.category, complaint.status,
                         complaint.district, complaint.citizen.name,
                         complaint.department.name if complaint.department else "",
                         complaint.created_at.isoformat()])
    return Response("\ufeff" + output.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=complaint-report.csv"})

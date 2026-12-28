import os
import secrets
from datetime import datetime, timezone

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required
from PIL import Image, UnidentifiedImageError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.utils import secure_filename

from app import CATEGORIES, STATUSES, db
from app.models import Complaint, ComplaintUpdate, UploadedFile
from app.security import citizen_required
from app.validation import is_valid_phone

bp = Blueprint("citizen", __name__)
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024


def _validate_images(files):
    accepted = []
    for uploaded in files:
        if not uploaded or not uploaded.filename:
            continue
        original = secure_filename(uploaded.filename)
        ext = original.rsplit(".", 1)[-1].lower() if "." in original else ""
        if ext not in ALLOWED_EXTENSIONS:
            raise ValueError("Images must be JPG, PNG, or WebP files.")
        data = uploaded.read(MAX_IMAGE_BYTES + 1)
        uploaded.stream.seek(0)
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError("Each image must be 5 MB or smaller.")
        try:
            image = Image.open(uploaded.stream)
            image.verify()
            mime = Image.MIME.get(image.format)
            if mime not in {"image/jpeg", "image/png", "image/webp"}:
                raise ValueError("The uploaded file is not a supported image.")
            uploaded.stream.seek(0)
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError, ValueError):
            raise ValueError("One of the selected files is not a valid image.")
        accepted.append((uploaded, original, mime))
    if len(accepted) > 4:
        raise ValueError("You can attach up to four images.")
    return accepted


@bp.get("/dashboard")
@citizen_required
def dashboard():
    complaints = Complaint.query.filter_by(citizen_id=current_user.id).order_by(Complaint.created_at.desc()).all()
    stats = {status: sum(1 for c in complaints if c.status == status) for status in STATUSES}
    stats["Pending"] = sum(1 for c in complaints if c.status in {"Submitted", "Under Review", "Assigned"})
    return render_template("citizen/dashboard.html", complaints=complaints, stats=stats)


@bp.route("/complaints/new", methods=["GET", "POST"])
@citizen_required
def new_complaint():
    if request.method == "POST":
        category = request.form.get("category", "")
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()
        district = request.form.get("district", "").strip()
        lat = request.form.get("latitude", "").strip()
        lon = request.form.get("longitude", "").strip()
        try:
            files = _validate_images(request.files.getlist("images"))
            latitude = float(lat) if lat else None
            longitude = float(lon) if lon else None
            if (latitude is None) != (longitude is None):
                raise ValueError("Select both latitude and longitude, or leave map coordinates empty.")
            if latitude is not None and (not -90 <= latitude <= 90 or not -180 <= longitude <= 180):
                raise ValueError("The selected map coordinates are invalid.")
            if category not in CATEGORIES or not 5 <= len(title) <= 160 or not 20 <= len(description) <= 5000 or not location or len(location) > 240 or not district or len(district) > 100:
                raise ValueError("Complete each required field. Titles need 5–160 characters and descriptions 20–5,000.")
        except (ValueError, OSError) as exc:
            flash(str(exc), "danger")
            return render_template("citizen/new_complaint.html", form=request.form)

        saved_paths = []
        for _attempt in range(3):
            tracking_id = "SPCR-" + datetime.now(timezone.utc).strftime("%y%m%d") + "-" + secrets.token_hex(4).upper()
            complaint = Complaint(
                tracking_id=tracking_id, citizen_id=current_user.id, category=category, title=title,
                description=description, location=location, district=district,
                latitude=latitude, longitude=longitude, status="Submitted",
            )
            db.session.add(complaint)
            try:
                db.session.flush()
                db.session.add(ComplaintUpdate(complaint_id=complaint.id, status="Submitted",
                                               remarks="Complaint received and submitted for review."))
                for uploaded, original, mime in files:
                    stored_name = secrets.token_hex(20) + "." + original.rsplit(".", 1)[-1].lower()
                    destination = os.path.join(current_app.config["UPLOAD_FOLDER"], stored_name)
                    uploaded.save(destination)
                    saved_paths.append(destination)
                    db.session.add(UploadedFile(complaint_id=complaint.id, stored_name=stored_name,
                                                original_name=original, mime_type=mime))
                db.session.commit()
                break
            except IntegrityError:
                db.session.rollback()
                for path in saved_paths:
                    try:
                        if os.path.exists(path):
                            os.remove(path)
                    except OSError:
                        pass
                saved_paths = []
                if _attempt == 2:
                    flash("The complaint could not be submitted because a record conflict occurred. Please try again.", "danger")
                    return render_template("citizen/new_complaint.html", form=request.form)
            except (OSError, SQLAlchemyError) as exc:
                db.session.rollback()
                for path in saved_paths:
                    try:
                        if os.path.exists(path):
                            os.remove(path)
                    except OSError:
                        pass
                current_app.logger.exception("Complaint or image save failed.")
                if isinstance(exc, OSError):
                    flash("The complaint photo could not be saved. Please try again or submit without this photo.", "danger")
                else:
                    flash("The complaint could not be submitted because the database is temporarily unavailable.", "danger")
                return render_template("citizen/new_complaint.html", form=request.form)
        flash("Complaint submitted. Save your tracking ID: " + tracking_id, "success")
        return redirect(url_for("citizen.complaint_detail", complaint_id=complaint.id))
    return render_template("citizen/new_complaint.html", form={})


@bp.get("/complaints/<int:complaint_id>")
@citizen_required
def complaint_detail(complaint_id):
    complaint = Complaint.query.filter_by(id=complaint_id, citizen_id=current_user.id).first_or_404()
    return render_template("citizen/detail.html", complaint=complaint)


@bp.route("/track", methods=["GET", "POST"])
def track():
    complaint = None
    tracking_id = request.values.get("tracking_id", "").strip().upper()
    if tracking_id:
        try:
            complaint = Complaint.query.filter_by(tracking_id=tracking_id).first()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Tracking is temporarily unavailable because the database is offline.", "danger")
            return render_template("citizen/track.html", complaint=None, tracking_id=tracking_id)
        identity = current_user.get_id() if current_user.is_authenticated else None
        if complaint and (not identity or not identity.startswith("c:") or complaint.citizen_id != current_user.id):
            complaint = None
            flash("Sign in with the account that submitted this complaint to view its tracking details.", "warning")
        elif not complaint:
            flash("No complaint was found with that tracking ID.", "warning")
    return render_template("citizen/track.html", complaint=complaint, tracking_id=tracking_id)


@bp.get("/complaints/files/<int:file_id>")
@login_required
def complaint_file(file_id):
    file_record = db.session.get(UploadedFile, file_id)
    if not file_record:
        abort(404)
    if not current_user.get_id().startswith("a:") and file_record.complaint.citizen_id != current_user.id:
        abort(403)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], file_record.stored_name,
                               mimetype=file_record.mime_type, as_attachment=False,
                               download_name=file_record.original_name)


@bp.route("/profile", methods=["GET", "POST"])
@citizen_required
def profile():
    if request.method == "POST":
        name = request.form.get("name", "").strip()[:120]
        phone = request.form.get("phone", "").strip()
        district = request.form.get("district", "").strip()[:100] or None
        if not name:
            flash("Name is required.", "danger")
        elif not is_valid_phone(phone):
            flash("Enter a valid phone number using 7–15 digits.", "danger")
        else:
            current_user.name = name
            current_user.phone = phone[:30] or None
            current_user.district = district
            try:
                db.session.commit()
                flash("Profile updated.", "success")
                return redirect(url_for("citizen.profile"))
            except SQLAlchemyError:
                db.session.rollback()
                flash("Your profile could not be updated because the database is temporarily unavailable.", "danger")
    return render_template("citizen/profile.html")

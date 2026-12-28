from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_user, logout_user
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from email_validator import EmailNotValidError, validate_email

from app import db
from app.models import Admin, User
from app.validation import is_valid_phone

bp = Blueprint("auth", __name__)


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("admin.dashboard" if current_user.get_id().startswith("a:") else "citizen.dashboard"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        district = request.form.get("district", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        try:
            email = validate_email(email, check_deliverability=False).normalized
        except EmailNotValidError:
            email = ""
        if not name or len(name) > 120 or not email or len(email) > 254:
            flash("Enter a valid name and email address.", "danger")
        elif not is_valid_phone(phone):
            flash("Enter a valid phone number using 7–15 digits.", "danger")
        elif len(password) < 10 or not any(c.isupper() for c in password) or not any(c.isdigit() for c in password):
            flash("Password must be at least 10 characters and include an uppercase letter and a number.", "danger")
        elif password != confirm:
            flash("Passwords do not match.", "danger")
        else:
            try:
                account_exists = (User.query.filter(func.lower(User.email) == email).first()
                                  or Admin.query.filter(func.lower(Admin.email) == email).first())
            except SQLAlchemyError:
                db.session.rollback()
                flash("We could not check account availability because the database is temporarily unavailable.", "danger")
                account_exists = True
            if account_exists:
                flash("An account with that email already exists.", "danger")
            else:
                user = User(name=name, email=email, phone=phone[:30] or None, district=district[:100] or None)
                user.set_password(password)
                db.session.add(user)
                try:
                    db.session.commit()
                    login_user(user)
                    flash("Your account is ready. Welcome!", "success")
                    return redirect(url_for("citizen.dashboard"))
                except IntegrityError:
                    db.session.rollback()
                    flash("An account with that email already exists.", "danger")
                except SQLAlchemyError:
                    db.session.rollback()
                    flash("We could not create your account because the database is temporarily unavailable.", "danger")
    return render_template("auth/register.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("admin.dashboard" if current_user.get_id().startswith("a:") else "citizen.dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        try:
            user = User.query.filter(func.lower(User.email) == email).first()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Sign-in is temporarily unavailable because the database is offline.", "danger")
            return render_template("auth/login.html")
        if not user or not user.check_password(password) or not user.is_active:
            flash("Email or password is incorrect, or the account is inactive.", "danger")
        else:
            login_user(user, remember=bool(request.form.get("remember")))
            return redirect(url_for("citizen.dashboard"))
    return render_template("auth/login.html")


@bp.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if current_user.is_authenticated:
        if current_user.get_id().startswith("a:"):
            return redirect(url_for("admin.dashboard"))
        flash("Sign out of your citizen account before using administrator login.", "warning")
        return redirect(url_for("auth.admin_login"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        try:
            admin = Admin.query.filter(func.lower(Admin.email) == email).first()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Administrator sign-in is temporarily unavailable because the database is offline.", "danger")
            return render_template("auth/admin_login.html")
        if not admin or not admin.check_password(password) or not admin.is_active:
            flash("Administrator email or password is incorrect.", "danger")
        else:
            login_user(admin, remember=bool(request.form.get("remember")))
            return redirect(url_for("admin.dashboard"))
    return render_template("auth/admin_login.html")


@bp.post("/logout")
def logout():
    if current_user.is_authenticated:
        logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("main.home"))

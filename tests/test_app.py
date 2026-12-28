import csv
import io
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from flask import Flask
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError

from app import _get_persistent_secret_key, create_app, db
from app.models import Admin, Complaint, Department, User


class ComplaintAppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + os.path.join(self.temp.name, "test.db"),
            "UPLOAD_FOLDER": os.path.join(self.temp.name, "uploads"),
            "SECRET_KEY": "test-key",
        })
        self.client = self.app.test_client()
        with self.app.app_context():
            db.drop_all()
            db.create_all()
            self.user = User(name="Test Citizen", email="citizen@example.com")
            self.user.set_password("StrongPass123")
            self.admin = Admin(name="Test Admin", email="admin@example.com")
            self.admin.set_password("AdminPass123")
            self.department = Department(name="Roads & Transport")
            db.session.add_all([self.user, self.admin, self.department])
            db.session.commit()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
            db.session.remove()
            db.engine.dispose()
        self.temp.cleanup()

    def test_registration_and_auth_protection(self):
        response = self.client.post("/register", data={
            "name": "New Citizen", "email": "new@example.com", "password": "LongEnough123",
            "confirm_password": "LongEnough123",
        }, follow_redirects=True)
        self.assertIn(b"Your account is ready", response.data)
        self.assertEqual(self.client.get("/admin/").status_code, 403)
        self.client.post("/logout")
        response = self.client.post("/register", data={
            "name": "Duplicate Citizen", "email": "citizen@example.com", "password": "LongEnough123",
            "confirm_password": "LongEnough123",
        }, follow_redirects=True)
        self.assertIn(b"already exists", response.data)
        self.assertEqual(self.client.get("/dashboard").status_code, 302)

    def test_phone_numbers_are_validated_on_registration_and_profile(self):
        response = self.client.post("/register", data={
            "name": "Invalid Phone", "email": "invalid-phone@example.com", "phone": "call me",
            "password": "LongEnough123", "confirm_password": "LongEnough123",
        }, follow_redirects=True)
        self.assertIn(b"valid phone number", response.data)
        with self.app.app_context():
            self.assertIsNone(User.query.filter_by(email="invalid-phone@example.com").first())

        response = self.client.post("/register", data={
            "name": "Valid Phone", "email": "valid-phone@example.com", "phone": "+1 (234) 567-8901",
            "password": "LongEnough123", "confirm_password": "LongEnough123",
        }, follow_redirects=True)
        self.assertIn(b"Your account is ready", response.data)
        with self.app.app_context():
            registered = User.query.filter_by(email="valid-phone@example.com").one()
            self.assertEqual(registered.phone, "+1 (234) 567-8901")

        self.client.post("/logout")
        self.client.post("/login", data={"email": "citizen@example.com", "password": "StrongPass123"})
        response = self.client.post("/profile", data={
            "name": "Should Not Be Saved", "phone": "123", "district": "Central",
        }, follow_redirects=True)
        self.assertIn(b"valid phone number", response.data)
        with self.app.app_context():
            citizen = User.query.filter_by(email="citizen@example.com").one()
            self.assertEqual(citizen.name, "Test Citizen")
            self.assertIsNone(citizen.phone)

    def test_registration_rejects_weak_and_mismatched_passwords(self):
        submissions = (
            ("weak@example.com", "short", "short", b"at least 10 characters"),
            ("mismatch@example.com", "LongEnough123", "DifferentPass123", b"Passwords do not match"),
        )
        for email, password, confirmation, message in submissions:
            response = self.client.post("/register", data={
                "name": "Password Test", "email": email,
                "password": password, "confirm_password": confirmation,
            }, follow_redirects=True)
            self.assertIn(message, response.data)
        with self.app.app_context():
            self.assertIsNone(User.query.filter_by(email="weak@example.com").first())
            self.assertIsNone(User.query.filter_by(email="mismatch@example.com").first())

    def test_registration_handles_database_and_duplicate_commit_failures(self):
        with patch("app.auth.db.session.commit", side_effect=SQLAlchemyError("offline")):
            response = self.client.post("/register", data={
                "name": "Offline User", "email": "offline@example.com",
                "password": "StrongPass123", "confirm_password": "StrongPass123",
            }, follow_redirects=True)
        self.assertIn(b"temporarily unavailable", response.data)

        with patch("app.auth.db.session.commit",
                   side_effect=IntegrityError("INSERT", {}, Exception("duplicate email"))):
            response = self.client.post("/register", data={
                "name": "Race User", "email": "race@example.com",
                "password": "StrongPass123", "confirm_password": "StrongPass123",
            }, follow_redirects=True)
        self.assertIn(b"email already exists", response.data)

    def test_profile_write_failure_is_reported_and_data_is_unchanged(self):
        self.client.post("/login", data={"email": "citizen@example.com", "password": "StrongPass123"})
        with patch("app.citizen.db.session.commit", side_effect=SQLAlchemyError("offline")):
            response = self.client.post("/profile", data={
                "name": "Unsaved Name", "phone": "", "district": "Unsaved District",
            }, follow_redirects=True)
        self.assertIn(b"temporarily unavailable", response.data)
        with self.app.app_context():
            citizen = User.query.filter_by(email="citizen@example.com").one()
            self.assertEqual(citizen.name, "Test Citizen")
            self.assertNotEqual(citizen.district, "Unsaved District")

    def test_citizen_complaint_and_tracking(self):
        self.client.post("/login", data={"email": "citizen@example.com", "password": "StrongPass123"})
        response = self.client.post("/complaints/new", data={
            "category": "Water Supply", "title": "Broken water main", "description": "There has been no water supply for two days.",
            "location": "Main Street", "district": "Central",
        }, follow_redirects=True)
        self.assertIn(b"SPCR-", response.data)
        with self.app.app_context():
            complaint = Complaint.query.one()
            tracking = complaint.tracking_id
            self.assertEqual(complaint.status, "Submitted")
        response = self.client.get("/track?tracking_id=" + tracking)
        self.assertIn(tracking.encode(), response.data)
        self.client.post("/logout")
        response = self.client.get("/track?tracking_id=" + tracking)
        self.assertIn(b"Sign in with the account", response.data)
        self.assertNotIn(b"There has been no water supply", response.data)

    def test_role_and_complaint_ownership_boundaries(self):
        with self.app.app_context():
            owner = User(name="Other Citizen", email="other@example.com")
            owner.set_password("OtherPass123")
            db.session.add(owner)
            db.session.flush()
            complaint = Complaint(
                tracking_id="SPCR-OTHER-1234", citizen_id=owner.id, category="Water Supply",
                title="Private complaint", description="Complaint details are visible only to its owner.",
                location="Private Street", district="Central",
            )
            db.session.add(complaint)
            db.session.commit()
            complaint_id = complaint.id

        self.client.post("/login", data={"email": "citizen@example.com", "password": "StrongPass123"})
        self.assertEqual(self.client.get("/admin/").status_code, 403)
        self.assertEqual(self.client.get(f"/complaints/{complaint_id}").status_code, 404)
        self.client.post("/logout")
        self.client.post("/admin/login", data={"email": "admin@example.com", "password": "AdminPass123"})
        self.assertEqual(self.client.get("/dashboard").status_code, 403)
        self.assertEqual(self.client.get("/profile").status_code, 403)

    def test_login_and_admin_search_treat_sql_injection_as_data(self):
        response = self.client.post("/login", data={
            "email": "' OR 1=1 --", "password": "anything",
        }, follow_redirects=True)
        self.assertIn(b"Email or password is incorrect", response.data)
        self.assertFalse(self.client.get("/admin/").status_code == 200)

        self.client.post("/admin/login", data={"email": "admin@example.com", "password": "AdminPass123"})
        response = self.client.get("/admin/complaints?q=%27%20OR%201%3D1%20--")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"No matching complaints", response.data)

    def test_invalid_image_upload_is_rejected_without_database_writes(self):
        self.client.post("/login", data={"email": "citizen@example.com", "password": "StrongPass123"})
        data = {
            "category": "Public Safety", "title": "Invalid image test",
            "description": "This upload uses a false image signature for validation.",
            "location": "Central crossing", "district": "Central",
            "images": (io.BytesIO(b"not an actual image"), "broken.png"),
        }
        response = self.client.post("/complaints/new", data=data, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"not a valid image", response.data)
        with self.app.app_context():
            self.assertEqual(Complaint.query.count(), 0)

    def test_invalid_complaint_fields_are_rejected_without_database_writes(self):
        self.client.post("/login", data={"email": "citizen@example.com", "password": "StrongPass123"})
        response = self.client.post("/complaints/new", data={
            "category": "Unknown category", "title": "bad", "description": "too short",
            "location": "Central crossing", "district": "Central",
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Complete each required field", response.data)
        with self.app.app_context():
            self.assertEqual(Complaint.query.count(), 0)

    def test_admin_can_update_complaint_and_export(self):
        with self.app.app_context():
            user = User.query.filter_by(email="citizen@example.com").first()
            department = Department.query.filter_by(name="Roads & Transport").first()
            department_id = department.id
            complaint = Complaint(tracking_id="SPCR-TEST-1234", citizen_id=user.id,
                                  category="Road and Transportation", title="Pothole on road",
                                  description="A dangerous pothole needs repair immediately.",
                                  location="Oak Avenue", district="North")
            db.session.add(complaint)
            db.session.commit()
            complaint_id = complaint.id
        self.client.post("/admin/login", data={"email": "admin@example.com", "password": "AdminPass123"})
        for path in ("/admin/", "/admin/complaints", "/admin/users"):
            self.assertEqual(self.client.get(path).status_code, 200)
        response = self.client.post(f"/admin/complaints/{complaint_id}", data={
            "status": "In Progress", "remarks": "Crew dispatched.", "department_id": str(department_id),
        }, follow_redirects=True)
        self.assertIn(b"Crew dispatched", response.data)
        self.assertEqual(self.client.get("/admin/report.csv").status_code, 200)
        with self.app.app_context():
            updated = db.session.get(Complaint, complaint_id)
            self.assertEqual(updated.status, "In Progress")
            self.assertEqual(updated.department.name, "Roads & Transport")

    def test_sqlite_enforces_foreign_key_constraints(self):
        with self.app.app_context():
            self.assertEqual(db.session.execute(text("PRAGMA foreign_keys")).scalar(), 1)
            invalid = Complaint(
                tracking_id="SPCR-INVALID-0001", citizen_id=999999, category="Other Public Issues",
                title="Invalid relation", description="This record references a missing citizen.",
                location="Main Street", district="Central",
            )
            db.session.add(invalid)
            with self.assertRaises(IntegrityError):
                db.session.commit()
            db.session.rollback()

    def test_relative_upload_folder_resolves_from_project_root(self):
        relative_folder = os.path.relpath(os.path.join(self.temp.name, "relative_uploads"), os.getcwd())
        relative_app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "UPLOAD_FOLDER": relative_folder,
            "SECRET_KEY": "relative-upload-test-key",
        })
        expected = os.path.abspath(os.path.join(os.getcwd(), relative_folder))
        self.assertEqual(os.path.normcase(relative_app.config["UPLOAD_FOLDER"]), os.path.normcase(expected))
        with relative_app.app_context():
            db.session.remove()
            db.engine.dispose()

    def test_disabled_citizen_session_is_revoked(self):
        citizen_client = self.app.test_client()
        admin_client = self.app.test_client()
        citizen_client.post("/login", data={"email": "citizen@example.com", "password": "StrongPass123"})
        self.assertEqual(citizen_client.get("/dashboard").status_code, 200)
        admin_client.post("/admin/login", data={"email": "admin@example.com", "password": "AdminPass123"})
        with self.app.app_context():
            citizen_id = User.query.filter_by(email="citizen@example.com").one().id
        self.assertEqual(admin_client.post(f"/admin/users/{citizen_id}/toggle").status_code, 302)
        self.assertEqual(citizen_client.get("/dashboard").status_code, 302)

    def test_csv_export_escapes_spreadsheet_formulas(self):
        with self.app.app_context():
            user = User.query.filter_by(email="citizen@example.com").one()
            db.session.add(Complaint(
                tracking_id="SPCR-CSV-0001", citizen_id=user.id, category="Other Public Issues",
                title="  =1+1", description="A sufficiently detailed complaint description.",
                location="Main Street", district="Central",
            ))
            db.session.commit()
        self.client.post("/admin/login", data={"email": "admin@example.com", "password": "AdminPass123"})
        response = self.client.get("/admin/report.csv")
        rows = list(csv.reader(io.StringIO(response.get_data(as_text=True).lstrip("\ufeff"))))
        self.assertEqual(response.status_code, 200)
        self.assertIn("'  =1+1", [row[1] for row in rows])

    def test_csrf_is_required_for_state_changes(self):
        self.app.config["WTF_CSRF_ENABLED"] = True
        response = self.client.post("/register", data={
            "name": "Blocked Citizen", "email": "blocked@example.com", "password": "StrongPass123",
            "confirm_password": "StrongPass123",
        })
        self.assertEqual(response.status_code, 400)
        with self.app.app_context():
            self.assertIsNone(User.query.filter_by(email="blocked@example.com").first())

    def test_health_endpoint_reports_database_connectivity(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"status": "ok", "database": "ok"})
        with patch("app.main.db.session.execute", side_effect=OperationalError("SELECT 1", {}, Exception("offline"))):
            response = self.client.get("/health")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json, {"status": "degraded", "database": "unavailable"})

    def test_favicon_is_available_at_browser_default_path(self):
        response = self.client.get("/favicon.ico")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/svg+xml")
        response.close()

    def test_homepage_remains_available_when_database_queries_fail(self):
        query = Mock()
        query.count.side_effect = OperationalError("SELECT", {}, Exception("offline"))
        with patch("app.main.Complaint", Mock(query=query)):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Your voice can", response.data)
        self.assertIn(b"live information is temporarily unavailable", response.data)

    def test_app_starts_when_database_initialization_fails(self):
        config = {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + os.path.join(self.temp.name, "offline.db"),
            "UPLOAD_FOLDER": os.path.join(self.temp.name, "offline_uploads"),
            "SECRET_KEY": "offline-test-key",
        }
        with patch.object(db, "create_all", side_effect=OperationalError("CREATE TABLE", {}, Exception("offline"))):
            degraded_app = create_app(config)
        with degraded_app.test_client() as client:
            query = Mock()
            query.count.side_effect = OperationalError("SELECT", {}, Exception("offline"))
            with patch("app.main.Complaint", Mock(query=query)):
                response = client.get("/")
            health = client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"live information is temporarily unavailable", response.data)
        self.assertEqual(health.status_code, 503)
        with degraded_app.app_context():
            db.session.remove()
            db.engine.dispose()

    def test_environment_bootstraps_administrator(self):
        config = {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "UPLOAD_FOLDER": os.path.join(self.temp.name, "bootstrap_uploads"),
            "SECRET_KEY": "bootstrap-test-key",
        }
        with patch.dict(os.environ, {
            "ADMIN_EMAIL": "bootstrap@example.com",
            "ADMIN_PASSWORD": "BootstrapPass123",
            "ADMIN_NAME": "Bootstrap Admin",
        }):
            bootstrap_app = create_app(config)
        with bootstrap_app.app_context():
            admin = Admin.query.filter_by(email="bootstrap@example.com").first()
            self.assertIsNotNone(admin)
            self.assertTrue(admin.check_password("BootstrapPass123"))
        response = bootstrap_app.test_client().post("/admin/login", data={
            "email": "bootstrap@example.com", "password": "BootstrapPass123",
        })
        self.assertEqual(response.status_code, 302)
        with bootstrap_app.app_context():
            db.session.remove()
            db.engine.dispose()

    def test_valid_image_upload(self):
        self.client.post("/login", data={"email": "citizen@example.com", "password": "StrongPass123"})
        from PIL import Image
        image_bytes = io.BytesIO()
        Image.new("RGB", (4, 4), "blue").save(image_bytes, format="PNG")
        image_bytes.seek(0)
        response = self.client.post("/complaints/new", data={
            "category": "Public Safety", "title": "Damaged safety barrier", "description": "The safety barrier is broken near the crossing.",
            "location": "Central crossing", "district": "Central",
            "images": (image_bytes, "barrier.png"),
        }, content_type="multipart/form-data", follow_redirects=True)
        self.assertIn(b"SPCR-", response.data)

    def test_malformed_department_id_is_rejected_without_update(self):
        with self.app.app_context():
            citizen = User.query.filter_by(email="citizen@example.com").one()
            complaint = Complaint(
                tracking_id="SPCR-MALFORMED-1", citizen_id=citizen.id,
                category="Public Safety", title="Malformed department test",
                description="A complaint used to test malformed department input.",
                location="Central", district="Central",
            )
            db.session.add(complaint)
            db.session.commit()
            complaint_id = complaint.id
        self.client.post("/admin/login", data={"email": "admin@example.com", "password": "AdminPass123"})
        response = self.client.post(f"/admin/complaints/{complaint_id}", data={
            "status": "In Progress",
            "department_id": "9" * 5000,
            "remarks": "Should not be saved.",
        }, follow_redirects=True)
        self.assertIn(b"Choose a valid department", response.data)
        with self.app.app_context():
            unchanged = db.session.get(Complaint, complaint_id)
            self.assertEqual(unchanged.status, "Submitted")
            self.assertEqual(unchanged.department_id, None)

    def test_admin_update_database_failure_rolls_back_without_partial_change(self):
        with self.app.app_context():
            citizen = User.query.filter_by(email="citizen@example.com").one()
            complaint = Complaint(
                tracking_id="SPCR-DBFAIL-1", citizen_id=citizen.id,
                category="Public Safety", title="Admin database failure test",
                description="A complaint used to test admin update rollback behavior.",
                location="Central", district="Central",
            )
            db.session.add(complaint)
            db.session.commit()
            complaint_id = complaint.id
        self.client.post("/admin/login", data={"email": "admin@example.com", "password": "AdminPass123"})
        with patch("app.admin.db.session.commit", side_effect=SQLAlchemyError("offline")):
            response = self.client.post(f"/admin/complaints/{complaint_id}", data={
                "status": "Resolved",
                "department_id": "",
                "remarks": "This update should roll back.",
            }, follow_redirects=True)
        self.assertIn(b"temporarily unavailable", response.data)
        with self.app.app_context():
            unchanged = db.session.get(Complaint, complaint_id)
            self.assertEqual(unchanged.status, "Submitted")

    def test_image_save_failure_is_reported_without_database_writes(self):
        self.client.post("/login", data={"email": "citizen@example.com", "password": "StrongPass123"})
        from PIL import Image
        image_bytes = io.BytesIO()
        Image.new("RGB", (4, 4), "green").save(image_bytes, format="PNG")
        image_bytes.seek(0)
        with patch("werkzeug.datastructures.FileStorage.save", side_effect=OSError("disk full")):
            response = self.client.post("/complaints/new", data={
                "category": "Public Safety", "title": "Storage failure test",
                "description": "This complaint tests image storage failure handling.",
                "location": "Central crossing", "district": "Central",
                "images": (image_bytes, "barrier.png"),
            }, content_type="multipart/form-data", follow_redirects=True)
        self.assertIn(b"photo could not be saved", response.data)
        with self.app.app_context():
            self.assertEqual(Complaint.query.count(), 0)

    def test_persistent_session_secret_is_reused(self):
        probe = Flask("persistent-secret-test", instance_relative_config=True,
                      instance_path=os.path.join(self.temp.name, "secret-instance"))
        first = _get_persistent_secret_key(probe)
        second = _get_persistent_secret_key(probe)
        self.assertGreaterEqual(len(first), 32)
        self.assertEqual(first, second)

    def test_templates_include_cdn_fallbacks_and_chart_message(self):
        register = self.client.get("/register")
        self.assertIn(b"cdnjs.cloudflare.com/ajax/libs/bootstrap", register.data)
        home = self.client.get("/")
        self.assertIn(b"cdnjs.cloudflare.com/ajax/libs/font-awesome", home.data)
        self.client.post("/login", data={"email": "citizen@example.com", "password": "StrongPass123"})
        complaint_form = self.client.get("/complaints/new")
        self.assertIn(b"cdnjs.cloudflare.com/ajax/libs/leaflet", complaint_form.data)


if __name__ == "__main__":
    unittest.main()

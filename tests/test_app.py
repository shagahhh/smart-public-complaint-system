import io
import os
import tempfile
import unittest
from unittest.mock import patch

from app import create_app, db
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

    def test_csrf_is_required_for_state_changes(self):
        self.app.config["WTF_CSRF_ENABLED"] = True
        response = self.client.post("/register", data={
            "name": "Blocked Citizen", "email": "blocked@example.com", "password": "StrongPass123",
            "confirm_password": "StrongPass123",
        })
        self.assertEqual(response.status_code, 400)
        with self.app.app_context():
            self.assertIsNone(User.query.filter_by(email="blocked@example.com").first())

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


if __name__ == "__main__":
    unittest.main()

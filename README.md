# CivicResolve — Public Complaint Resolution Portal

A responsive Flask application for citizens to report and track public issues and for authorized administrators to review, assign, and update complaints.

## Features

- Citizen registration, secure password hashing, session login, profile editing, and account restrictions.
- Complaint submission with categories, district/address, optional map coordinates, and up to four validated images.
- Privacy-aware tracking ID lookup and citizen-only complaint details with a status/remarks timeline.
- Separate administrator login/dashboard, search and filters, department assignment, status updates, citizen account management, charts, and CSV export.
- CSRF protection on forms, role checks, SQLAlchemy parameterized queries, secure upload names, image decoding checks, per-image/request size limits, and HTTP-only/SameSite session cookies.
- Production database configured for MySQL; SQLite is available for a quick local evaluation.

## Requirements

- Python 3.10+
- MySQL 8+ for a persistent shared deployment (or SQLite for local smoke testing)
- Internet access in the browser for Bootstrap, Font Awesome, Leaflet/OpenStreetMap map tiles, Google Fonts, and Chart.js CDN assets

## Install

From the project directory, create and activate a virtual environment:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env`. Set a long random `FLASK_SECRET_KEY`, the MySQL `DATABASE_URL`, and a strong `ADMIN_PASSWORD`. Create the database/user in MySQL with the required privileges, then run `database.sql` as a database administrator (or use an already-created database). Do not use the example MySQL password in a real environment.

For example:

```text
DATABASE_URL=mysql+pymysql://portal_user:your-password@127.0.0.1/public_complaints?charset=utf8mb4
FLASK_SECRET_KEY=<long-random-secret>
ADMIN_EMAIL=admin@your-organization.gov
ADMIN_PASSWORD=<strong-unique-password>
SESSION_COOKIE_SECURE=true
```

The application creates missing tables and seeds default departments at startup. When `ADMIN_EMAIL` and `ADMIN_PASSWORD` are set, it creates the initial administrator if one does not already exist. The bootstrap password must be at least 12 characters and include uppercase, lowercase, and numeric characters. Administrator login is at `/admin/login`; there is no public admin registration. In production, set `SESSION_COOKIE_SECURE=true` behind HTTPS.

The application is a server-rendered Flask site, not a separate frontend and REST API. `/health` returns JSON database connectivity status (`200` when available, `503` when unavailable). If database initialization or homepage statistics fail, Flask logs the error and keeps the landing page available with a service message; database-backed actions require the database to recover.

Set `FLASK_SECRET_KEY` to a long random value in `.env` for deployments. If it is omitted in a local SQLite run, the application creates and reuses a restricted `.flask_secret_key` file under `instance/`; keep `instance/` private and persistent. Restarting the server then preserves login sessions.

### Quick local run without MySQL

To evaluate locally without a MySQL server, set `DATABASE_URL=sqlite:///complaints.db` in `.env`, use a secret and admin credentials, and keep `SESSION_COOKIE_SECURE=false` for local HTTP.

```powershell
python run.py
```

Open `http://127.0.0.1:5000`. Create a citizen account from the home page. The first configured administrator signs in at `http://127.0.0.1:5000/admin/login`.

## Database

`database.sql` defines the MySQL schema for `users`, `admins`, `departments`, `complaints`, `complaint_updates`, and `uploaded_files`, with foreign keys, indexes, and delete behavior. SQLAlchemy uses the same model structure for SQLite testing. Complaint image files are stored under `instance/uploads` by default, not in the database; keep this directory persistent and private in deployment.

## Tests

```powershell
python -m unittest discover -s tests -v
```

Tests use an isolated temporary SQLite database and cover citizen registration/auth protection, complaint submission and tracking, administrator status updates and CSV reports, and image uploads.

## Deployment notes

- Run behind a production WSGI server (for example Gunicorn on Linux or Waitress on Windows), HTTPS, and a reverse proxy with request-size limits.
- Keep `.env`, uploaded files, and database backups private. Rotate initial admin credentials after setup.
- Configure MySQL backups and restrict DB network access to the application host.
- The location map uses OpenStreetMap tiles via Leaflet without an API key. Browser geolocation requires user consent and a secure context (HTTPS, or localhost). Map/address lookup is not used to invent an address: the citizen enters the address manually.
- External CDN assets and OpenStreetMap tile availability require internet access; the application does not claim the map is live if tile services are unreachable.

## Project layout

```text
app/
  __init__.py          Application factory, extensions, initial setup
  models.py            SQLAlchemy tables and relationships
  security.py          Citizen and administrator route guards
  auth.py              Registration and citizen/admin authentication
  citizen.py           Citizen dashboard, complaints, tracking and profile
  admin.py             Admin operations, account management and reports
  main.py              Public landing page
templates/             Responsive Jinja pages
static/css/            Blue-and-white responsive design
static/js/             Map, image preview, charts and interface behavior
tests/                 Isolated workflow tests
database.sql           MySQL schema
```

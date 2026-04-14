import os
from datetime import datetime, date
from functools import wraps

from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func


def normalize_database_url(url: str) -> str:
    if not url:
        return "sqlite:///license_server.db"
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    return url


app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "change-me")
app.config["SQLALCHEMY_DATABASE_URI"] = normalize_database_url(os.getenv("DATABASE_URL", "sqlite:///license_server.db"))
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)


class ClinicLicense(db.Model):
    __tablename__ = "clinic_licenses"

    id = db.Column(db.Integer, primary_key=True)
    clinic_code = db.Column(db.String(80), unique=True, nullable=False, index=True)
    clinic_name = db.Column(db.String(120), nullable=False)
    license_key = db.Column(db.String(128), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="active")
    expires_on = db.Column(db.Date, nullable=True)
    grace_days = db.Column(db.Integer, nullable=False, default=3)
    modules = db.Column(db.Text, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    last_synced_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "clinic_code": self.clinic_code,
            "clinic_name": self.clinic_name,
            "status": self.status,
            "expires_on": self.expires_on.isoformat() if self.expires_on else None,
            "grace_days": self.grace_days,
            "modules": [m.strip() for m in self.modules.split(",")] if self.modules else [],
            "notes": self.notes or "",
            "last_synced_at": self.last_synced_at.isoformat() if self.last_synced_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


VALID_STATUSES = {"active", "suspended", "expired"}


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        provided = request.headers.get("X-Admin-Key", "")
        expected = os.getenv("REMOTE_ADMIN_KEY", "change-this-admin-key")
        if not expected or provided != expected:
            return jsonify({"error": "Unauthorized"}), 401
        return fn(*args, **kwargs)

    return wrapper


def parse_date(value):
    if not value:
        return None
    return datetime.strptime(value, "%Y-%m-%d").date()


@app.get("/")
def root():
    return jsonify({
        "service": "Technoplus License Server",
        "status": "ok",
        "endpoints": [
            "/health",
            "/api/license/check",
            "/api/admin/clinics",
            "/api/admin/clinic",
        ],
    })


@app.get("/health")
def health():
    clinic_count = db.session.query(func.count(ClinicLicense.id)).scalar() or 0
    return jsonify({
        "status": "healthy",
        "database": "connected",
        "clinic_count": clinic_count,
        "utc_time": datetime.utcnow().isoformat() + "Z",
    })


@app.post("/api/license/check")
def check_license():
    payload = request.get_json(silent=True) or {}
    clinic_code = (payload.get("clinic_code") or "").strip()
    provided_key = request.headers.get("X-License-Key", "")

    if not clinic_code or not provided_key:
        return jsonify({"error": "clinic_code and X-License-Key are required"}), 400

    clinic = ClinicLicense.query.filter_by(clinic_code=clinic_code).first()
    if not clinic:
        return jsonify({"error": "Clinic not found"}), 404

    if clinic.license_key != provided_key:
        return jsonify({"error": "Invalid license key"}), 401

    clinic.last_synced_at = datetime.utcnow()
    db.session.commit()

    today = date.today()
    effective_status = clinic.status
    if clinic.expires_on and clinic.expires_on < today and effective_status == "active":
        effective_status = "expired"

    response = clinic.to_dict()
    response["status"] = effective_status
    response["message"] = f"License is {effective_status}."
    return jsonify(response)


@app.get("/api/admin/clinics")
@admin_required
def list_clinics():
    clinics = ClinicLicense.query.order_by(ClinicLicense.clinic_name.asc()).all()
    return jsonify([c.to_dict() for c in clinics])


@app.post("/api/admin/clinic")
@admin_required
def create_or_update_clinic():
    payload = request.get_json(silent=True) or {}
    clinic_code = (payload.get("clinic_code") or "").strip()
    clinic_name = (payload.get("clinic_name") or "").strip()
    license_key = (payload.get("license_key") or "").strip()
    status = (payload.get("status") or "active").strip().lower()
    expires_on = payload.get("expires_on")
    grace_days = int(payload.get("grace_days") or 3)
    modules = payload.get("modules") or []
    notes = payload.get("notes") or ""

    if not clinic_code or not clinic_name or not license_key:
        return jsonify({"error": "clinic_code, clinic_name, and license_key are required"}), 400
    if status not in VALID_STATUSES:
        return jsonify({"error": f"status must be one of {sorted(VALID_STATUSES)}"}), 400

    clinic = ClinicLicense.query.filter_by(clinic_code=clinic_code).first()
    if clinic is None:
        clinic = ClinicLicense(clinic_code=clinic_code)
        db.session.add(clinic)

    clinic.clinic_name = clinic_name
    clinic.license_key = license_key
    clinic.status = status
    clinic.expires_on = parse_date(expires_on) if expires_on else None
    clinic.grace_days = grace_days
    clinic.modules = ",".join(modules) if isinstance(modules, list) else str(modules)
    clinic.notes = notes

    db.session.commit()
    return jsonify({"message": "Clinic saved successfully", "clinic": clinic.to_dict()})


@app.post("/api/admin/lock")
@admin_required
def lock_or_unlock_clinic():
    payload = request.get_json(silent=True) or {}
    clinic_code = (payload.get("clinic_code") or "").strip()
    status = (payload.get("status") or "").strip().lower()
    expires_on = payload.get("expires_on")

    if not clinic_code or status not in VALID_STATUSES:
        return jsonify({"error": f"clinic_code and valid status {sorted(VALID_STATUSES)} are required"}), 400

    clinic = ClinicLicense.query.filter_by(clinic_code=clinic_code).first()
    if clinic is None:
        return jsonify({"error": "Clinic not found"}), 404

    clinic.status = status
    if expires_on:
        clinic.expires_on = parse_date(expires_on)
    db.session.commit()

    return jsonify({"message": f"Clinic {clinic_code} updated to {status}", "clinic": clinic.to_dict()})


@app.cli.command("seed-demo")
def seed_demo():
    db.create_all()
    if ClinicLicense.query.filter_by(clinic_code="CLINIC001").first() is None:
        db.session.add(
            ClinicLicense(
                clinic_code="CLINIC001",
                clinic_name="Demo Clinic",
                license_key="tech-remote-demo-key",
                status="active",
                expires_on=date(2026, 12, 31),
                grace_days=3,
                modules="patients,visits,billing,inventory,reports,lab,pharmacy",
                notes="Seeded demo clinic",
            )
        )
        db.session.commit()
        print("Demo clinic created.")
    else:
        print("Demo clinic already exists.")


with app.app_context():
    db.create_all()

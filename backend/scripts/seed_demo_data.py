"""
Seed the database with demo accounts.

Creates:
  - 1 clinician account
  - 10 patient test accounts (testuser01 .. testuser10) with NO profile and no sessions,
    so each one goes through the onboarding questionnaire on first login.

Usage:
    cd backend
    source venv/bin/activate
    python scripts/seed_demo_data.py

Credentials after seeding (password for all: demo1234):
  Clinician: clinician@demo.com
  Patients:  testuser01@demo.com .. testuser10@demo.com
"""

import os
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models.user import User
from app.models.patient_profile import PatientProfile  # noqa: F401  (registers mapper)
from app.models.session import RitualSession  # noqa: F401
from app.models.feedback import SessionFeedback  # noqa: F401
from app.models.adaptation_log import AdaptationLog  # noqa: F401
from app.services.auth_service import hash_password

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/asi_prototype")
engine = create_engine(DATABASE_URL)
Session = sessionmaker(bind=engine)
db = Session()

DEMO_PASSWORD = "demo1234"
N_TEST_PATIENTS = 10


def create_user(email: str, role: str) -> User:
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        print(f"  User {email} already exists — skipping")
        return existing
    user = User(id=str(uuid.uuid4()), email=email, password_hash=hash_password(DEMO_PASSWORD), role=role)
    db.add(user)
    db.flush()
    return user


print("Seeding demo accounts...")

clinician_user = create_user("clinician@demo.com", "clinician")
print(f"  Clinician: {clinician_user.email}")

patient_emails = [f"testuser{i:02d}@demo.com" for i in range(1, N_TEST_PATIENTS + 1)]
for email in patient_emails:
    create_user(email, "patient")
    print(f"  Patient: {email}")

db.commit()
print(f"\nDone! Password for all accounts: {DEMO_PASSWORD}")
print("  Clinician: clinician@demo.com")
print(f"  Patients:  {patient_emails[0]} .. {patient_emails[-1]} (no profile; complete onboarding)")

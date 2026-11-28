import os

os.environ.setdefault("JWT_SECRET_KEY", "otp-test-secret-" + "x" * 48)

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, get_db
from dependencies import get_current_user
from models.login_otp import CaretakerDemoOtpChallenge, LoginOtpChallenge
from models.care_space import CareSpace, CareSpaceMember
from models.user import User
from routers import auth as auth_router
from routers import care_space as care_space_router
from services.auth_service import hash_password


@pytest.fixture
def auth_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    test_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = test_session()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.include_router(auth_router.router)
    app.include_router(care_space_router.router)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, test_session
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.mark.parametrize(
    ("role", "email"),
    [
        ("doctor", "doctor@example.com"),
        ("caretaker", "caretaker@example.com"),
    ],
)
def test_privileged_login_requires_email_otp_and_issues_token(
    auth_client, monkeypatch, role, email
):
    client, test_session = auth_client
    delivered = []
    monkeypatch.setattr(auth_router, "is_smtp_configured", lambda: True)
    monkeypatch.setattr(
        auth_router,
        "send_login_otp_email",
        lambda recipient, otp, _expires: delivered.append((recipient, otp)),
    )

    with test_session() as db:
        db.add(User(
            id=f"{role}-1",
            email=email,
            password_hash=hash_password("valid-password"),
            role=role,
            is_active=True,
        ))
        db.commit()

    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "role": role},
    )
    assert login_response.status_code == 200, login_response.text
    login_data = login_response.json()["data"]
    assert login_data["mfa_required"] is True
    assert "access_token" not in login_data
    assert delivered[0][0] == email

    challenge_id = login_data["challenge_id"]
    otp = delivered[0][1]
    invalid_otp = f"{(int(otp) + 1) % 1_000_000:06d}"
    invalid_response = client.post(
        "/api/v1/auth/login/verify-otp",
        json={"challenge_id": challenge_id, "otp": invalid_otp},
    )
    assert invalid_response.status_code == 400

    verified_response = client.post(
        "/api/v1/auth/login/verify-otp",
        json={"challenge_id": challenge_id, "otp": otp},
    )
    assert verified_response.status_code == 200
    assert verified_response.json()["data"]["user"]["role"] == role
    assert verified_response.json()["data"]["access_token"]

    replay_response = client.post(
        "/api/v1/auth/login/verify-otp",
        json={"challenge_id": challenge_id, "otp": otp},
    )
    assert replay_response.status_code == 400


def test_privileged_login_requires_smtp_configuration(auth_client, monkeypatch):
    client, test_session = auth_client
    monkeypatch.setattr(auth_router, "is_smtp_configured", lambda: False)
    with test_session() as db:
        db.add(User(
            id="doctor-1",
            email="doctor@example.com",
            password_hash=hash_password("valid-password"),
            role="doctor",
            is_active=True,
        ))
        db.commit()

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "doctor@example.com", "role": "doctor"},
    )
    assert response.status_code == 503, response.text
    with test_session() as db:
        assert db.query(LoginOtpChallenge).count() == 0


def test_patient_login_still_requires_password(auth_client):
    client, test_session = auth_client
    with test_session() as db:
        db.add(User(
            id="patient-1",
            email="patient@example.com",
            password_hash=hash_password("valid-password"),
            role="patient",
            is_active=True,
        ))
        db.commit()

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "patient@example.com", "role": "patient"},
    )
    assert response.status_code == 401


def test_family_account_can_login_and_load_scoped_care_space(auth_client):
    client, test_session = auth_client
    with test_session() as db:
        db.add_all([
            User(
                id="patient-1",
                email="patient@example.com",
                password_hash=hash_password("patient-password"),
                role="patient",
                is_active=True,
            ),
            User(
                id="family-1",
                email="family@example.com",
                password_hash=hash_password("family-password"),
                role="patient",
                is_active=True,
            ),
        ])
        db.flush()
        db.add(CareSpace(
            id="care-space-1",
            name="Demo Family Circle",
            patient_id="patient-1",
        ))
        db.add(CareSpaceMember(
            id="family-member-1",
            care_space_id="care-space-1",
            user_id="family-1",
            role="family_member",
            relationship_label="Family Member",
            permissions_json="{}",
            is_active=True,
        ))
        db.commit()

    login_response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "family@example.com",
            "password": "family-password",
            "role": "patient",
        },
    )
    assert login_response.status_code == 200, login_response.text
    token = login_response.json()["data"]["access_token"]

    family_response = client.get(
        "/api/v1/care-space/family-view",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert family_response.status_code == 200, family_response.text
    family_data = family_response.json()["data"]
    assert family_data["my_role"] == "family_member"
    assert family_data["care_space_name"] == "Demo Family Circle"
    assert family_data["patient_name"] == "Family Member"


def test_caretaker_demo_otp_accepts_any_email_without_authentication(
    auth_client, monkeypatch
):
    client, test_session = auth_client
    delivered = []
    monkeypatch.setattr(auth_router.config, "ENVIRONMENT", "development")
    monkeypatch.setattr(auth_router.config, "CARETAKER_OTP_DEMO_ENABLED", True)
    monkeypatch.setattr(auth_router, "is_smtp_configured", lambda: True)
    monkeypatch.setattr(
        auth_router,
        "send_login_otp_email",
        lambda recipient, otp, _expires: delivered.append((recipient, otp)),
    )

    start_response = client.post(
        "/api/v1/auth/demo/caretaker/request-otp",
        json={"email": "recruiter@example.com"},
    )
    assert start_response.status_code == 200, start_response.text
    start_data = start_response.json()["data"]
    assert start_data["mfa_required"] is True
    assert delivered[0][0] == "recruiter@example.com"

    verify_response = client.post(
        "/api/v1/auth/demo/caretaker/verify-otp",
        json={
            "challenge_id": start_data["challenge_id"],
            "otp": delivered[0][1],
        },
    )
    assert verify_response.status_code == 200
    assert verify_response.json()["data"] == {
        "demo_only": True,
        "email": "recruiter@example.com",
        "role": "caretaker",
    }
    assert "access_token" not in verify_response.json()["data"]

    with test_session() as db:
        assert db.query(User).count() == 0
        assert db.query(CaretakerDemoOtpChallenge).count() == 1


def test_caretaker_demo_otp_is_disabled_outside_explicit_local_flag(
    auth_client, monkeypatch
):
    client, _ = auth_client
    monkeypatch.setattr(auth_router.config, "ENVIRONMENT", "production")
    monkeypatch.setattr(auth_router.config, "CARETAKER_OTP_DEMO_ENABLED", True)
    response = client.post(
        "/api/v1/auth/demo/caretaker/request-otp",
        json={"email": "recruiter@example.com"},
    )
    assert response.status_code == 404


def test_authenticated_dependency_returns_resolved_user(auth_client):
    _, test_session = auth_client
    with test_session() as db:
        user = User(
            id="caretaker-1",
            email="caretaker@example.com",
            password_hash=hash_password("valid-password"),
            role="caretaker",
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        assert get_current_user(user) is user

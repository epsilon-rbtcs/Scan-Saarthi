"""
Authentication Router
"""

import logging
import hashlib
import hmac
import secrets
import smtplib
import time
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import func
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from database import get_db
from models.user import User, PatientProfile, DoctorProfile
from models.login_otp import CaretakerDemoOtpChallenge, LoginOtpChallenge
from schemas.auth import (
    CaretakerDemoOtpRequest,
    UserRegisterRequest,
    UserLoginRequest,
    LoginOtpVerifyRequest,
    PasswordResetRequest,
)
from services.auth_service import hash_password, verify_password, create_access_token
from services.email_service import is_smtp_configured, send_login_otp_email
from dependencies import get_current_user, get_current_user_optional
import config

logger = logging.getLogger("scansaarthi.router.auth")
router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


def _api_response(success: bool, message: str, data=None, status_code: int = 200):
    return JSONResponse(
        status_code=status_code,
        content={"success": success, "message": message, "data": data}
    )


def _hash_login_otp(challenge_id: str, otp: str) -> str:
    return hmac.new(
        config.JWT_SECRET_KEY.encode("utf-8"),
        f"{challenge_id}:{otp}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _authenticated_login_response(user: User, db: Session) -> JSONResponse:
    token = create_access_token({
        "sub": user.id,
        "email": user.email,
        "role": user.role,
        "name": user.full_name or user.email
    })
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()

    resp = JSONResponse(
        status_code=200,
        content={
            "success": True,
            "message": "Login successful.",
            "data": {
                "access_token": token,
                "refresh_token": "",
                "token_type": "bearer",
                "expires_in": config.JWT_EXPIRATION_SECONDS,
                "mfa_required": False,
                "user": {
                    "id": user.id,
                    "email": user.email,
                    "role": user.role,
                    "full_name": user.full_name,
                    "phone": user.phone,
                }
            }
        }
    )
    resp.set_cookie(
        key=config.SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=config.JWT_EXPIRATION_SECONDS,
        path="/"
    )
    return resp


@router.post("/register")
async def register(req: UserRegisterRequest, db: Session = Depends(get_db)):
    """Register a new patient account via public self-registration.

    Doctor and Caretaker accounts must be provisioned by an administrator.
    Any attempt to self-assign a privileged role is silently normalised to 'patient'.
    """
    email_clean = req.email.strip().lower()
    existing = db.query(User).filter(User.email == email_clean).first()
    if existing:
        return _api_response(False, "An account with this email already exists.", status_code=409)

    # Public registration is restricted to patient role only.
    # Silently reject privileged role self-assignment.
    role_clean = "patient"

    pw_hash = hash_password(req.password)
    user = User(
        email=email_clean,
        password_hash=pw_hash,
        role=role_clean,
        full_name=req.full_name or email_clean.split("@")[0].title(),
        phone=req.phone or "",
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    db.flush()

    # Create patient profile
    pat_prof = PatientProfile(
        user_id=user.id,
        patient_code=f"DX-{user.id[:4].upper()}",
        dob="01 Jan 1960",
        emergency_contact=req.phone or "+1 (555) 010-0000"
    )
    db.add(pat_prof)

    db.commit()
    db.refresh(user)

    logger.info("Registered new patient: %s", user.email)
    return _api_response(True, "Account created successfully.", data={
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "full_name": user.full_name,
        "phone": user.phone,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "is_verified": user.is_verified,
        "is_active": user.is_active,
    })


@router.post("/login")
async def login(req: UserLoginRequest, db: Session = Depends(get_db)):
    """Authenticate doctors and caretakers with email OTP; patients use passwords."""
    email_clean = req.email.strip().lower()
    user = db.query(User).filter(User.email == email_clean, User.is_active == True).first()

    if not user:
        return _api_response(False, "Invalid email or account role.", status_code=401)

    role = (user.role or "").strip().lower()
    if req.role and req.role.strip().lower() != role:
        return _api_response(False, "Invalid email or account role.", status_code=401)

    if role in {"doctor", "caretaker"}:
        if not is_smtp_configured():
            logger.error("SMTP login OTP settings are incomplete.")
            return _api_response(
                False,
                "Email verification is not configured. Contact the administrator.",
                status_code=503,
            )

        now = time.time()
        latest = (
            db.query(LoginOtpChallenge)
            .filter(LoginOtpChallenge.user_id == user.id)
            .order_by(LoginOtpChallenge.created_at.desc())
            .first()
        )
        if (
            latest
            and latest.consumed_at is None
            and latest.expires_at > now
            and now - latest.created_at < config.LOGIN_OTP_RESEND_COOLDOWN_SECONDS
        ):
            return _api_response(
                False,
                "A verification code was sent recently. Please wait before requesting another.",
                status_code=429,
            )

        db.query(LoginOtpChallenge).filter(
            LoginOtpChallenge.user_id == user.id
        ).delete(synchronize_session=False)
        challenge_id = str(uuid.uuid4())
        otp = f"{secrets.randbelow(1_000_000):06d}"
        challenge = LoginOtpChallenge(
            id=challenge_id,
            user_id=user.id,
            otp_hash=_hash_login_otp(challenge_id, otp),
            created_at=now,
            expires_at=now + config.LOGIN_OTP_TTL_SECONDS,
            attempts=0,
        )
        db.add(challenge)
        db.commit()

        try:
            await run_in_threadpool(
                send_login_otp_email,
                user.email,
                otp,
                config.LOGIN_OTP_TTL_SECONDS,
            )
        except (OSError, RuntimeError, ValueError, smtplib.SMTPException):
            db.delete(challenge)
            db.commit()
            logger.exception("Failed to deliver login OTP for user_id=%s", user.id)
            return _api_response(
                False,
                "Could not send the verification email. Check SMTP settings and try again.",
                status_code=502,
            )

        return _api_response(
            True,
            "A verification code was sent to your email.",
            data={
                "mfa_required": True,
                "challenge_id": challenge_id,
                "expires_in": config.LOGIN_OTP_TTL_SECONDS,
            },
        )

    if not req.password or not verify_password(req.password, user.password_hash):
        return _api_response(False, "Invalid email or password.", status_code=401)

    return _authenticated_login_response(user, db)


@router.post("/login/verify-otp")
async def verify_login_otp(req: LoginOtpVerifyRequest, db: Session = Depends(get_db)):
    """Verify a single-use email OTP and issue the login token."""
    if not req.otp.isdigit():
        return _api_response(False, "Invalid or expired verification code.", status_code=400)

    challenge = (
        db.query(LoginOtpChallenge)
        .filter(LoginOtpChallenge.id == req.challenge_id)
        .first()
    )
    now = time.time()
    if (
        not challenge
        or challenge.consumed_at is not None
        or challenge.expires_at <= now
    ):
        return _api_response(False, "Invalid or expired verification code.", status_code=400)

    if challenge.attempts >= config.LOGIN_OTP_MAX_ATTEMPTS:
        challenge.consumed_at = now
        db.commit()
        return _api_response(False, "Too many attempts. Sign in again to request a new code.", status_code=429)

    challenge.attempts += 1
    expected_hash = _hash_login_otp(challenge.id, req.otp)
    if not hmac.compare_digest(challenge.otp_hash, expected_hash):
        if challenge.attempts >= config.LOGIN_OTP_MAX_ATTEMPTS:
            challenge.consumed_at = now
        db.commit()
        return _api_response(False, "Invalid or expired verification code.", status_code=400)

    user = db.query(User).filter(
        User.id == challenge.user_id,
        User.is_active == True,
        func.lower(User.role).in_(["doctor", "caretaker"]),
    ).first()
    if not user:
        challenge.consumed_at = now
        db.commit()
        return _api_response(False, "Invalid or expired verification code.", status_code=400)

    challenge.consumed_at = now
    return _authenticated_login_response(user, db)


@router.post("/demo/caretaker/request-otp")
async def request_caretaker_demo_otp(req: CaretakerDemoOtpRequest, db: Session = Depends(get_db)):
    """Send an OTP for the local UI-only caretaker showcase."""
    if not config.CARETAKER_OTP_DEMO_ENABLED or config.ENVIRONMENT != "development":
        return _api_response(False, "Caretaker demo sign-in is disabled.", status_code=404)
    if not is_smtp_configured():
        return _api_response(
            False,
            "Email verification is not configured. Contact the administrator.",
            status_code=503,
        )

    email = str(req.email).strip().lower()
    now = time.time()
    latest = (
        db.query(CaretakerDemoOtpChallenge)
        .filter(CaretakerDemoOtpChallenge.email == email)
        .order_by(CaretakerDemoOtpChallenge.created_at.desc())
        .first()
    )
    if (
        latest
        and latest.consumed_at is None
        and latest.expires_at > now
        and now - latest.created_at < config.LOGIN_OTP_RESEND_COOLDOWN_SECONDS
    ):
        return _api_response(
            False,
            "A verification code was sent recently. Please wait before requesting another.",
            status_code=429,
        )

    db.query(CaretakerDemoOtpChallenge).filter(
        CaretakerDemoOtpChallenge.email == email
    ).delete(synchronize_session=False)
    challenge_id = str(uuid.uuid4())
    otp = f"{secrets.randbelow(1_000_000):06d}"
    challenge = CaretakerDemoOtpChallenge(
        id=challenge_id,
        email=email,
        otp_hash=_hash_login_otp(challenge_id, otp),
        created_at=now,
        expires_at=now + config.LOGIN_OTP_TTL_SECONDS,
        attempts=0,
    )
    db.add(challenge)
    db.commit()

    try:
        await run_in_threadpool(
            send_login_otp_email,
            email,
            otp,
            config.LOGIN_OTP_TTL_SECONDS,
        )
    except (OSError, RuntimeError, ValueError, smtplib.SMTPException):
        db.delete(challenge)
        db.commit()
        logger.exception("Failed to deliver caretaker demo OTP.")
        return _api_response(
            False,
            "Could not send the verification email. Check SMTP settings and try again.",
            status_code=502,
        )

    return _api_response(
        True,
        "A verification code was sent to your email.",
        data={
            "mfa_required": True,
            "challenge_id": challenge_id,
            "expires_in": config.LOGIN_OTP_TTL_SECONDS,
        },
    )


@router.post("/demo/caretaker/verify-otp")
async def verify_caretaker_demo_otp(req: LoginOtpVerifyRequest, db: Session = Depends(get_db)):
    """Verify a local showcase OTP without creating a user or issuing a token."""
    if not config.CARETAKER_OTP_DEMO_ENABLED or config.ENVIRONMENT != "development":
        return _api_response(False, "Caretaker demo sign-in is disabled.", status_code=404)
    if not req.otp.isdigit():
        return _api_response(False, "Invalid or expired verification code.", status_code=400)

    challenge = (
        db.query(CaretakerDemoOtpChallenge)
        .filter(CaretakerDemoOtpChallenge.id == req.challenge_id)
        .first()
    )
    now = time.time()
    if (
        not challenge
        or challenge.consumed_at is not None
        or challenge.expires_at <= now
    ):
        return _api_response(False, "Invalid or expired verification code.", status_code=400)

    if challenge.attempts >= config.LOGIN_OTP_MAX_ATTEMPTS:
        challenge.consumed_at = now
        db.commit()
        return _api_response(False, "Too many attempts. Request a new code.", status_code=429)

    challenge.attempts += 1
    expected_hash = _hash_login_otp(challenge.id, req.otp)
    if not hmac.compare_digest(challenge.otp_hash, expected_hash):
        if challenge.attempts >= config.LOGIN_OTP_MAX_ATTEMPTS:
            challenge.consumed_at = now
        db.commit()
        return _api_response(False, "Invalid or expired verification code.", status_code=400)

    challenge.consumed_at = now
    db.commit()
    return _api_response(
        True,
        "Demo OTP verified successfully.",
        data={"demo_only": True, "email": challenge.email, "role": "caretaker"},
    )


@router.get("/me")
async def get_me(user: User = Depends(get_current_user)):
    """Return currently authenticated user profile."""
    pat_code = None
    if user.patient_profile:
        pat_code = user.patient_profile.patient_code

    return _api_response(True, "OK", data={
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "full_name": user.full_name or user.email.split("@")[0].title(),
        "phone": user.phone,
        "is_verified": user.is_verified,
        "is_active": user.is_active,
        "patient_code": pat_code,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    })


@router.post("/logout")
async def logout():
    """Clear session cookies."""
    resp = JSONResponse(status_code=200, content={"success": True, "message": "Logged out.", "data": None})
    resp.delete_cookie(config.SESSION_COOKIE_NAME, path="/")
    resp.delete_cookie("scansaarthi_session", path="/")
    return resp


@router.post("/reset-password")
async def reset_password(req: PasswordResetRequest, db: Session = Depends(get_db)):
    """Reset account password."""
    email_clean = req.email.strip().lower()
    user = db.query(User).filter(User.email == email_clean).first()
    if not user:
        return _api_response(False, "Account not found.", status_code=404)

    user.password_hash = hash_password(req.new_password)
    db.commit()
    return _api_response(True, "Password reset successfully. You may now log in.")

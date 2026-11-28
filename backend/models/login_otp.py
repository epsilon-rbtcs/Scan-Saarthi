"""
Single-use login OTP challenges.
"""

import uuid
from sqlalchemy import Column, Float, ForeignKey, Integer, String
from database import Base


class LoginOtpChallenge(Base):
    __tablename__ = "login_otp_challenges"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    otp_hash = Column(String(64), nullable=False)
    created_at = Column(Float, nullable=False)
    expires_at = Column(Float, nullable=False)
    attempts = Column(Integer, default=0, nullable=False)
    consumed_at = Column(Float, nullable=True)


class CaretakerDemoOtpChallenge(Base):
    __tablename__ = "caretaker_demo_otp_challenges"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email = Column(String(320), index=True, nullable=False)
    otp_hash = Column(String(64), nullable=False)
    created_at = Column(Float, nullable=False)
    expires_at = Column(Float, nullable=False)
    attempts = Column(Integer, default=0, nullable=False)
    consumed_at = Column(Float, nullable=True)

from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, Boolean, Float
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from datetime import datetime, timezone
from app.db.database import Base
import uuid

class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=lambda: uuid.uuid4().hex, index=True)
    full_name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    is_verified = Column(Boolean, default=False)
    last_login = Column(DateTime(timezone=True), nullable=True)
    email_notifications = Column(Boolean, default=True)
    automated_reminders = Column(Boolean, default=True)
    reset_token_version = Column(Integer, default=0)
    stripe_customer_id = Column(String, unique=True, index=True, nullable=True)
    subscription_plan = Column(String, default="free")
    subscription_end_date = Column(DateTime(timezone=True), nullable=True)
    billing_cycle = Column(String, default="month")
    total_uploads = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    documents = relationship("Document", back_populates="owner")
    templates = relationship("Template", back_populates="owner", cascade="all, delete-orphan")

class Document(Base):
    __tablename__ = "documents"

    id = Column(String, primary_key=True, default=lambda: uuid.uuid4().hex, index=True)
    owner_id = Column(String, ForeignKey("users.id"))
    
    title = Column(String, nullable=False)
    file_url = Column(String, nullable=False)
    signed_file_url = Column(String, nullable=True)
    
    signer_email = Column(String, nullable=True)
    email_sent_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String, default="pending")
    secure_token = Column(String, unique=True, index=True, nullable=False)
    is_viewed = Column(Boolean, default=False)
    reminder_sent = Column(Boolean, default=False)
    is_deleted = Column(Boolean, default=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    signed_at = Column(DateTime, nullable=True)

    signature_page = Column(Integer, nullable=True)
    signature_x = Column(Float, nullable=True)
    signature_y = Column(Float, nullable=True)

    owner = relationship("User", back_populates="documents")

class Template(Base):
    __tablename__ = "templates"

    id = Column(String, primary_key=True, default=lambda: uuid.uuid4().hex, index=True)
    title = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    owner_id = Column(String, ForeignKey("users.id"))

    signature_page = Column(Integer, nullable=True)
    signature_x = Column(Float, nullable=True)
    signature_y = Column(Float, nullable=True)

    owner = relationship("User", back_populates="templates")

class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.id"))
    
    action = Column(String, nullable=False)  # π.χ. "LOGIN", "UPLOAD_DOCUMENT", "SEND_EMAIL"
    details = Column(String, nullable=True)  # π.χ. "Uploaded contract.pdf" ή "Sent to client@email.com"
    ip_address = Column(String, nullable=True) # Η IP του πελάτη
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User")
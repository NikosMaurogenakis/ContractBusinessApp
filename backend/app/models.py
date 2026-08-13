from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, Boolean
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
from app.database import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    is_verified = Column(Boolean, default=False)
    last_login = Column(DateTime(timezone=True), nullable=True)
    email_notifications = Column(Boolean, default=True)
    reset_token_version = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.now(timezone.utc))

    documents = relationship("Document", back_populates="owner")

class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    title = Column(String, nullable=False)
    file_url = Column(String, nullable=False)           # Το αρχικό PDF
    signed_file_url = Column(String, nullable=True)     # Το υπογεγραμμένο PDF (μετά την υπογραφή)
    
    signer_email = Column(String, nullable=True)        # Το email του πελάτη που πρέπει να υπογράψει
    status = Column(String, default="pending")          # 'pending' ή 'signed'
    secure_token = Column(String, unique=True, index=True, nullable=False) # Μοναδικό token στο URL
    is_viewed = Column(Boolean, default=False)
    
    created_at = Column(DateTime, default=datetime.now(timezone.utc))
    signed_at = Column(DateTime, nullable=True)         # Ημερομηνία & ώρα υπογραφής

    owner = relationship("User", back_populates="documents")
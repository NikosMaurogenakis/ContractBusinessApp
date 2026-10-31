from sqlalchemy import (Column, Integer, String, ForeignKey, DateTime, Boolean, Float, Date, Index, Text, event)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from datetime import datetime, timezone
from app.db.database import Base
import uuid
from app.functions import normalize_text

class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=lambda: uuid.uuid4().hex, index=True)
    full_name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    is_verified = Column(Boolean, default=False)
    last_login = Column(DateTime(timezone=True), nullable=True)
    email_notifications = Column(Boolean, default=True)
    agreement_signed_notifications = Column(Boolean, default=True)
    agreement_declined_notifications = Column(Boolean, default=True)
    agreement_opened_notifications = Column(Boolean, default=False)
    payment_received_notifications = Column(Boolean, default=True, nullable=False)
    automated_reminders = Column(Boolean, default=True)
    allow_recipient_decline = Column(Boolean, default=True)
    reminder_days = Column(Integer, default=3)
    company_name = Column(String, nullable=True)
    company_logo_url = Column(String, nullable=True)
    reset_token_version = Column(Integer, default=0)
    session_version = Column(Integer, default=0, nullable=False)
    stripe_customer_id = Column(String, unique=True, index=True, nullable=True)
    stripe_connect_account_id = Column(String, unique=True, index=True, nullable=True)
    subscription_plan = Column(String, default="free")
    subscription_end_date = Column(DateTime(timezone=True), nullable=True)
    billing_cycle = Column(String, default="month")
    total_uploads = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    documents = relationship("Document", back_populates="owner")
    templates = relationship("Template", back_populates="owner", cascade="all, delete-orphan")



class AccountSecurityEvent(Base):
    __tablename__ = "account_security_events"

    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = Column(String(40), nullable=False)
    details = Column(String(255), nullable=False)
    ip_address = Column(String(64), nullable=True)
    device_label = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (Index("ix_security_event_user_date", "user_id", "created_at"),)

class AdminAuditEvent(Base):
    __tablename__ = "admin_audit_events"

    id = Column(Integer, primary_key=True)
    admin_user_id = Column(String, nullable=False)
    event_type = Column(String(48), nullable=False)
    details = Column(String(255), nullable=False)
    ip_address = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ix_admin_audit_events_created", "created_at"),)
    
class KnownLoginDevice(Base):
    __tablename__ = "known_login_devices"

    id = Column(Integer, primary_key=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    device_hash = Column(String(64), nullable=False)
    device_label = Column(String(100), nullable=False)
    last_seen_at = Column(DateTime(timezone=True), nullable=False)
    __table_args__ = (Index("ux_known_device_user_hash", "user_id", "device_hash", unique=True),)

class Document(Base):
    __tablename__ = "documents"

    id = Column(String, primary_key=True, default=lambda: uuid.uuid4().hex, index=True)
    owner_id = Column(String, ForeignKey("users.id"))
    
    title = Column(String, nullable=False)
    file_url = Column(String, nullable=False)
    signed_file_url = Column(String, nullable=True)
    
    signer_email = Column(String, nullable=True)
    title_search = Column(Text, nullable=False, default="")
    signer_email_search = Column(Text, nullable=False, default="")
    email_sent_at = Column(DateTime(timezone=True), nullable=True)
    expires_on = Column(Date, nullable=True)
    status = Column(String, default="pending")
    secure_token = Column(String, unique=True, index=True, nullable=False)
    is_viewed = Column(Boolean, default=False)
    reminder_sent = Column(Boolean, default=False)
    signers = relationship("DocumentSigner", back_populates="document", cascade="all, delete-orphan")
    is_deleted = Column(Boolean, default=False)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    signed_at = Column(DateTime, nullable=True)

    signature_fields = relationship("DocumentSignatureField", back_populates="document", cascade="all, delete-orphan")
    recipient_fields = relationship("DocumentRecipientField", back_populates="document", cascade="all, delete-orphan")
    recipient_field_values = relationship("DocumentRecipientFieldValue", back_populates="document", cascade="all, delete-orphan")
    pdf_fields = relationship("DocumentPdfField", back_populates="document", cascade="all, delete-orphan")
    activities = relationship("DocumentActivity", back_populates="document", cascade="all, delete-orphan")
    payment = relationship("DocumentPayment", back_populates="document", uselist=False, cascade="all, delete-orphan")
    
    owner = relationship("User", back_populates="documents")

Index("ix_documents_owner_active_created", Document.owner_id, Document.created_at.desc(), Document.id.desc(), postgresql_where=(Document.is_deleted == False))

# Only pending, eligible reminders are scanned by the reminder worker.
Index(
    "ix_documents_pending_reminder_sent_at",
    Document.email_sent_at,
    postgresql_where=(
        (Document.status == "pending")
        & (Document.reminder_sent == False)
        & (Document.is_deleted == False)
        & (Document.email_sent_at.isnot(None))
        & (Document.signer_email.isnot(None))
    ),
)

Index(
    "ix_documents_deleted_at_cleanup",
    Document.deleted_at,
    postgresql_where=(Document.is_deleted == True),
)

class DocumentPayment(Base):
    __tablename__ = "document_payments"

    id = Column(
        String,
        primary_key=True,
        default=lambda: uuid.uuid4().hex,
        index=True
    )

    document_id = Column(
        String,
        ForeignKey(
            "documents.id",
            ondelete="CASCADE"
        ),
        unique=True,
        nullable=False,
        index=True
    )

    amount_cents = Column(
        Integer,
        nullable=False
    )

    currency = Column(
        String(3),
        nullable=False,
        default="eur"
    )

    description = Column(
        String(200),
        nullable=True
    )

    status = Column(
        String(32),
        nullable=False,
        default="unpaid"
    )

    stripe_connected_account_id = Column(
        String,
        nullable=False
    )

    stripe_checkout_session_id = Column(
        String,
        unique=True,
        nullable=True
    )

    stripe_payment_intent_id = Column(
        String,
        unique=True,
        nullable=True
    )

    paid_at = Column(
        DateTime(timezone=True),
        nullable=True
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    document = relationship(
        "Document",
        back_populates="payment"
    )
    
class DocumentSigner(Base):
    __tablename__ = "document_signers"

    id = Column(String, primary_key=True, default=lambda: uuid.uuid4().hex, index=True)
    document_id = Column(String, ForeignKey("documents.id"), nullable=False)
    email = Column(String, nullable=False)
    name = Column(String, nullable=True)
    status = Column(String, default="pending")
    signed_at = Column(DateTime(timezone=True), nullable=True)
    order_index = Column(Integer, default=0)
    invited_at = Column(DateTime(timezone=True), nullable=True)
    reminder_sent = Column(Boolean, default=False)

    document = relationship("Document", back_populates="signers")

Index("ix_document_signers_document_id", DocumentSigner.document_id)
Index(
    "ix_document_signers_pending_reminder_invited_at",
    DocumentSigner.invited_at,
    postgresql_where=(
        (DocumentSigner.status == "pending")
        & (DocumentSigner.reminder_sent == False)
        & (DocumentSigner.invited_at.isnot(None))
    ),
)

class DocumentActivity(Base):
    __tablename__ = "document_activities"

    id = Column(Integer,primary_key=True,index=True)
    document_id = Column(String,ForeignKey("documents.id"),nullable=False,index=True)
    event_type = Column(String,nullable=False)
    actor_email = Column(String,nullable=True)
    details = Column(String(500),nullable=True)
    created_at = Column(DateTime(timezone=True),server_default=func.now(),nullable=False)
    document = relationship("Document",back_populates="activities")

Index("ix_document_activities_document_created", DocumentActivity.document_id, DocumentActivity.created_at.desc(), DocumentActivity.id.desc())

class Template(Base):
    __tablename__ = "templates"

    id = Column(String, primary_key=True, default=lambda: uuid.uuid4().hex, index=True)
    title = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    owner_id = Column(String, ForeignKey("users.id"))

    signature_fields = relationship("TemplateSignatureField", back_populates="template", cascade="all, delete-orphan")
    recipient_fields = relationship("TemplateRecipientField", back_populates="template", cascade="all, delete-orphan")
    pdf_fields = relationship("TemplatePdfField", back_populates="template", cascade="all, delete-orphan")

    owner = relationship("User", back_populates="templates")

Index("ix_templates_owner_created", Template.owner_id, Template.created_at.desc())

class PendingFileDeletion(Base):
    __tablename__ = "pending_file_deletions"

    id = Column(Integer, primary_key=True)
    file_path = Column(String(1024), nullable=False)
    attempts = Column(Integer, default=0, nullable=False)
    last_attempt_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class PendingStripeCustomerDeletion(Base):
    __tablename__ = "pending_stripe_customer_deletions"

    id = Column(Integer, primary_key=True)
    stripe_customer_id = Column(String(255), unique=True, nullable=False, index=True)
    attempts = Column(Integer, default=0, nullable=False)
    last_attempt_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class PrivacyRequest(Base):
    __tablename__ = "privacy_requests"

    id = Column(String(32), primary_key=True, default=lambda: uuid.uuid4().hex)
    email = Column(String(320), nullable=False, index=True)
    request_type = Column(String(32), nullable=False)
    details = Column(Text, nullable=False)
    status = Column(String(32), nullable=False, default="pending_verification")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    due_at = Column(DateTime(timezone=True), nullable=False, index=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    responded_at = Column(DateTime(timezone=True), nullable=True)

class SupportCase(Base):
    __tablename__ = "support_cases"

    id = Column(String(32), primary_key=True, default=lambda: uuid.uuid4().hex)
    email = Column(String(320), nullable=False, index=True)
    message = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="open")
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    
class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.id"))
    
    action = Column(String, nullable=False)  # π.χ. "LOGIN", "UPLOAD_DOCUMENT", "SEND_EMAIL"
    details = Column(String, nullable=True)  # π.χ. "Uploaded contract.pdf" ή "Sent to client@email.com"
    ip_address = Column(String, nullable=True) # Η IP του πελάτη
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User")

class OutboundEmailEvent(Base):
    __tablename__ = "outbound_email_events"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(String,ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    document_id = Column(String,ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    recipient_hash = Column(String(64), nullable=False)
    email_type = Column(String(32), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        Index(
            "ix_outbound_email_user_created",
            "user_id",
            "created_at"
        ),
        Index(
            "ix_outbound_email_user_recipient_created",
            "user_id",
            "recipient_hash",
            "created_at"
        ),
        Index(
            "ix_outbound_email_document_recipient_type_created",
            "document_id",
            "recipient_hash",
            "email_type",
            "created_at"
        ),
    )

class AccountCreationEvent(Base):
    __tablename__ = "account_creation_events"

    id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    user_id = Column(
        String,
        ForeignKey(
            "users.id",
            ondelete="CASCADE"
        ),
        nullable=False
    )

    operation_type = Column(
        String(32),
        nullable=False
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    __table_args__ = (
        Index(
            "ix_account_creation_user_created",
            "user_id",
            "created_at"
        ),
    )

class AuthSecurityEvent(Base):
    __tablename__ = "auth_security_events"

    id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    subject_hash = Column(
        String(64),
        nullable=False
    )

    event_type = Column(
        String(40),
        nullable=False
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    __table_args__ = (
        Index(
            "ix_auth_security_subject_type_created",
            "subject_hash",
            "event_type",
            "created_at"
        ),
        Index(
            "ix_auth_security_type_created",
            "event_type",
            "created_at"
        ),
    )
    
class TemplateSignatureField(Base):
    __tablename__ = "template_signature_fields"

    id = Column(Integer, primary_key=True, index=True)
    template_id = Column(String, ForeignKey("templates.id"), nullable=False)
    page = Column(Integer, nullable=False)
    x = Column(Float, nullable=False)
    y = Column(Float, nullable=False)

    template = relationship("Template", back_populates="signature_fields")

Index("ix_template_signature_fields_template", TemplateSignatureField.template_id)

class DocumentSignatureField(Base):
    __tablename__ = "document_signature_fields"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(String, ForeignKey("documents.id"), nullable=False)
    signer_id = Column(String, ForeignKey("document_signers.id"), nullable=True)
    page = Column(Integer, nullable=False)
    x = Column(Float, nullable=False)
    y = Column(Float, nullable=False)

    document = relationship("Document", back_populates="signature_fields")

Index("ix_document_signature_fields_document_id", DocumentSignatureField.document_id)

class DocumentRecipientField(Base):
    __tablename__ = "document_recipient_fields"

    id = Column(Integer, primary_key=True, index=True)

    document_id = Column(
        String,
        ForeignKey("documents.id"),
        nullable=False
    )

    signer_id = Column(
        String,
        ForeignKey("document_signers.id"),
        nullable=True
    )

    label = Column(String(80), nullable=False)

    field_type = Column(String(20), nullable=False)
    # text, number, date, checkbox

    required = Column(Boolean, default=True)

    order_index = Column(Integer, default=0)

    document = relationship(
        "Document",
        back_populates="recipient_fields"
    )

Index("ix_document_recipient_fields_document_id", DocumentRecipientField.document_id)

class DocumentRecipientFieldValue(Base):
    __tablename__ = "document_recipient_field_values"

    id = Column(Integer, primary_key=True, index=True)

    document_id = Column(
        String,
        ForeignKey("documents.id"),
        nullable=False
    )

    field_id = Column(
        Integer,
        ForeignKey("document_recipient_fields.id"),
        nullable=False
    )

    signer_id = Column(
        String,
        ForeignKey("document_signers.id"),
        nullable=True
    )

    value = Column(String(500), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    document = relationship(
        "Document",
        back_populates="recipient_field_values"
    )
    
Index("ix_document_recipient_values_document_id", DocumentRecipientFieldValue.document_id)

class TemplateRecipientField(Base):
    __tablename__ = "template_recipient_fields"

    id = Column(Integer, primary_key=True, index=True)

    template_id = Column(
        String,
        ForeignKey("templates.id"),
        nullable=False
    )

    label = Column(String(80), nullable=False)

    field_type = Column(String(20), nullable=False)

    required = Column(Boolean, default=True)

    order_index = Column(Integer, default=0)

    template = relationship(
        "Template",
        back_populates="recipient_fields"
    )

Index("ix_template_recipient_fields_template_id", TemplateRecipientField.template_id)

class DocumentPdfField(Base):
    __tablename__ = "document_pdf_fields"

    id = Column(Integer, primary_key=True, index=True)

    document_id = Column(
        String,
        ForeignKey("documents.id"),
        nullable=False
    )

    signer_id = Column(
        String,
        ForeignKey("document_signers.id"),
        nullable=True
    )

    # initials ή recipient
    field_type = Column(String(20), nullable=False)

    # Χρησιμοποιείται μόνο όταν field_type == "recipient"
    recipient_field_id = Column(
        Integer,
        ForeignKey("document_recipient_fields.id"),
        nullable=True
    )

    page = Column(Integer, nullable=False)
    x = Column(Float, nullable=False)
    y = Column(Float, nullable=False)

    document = relationship(
        "Document",
        back_populates="pdf_fields"
    )

    recipient_field = relationship(
        "DocumentRecipientField"
    )

Index("ix_document_pdf_fields_document_id", DocumentPdfField.document_id)

class TemplatePdfField(Base):
    __tablename__ = "template_pdf_fields"

    id = Column(Integer, primary_key=True, index=True)

    template_id = Column(
        String,
        ForeignKey("templates.id"),
        nullable=False
    )

    field_type = Column(String(20), nullable=False)

    recipient_field_id = Column(
        Integer,
        ForeignKey("template_recipient_fields.id"),
        nullable=True
    )

    page = Column(Integer, nullable=False)
    x = Column(Float, nullable=False)
    y = Column(Float, nullable=False)

    template = relationship(
        "Template",
        back_populates="pdf_fields"
    )

    recipient_field = relationship(
        "TemplateRecipientField"
    )
    
Index("ix_template_pdf_fields_template_id", TemplatePdfField.template_id)

@event.listens_for(Document, "before_insert")
@event.listens_for(Document, "before_update")
def populate_document_search(_mapper, _connection, document):
    document.title_search = normalize_text(document.title)
    document.signer_email_search = normalize_text(
        document.signer_email
    )
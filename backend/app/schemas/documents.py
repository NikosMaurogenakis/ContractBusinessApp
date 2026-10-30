from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import List, Optional, Any, Literal
from datetime import date
from math import isfinite

class AssignSignerRequest(BaseModel):
    signer_email: EmailStr

class VerifyAccessRequest(BaseModel):
    email: EmailStr

class UseTemplateRequest(BaseModel):
    signer_email: Optional[EmailStr] = None

class RenameDocumentRequest(BaseModel):
    new_title: str = Field(..., min_length=1, max_length=255)

    @field_validator('new_title')
    @classmethod
    def title_cannot_be_blank(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('Document title cannot be blank')
        return value

class SetDocumentExpirationRequest(BaseModel):
    expires_on: Optional[date] = None

class RecipientFieldValueItem(BaseModel):
    field_id: int
    value: Any

class SignDocumentRequest(BaseModel):
    signature_data: List[Any]
    signer_name: str = Field(..., min_length=2, max_length=100)
    signer_email: EmailStr
    electronic_signature_consent: Literal[True]
    signer_timestamp: Optional[str] = None
    recipient_field_values: List[RecipientFieldValueItem] = Field(
        default_factory=list,
        max_length=20
    )

    @field_validator('signature_data')
    @classmethod
    def signature_must_not_be_empty(cls, v):
        # Reject empty/invalid paths: the renderer otherwise creates a blank PNG.
        # Bound the request size to avoid excessive CPU/memory on PDF stamping.
        if not v or len(v) > 100:
            raise ValueError('Invalid signature strokes')

        points_total = 0
        has_stroke = False
        for path in v:
            if not isinstance(path, list) or len(path) > 2000:
                raise ValueError('Invalid signature stroke')
            points_total += len(path)
            if points_total > 10000:
                raise ValueError('Signature is too large')
            if len(path) >= 2:
                has_stroke = True
            for point in path:
                if not isinstance(point, dict):
                    raise ValueError('Invalid signature point')
                try:
                    x, y = float(point['x']), float(point['y'])
                except (KeyError, ValueError, TypeError, OverflowError):
                    raise ValueError('Invalid signature coordinates')
                if not (isfinite(x) and isfinite(y) and 0 <= x <= 1 and 0 <= y <= 1):
                    raise ValueError('Signature coordinates must be normalized')

        if not has_stroke:
            raise ValueError('Signature must contain at least one stroke')
        return v

    @field_validator('signer_name')
    @classmethod
    def name_must_not_be_blank(cls, v):
        if not v.strip():
            raise ValueError('Name cannot be blank')
        return v.strip()

    @field_validator('signer_name')
    @classmethod
    def name_must_look_like_a_name(cls, v):
        v = v.strip()

        if not v:
            raise ValueError('Name cannot be blank')

        if not all(
            char.isalpha() or
            char.isspace() or
            char in "'-"
            for char in v
        ):
            raise ValueError('Name must contain only letters')

        return v

    @field_validator('signer_email')
    @classmethod
    def email_must_be_ascii(cls, v):
        if not str(v).isascii():
            raise ValueError('Email must contain only standard English characters')
        return v

class SignatureFieldItem(BaseModel):
    page: int
    x: float
    y: float
    signer_id: Optional[str] = None

class SetSignaturePositionsRequest(BaseModel):
    positions: List[SignatureFieldItem] = Field(..., max_length=100)

class RecipientFieldItem(BaseModel):
    id: Optional[int] = None

    label: str = Field(..., min_length=1, max_length=80)
    field_type: Literal["text", "number", "date", "checkbox"]
    required: bool = True
    signer_id: Optional[str] = None

    @field_validator("label")
    @classmethod
    def clean_label(cls, v):
        value = v.strip()

        if not value:
            raise ValueError("Field label cannot be empty")

        return value

class SetRecipientFieldsRequest(BaseModel):
    fields: List[RecipientFieldItem] = Field(
        default_factory=list,
        max_length=20
    )

class PdfFieldItem(BaseModel):
    page: int
    x: float
    y: float

    field_type: Literal["initials", "recipient"]

    recipient_field_id: Optional[int] = None
    recipient_field_label: Optional[str] = None
    signer_id: Optional[str] = None

class SetPdfFieldsRequest(BaseModel):
    fields: List[PdfFieldItem] = Field(
        default_factory=list,
        max_length=100
    )

class SignerInput(BaseModel):
    email: EmailStr
    name: Optional[str] = Field(default=None, max_length=100)

class AddSignersRequest(BaseModel):
    signers: List[SignerInput] = Field(..., min_length=1, max_length=10)

    @field_validator('signers')
    @classmethod
    def must_not_be_empty(cls, v):
        if len(v) == 0:
            raise ValueError('At least one signer is required')
        emails_seen = set()
        for s in v:
            e = s.email.lower()
            if e in emails_seen:
                raise ValueError('Duplicate signer email in request')
            emails_seen.add(e)
        return v
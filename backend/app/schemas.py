from pydantic import BaseModel, EmailStr, Field
from typing import Optional

class UserCreate(BaseModel):
    full_name: str
    email: EmailStr
    password: str
    recaptcha_token: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class UserResponse(BaseModel):
    id: int
    full_name: str = Field(..., min_length=2, max_length=20)
    email: EmailStr

    class Config:
        from_attributes = True

class ForgotPasswordRequest(BaseModel):
    email: EmailStr

class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str

class ResendVerificationRequest(BaseModel):
    email: EmailStr

class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=20)

class SettingsUpdate(BaseModel):
    email_notifications: bool = None
    automated_reminders: bool = None

class PasswordUpdateRequest(BaseModel):
    current_password: str
    new_password: str

class AssignSignerRequest(BaseModel):
    signer_email: EmailStr

class VerifyAccessRequest(BaseModel):
    email: EmailStr

class UseTemplateRequest(BaseModel):
    signer_email: Optional[EmailStr] = None

class RenameDocumentRequest(BaseModel):
    new_title: str

class SignDocumentRequest(BaseModel):
    signature_data: list
    signer_name: Optional[str] = None
    signer_email: Optional[str] = None
    signer_timestamp: Optional[str] = None

class SupportTicket(BaseModel):
    email: str
    doc_link: str = None
    message: str

class CheckoutRequest(BaseModel):
    interval: str
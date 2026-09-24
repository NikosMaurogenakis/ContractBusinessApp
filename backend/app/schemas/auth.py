from pydantic import BaseModel, EmailStr, Field, field_validator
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
    email_notifications: Optional[bool] = None
    agreement_signed_notifications: Optional[bool] = None
    agreement_declined_notifications: Optional[bool] = None
    agreement_opened_notifications: Optional[bool] = None
    automated_reminders: Optional[bool] = None
    allow_recipient_decline: Optional[bool] = None
    reminder_days: Optional[int] = None
    company_name: Optional[str] = None
    company_logo_url: Optional[str] = None

    @field_validator('reminder_days')
    @classmethod
    def days_must_be_valid(cls, v):
        if v is not None and not (1 <= v <= 30):
            raise ValueError('Reminder days must be between 1 and 30')
        return v

class PasswordUpdateRequest(BaseModel):
    current_password: str
    new_password: str
from pydantic import BaseModel, EmailStr, Field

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
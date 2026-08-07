from pydantic import BaseModel, EmailStr, Field

# Αυτό περιμένουμε να μας στείλει το frontend
class UserCreate(BaseModel):
    full_name: str
    email: EmailStr
    password: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

# Αυτό θα επιστρέφουμε πίσω (ΧΩΡΙΣ ΤΟ PASSWORD!)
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

# Για την αλλαγή ονόματος
class ProfileUpdateRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=20)

# Για την αλλαγή κωδικού
class PasswordUpdateRequest(BaseModel):
    current_password: str
    new_password: str
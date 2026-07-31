from pydantic import BaseModel, EmailStr, Field

# Αυτό περιμένουμε να μας στείλει το frontend
class UserCreate(BaseModel):
    full_name: str
    email: EmailStr
    password: str

# Αυτό θα επιστρέφουμε πίσω (ΧΩΡΙΣ ΤΟ PASSWORD!)
class UserResponse(BaseModel):
    id: int
    full_name: str = Field(..., max_length=50)
    email: EmailStr

    class Config:
        from_attributes = True
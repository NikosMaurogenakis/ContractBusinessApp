from pydantic import BaseModel, EmailStr

# Αυτό περιμένουμε να μας στείλει το frontend
class UserCreate(BaseModel):
    full_name: str
    email: EmailStr
    password: str

# Αυτό θα επιστρέφουμε πίσω (ΧΩΡΙΣ ΤΟ PASSWORD!)
class UserResponse(BaseModel):
    id: int
    full_name: str
    email: EmailStr

    class Config:
        from_attributes = True
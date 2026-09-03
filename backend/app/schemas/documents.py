from pydantic import BaseModel, EmailStr
from typing import Optional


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

class SetSignaturePositionRequest(BaseModel):
    page: int
    x: float
    y: float
from pydantic import BaseModel, EmailStr, Field
from typing import Literal

class SupportTicket(BaseModel):
    email: EmailStr
    doc_link: str | None = Field(default=None, max_length=1000)
    message: str = Field(..., min_length=1, max_length=5000)
    privacy_request_type: Literal[
        "access", "portability", "rectification",
        "erasure", "restriction", "objection"
    ] | None = None

from pydantic import BaseModel

class SupportTicket(BaseModel):
    email: str
    doc_link: str = None
    message: str
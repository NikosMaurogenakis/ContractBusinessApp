from pydantic import BaseModel

class CheckoutRequest(BaseModel):
    interval: str
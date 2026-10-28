"""Run with: cd backend && python -m pytest tests/test_support_schema.py -q"""

import pytest
from pydantic import ValidationError

from app.schemas.support import SupportTicket


def test_valid_support_ticket():
    ticket = SupportTicket(email="test@example.com", message="Need help", doc_link="https://example.com/doc")
    assert ticket.email == "test@example.com"
    assert ticket.message == "Need help"


@pytest.mark.parametrize("payload", [
    {"email": "not-an-email", "message": "Need help"},
    {"email": "test@example.com", "message": ""},
    {"email": "test@example.com", "message": "x" * 5001},
    {"email": "test@example.com", "message": "Hello", "doc_link": "x" * 1001},
])
def test_invalid_support_payload_rejected(payload):
    with pytest.raises(ValidationError):
        SupportTicket(**payload)

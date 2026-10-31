
from app.services.support_email import print_support_email_preview

def test_support_email(capsys, monkeypatch):
    monkeypatch.setenv("FASTSIGN_ENV", "development")
    print_support_email_preview(
        to="admin@example.com",
        reply_to="customer@example.com",
        ticket_id="123",
        message="I need help with my document."
    )
    output = capsys.readouterr().out
    assert "To: admin@example.com" in output
    assert "Reply-To: customer@example.com" in output
    assert "Ticket ID: 123" in output
    assert "I need help with my document." in output

def test_no_customer_message_in_production(capsys, monkeypatch):
    monkeypatch.setenv("FASTSIGN_ENV", "production")
    print_support_email_preview(
        to="admin@example.com",
        reply_to="customer@example.com",
        ticket_id="123",
        message="Private customer information"
    )
    assert capsys.readouterr().out == ""

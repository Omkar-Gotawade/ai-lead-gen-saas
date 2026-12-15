from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.models.email_provider import ProviderType
from app.services import email_sender
from app.services.email_sender import (
    ProviderOutcome,
    ProviderSendError,
)


def _smtp_settings():
    return SimpleNamespace(
        provider_type=ProviderType.SMTP,
        smtp_password_encrypted="encrypted",
        smtp_host="smtp.example.test",
        smtp_port=587,
        smtp_username="sender@example.test",
        use_ssl=False,
        use_tls=False,
        from_name="Sender",
        from_email="sender@example.test",
    )


def _sendgrid_settings():
    return SimpleNamespace(
        provider_type=ProviderType.SENDGRID,
        sendgrid_api_key_encrypted="encrypted",
        from_name="Sender",
        from_email="sender@example.test",
    )


def test_smtp_success_is_provider_acceptance(monkeypatch):
    server = Mock()
    server.sendmail.return_value = {}
    monkeypatch.setattr(email_sender, "decrypt_value", lambda _: "decrypted")
    monkeypatch.setattr(email_sender.smtplib, "SMTP", lambda *_args, **_kwargs: server)

    result = email_sender.send_smtp_email(
        _smtp_settings(),
        "recipient@example.test",
        "Subject",
        "Body",
    )

    assert result.outcome == ProviderOutcome.ACCEPTED
    server.sendmail.assert_called_once()


def test_smtp_recipient_refusal_is_definite_rejection(monkeypatch):
    server = Mock()
    server.sendmail.return_value = {
        "recipient@example.test": (550, b"mailbox unavailable")
    }
    monkeypatch.setattr(email_sender, "decrypt_value", lambda _: "decrypted")
    monkeypatch.setattr(email_sender.smtplib, "SMTP", lambda *_args, **_kwargs: server)

    with pytest.raises(ProviderSendError) as error:
        email_sender.send_smtp_email(
            _smtp_settings(),
            "recipient@example.test",
            "Subject",
            "Body",
        )

    assert error.value.outcome == ProviderOutcome.DEFINITE_REJECTION
    assert not error.value.retryable


def test_smtp_temporary_recipient_refusal_is_retryable_definite_rejection(
    monkeypatch,
):
    server = Mock()
    server.sendmail.side_effect = email_sender.smtplib.SMTPRecipientsRefused(
        {"recipient@example.test": (451, b"temporary failure")}
    )
    monkeypatch.setattr(email_sender, "decrypt_value", lambda _: "decrypted")
    monkeypatch.setattr(email_sender.smtplib, "SMTP", lambda *_args, **_kwargs: server)

    with pytest.raises(ProviderSendError) as error:
        email_sender.send_smtp_email(
            _smtp_settings(),
            "recipient@example.test",
            "Subject",
            "Body",
        )

    assert error.value.outcome == ProviderOutcome.DEFINITE_REJECTION
    assert error.value.retryable


def test_sendgrid_202_is_provider_acceptance(monkeypatch):
    response = SimpleNamespace(
        status_code=202,
        headers={"X-Message-Id": "sg-request-123"},
    )
    client = Mock()
    client.send.return_value = response
    monkeypatch.setattr(email_sender, "decrypt_value", lambda _: "decrypted")
    monkeypatch.setattr(email_sender, "SendGridAPIClient", lambda _: client)

    result = email_sender.send_sendgrid_email(
        _sendgrid_settings(),
        "recipient@example.test",
        "Subject",
        "Body",
    )

    assert result.outcome == ProviderOutcome.ACCEPTED
    assert result.provider_request_id == "sg-request-123"


def test_sendgrid_400_is_definite_rejection(monkeypatch):
    client = Mock()
    client.send.return_value = SimpleNamespace(status_code=400, headers={})
    monkeypatch.setattr(email_sender, "decrypt_value", lambda _: "decrypted")
    monkeypatch.setattr(email_sender, "SendGridAPIClient", lambda _: client)

    with pytest.raises(ProviderSendError) as error:
        email_sender.send_sendgrid_email(
            _sendgrid_settings(),
            "recipient@example.test",
            "Subject",
            "Body",
        )

    assert error.value.outcome == ProviderOutcome.DEFINITE_REJECTION
    assert not error.value.retryable


def test_sendgrid_timeout_is_ambiguous(monkeypatch):
    client = Mock()
    client.send.side_effect = TimeoutError("read timed out")
    monkeypatch.setattr(email_sender, "decrypt_value", lambda _: "decrypted")
    monkeypatch.setattr(email_sender, "SendGridAPIClient", lambda _: client)

    with pytest.raises(ProviderSendError) as error:
        email_sender.send_sendgrid_email(
            _sendgrid_settings(),
            "recipient@example.test",
            "Subject",
            "Body",
        )

    assert error.value.outcome == ProviderOutcome.AMBIGUOUS
    assert not error.value.retryable


def test_credential_decryption_failure_is_pre_request(monkeypatch):
    sendgrid_client = Mock()
    monkeypatch.setattr(
        email_sender,
        "decrypt_value",
        Mock(side_effect=ValueError("invalid encrypted value")),
    )
    monkeypatch.setattr(
        email_sender,
        "SendGridAPIClient",
        Mock(return_value=sendgrid_client),
    )

    with pytest.raises(ProviderSendError) as error:
        email_sender.send_sendgrid_email(
            _sendgrid_settings(),
            "recipient@example.test",
            "Subject",
            "Body",
        )

    assert error.value.outcome == ProviderOutcome.PRE_REQUEST_FAILURE
    sendgrid_client.send.assert_not_called()

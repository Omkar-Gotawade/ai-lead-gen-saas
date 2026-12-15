"""Phase C5 alpha readiness and hardening verification tests."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.models.email_provider import EmailProviderSettings, ProviderType
from app.services.email_sender import send_smtp_email
from main import app


def test_health_and_readiness_endpoints():
    client = TestClient(app)
    live = client.get("/health")
    assert live.status_code == 200
    assert live.json() == {"status": "healthy"}

    mock_db = MagicMock()
    mock_redis = MagicMock()
    mock_redis.ping.return_value = True

    with patch("main.SessionLocal", return_value=mock_db), patch(
        "main.RedisService.get_client", return_value=mock_redis
    ):
        ready = client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json() == {
            "status": "ready",
            "checks": {"database": "ok", "redis": "ok"},
        }
        mock_db.close.assert_called_once()

    # Degraded when Redis is unavailable (no secrets exposed)
    with patch("main.SessionLocal", return_value=MagicMock()), patch(
        "main.RedisService.get_client", return_value=None
    ):
        degraded = client.get("/health/ready")
        assert degraded.status_code == 503
        assert degraded.json() == {
            "status": "degraded",
            "checks": {"database": "ok", "redis": "unavailable"},
        }


def test_smtp_sender_sets_explicit_socket_timeout():
    settings = SimpleNamespace(
        provider_type=ProviderType.SMTP,
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_username="mailer@example.com",
        smtp_password_encrypted="enc",
        use_tls=True,
        use_ssl=False,
        from_email="mailer@example.com",
        from_name="Prosario",
    )
    mock_server = MagicMock()
    mock_server.sendmail.return_value = {}

    with patch("app.services.email_sender.decrypt_value", return_value="secret-pass"), patch(
        "app.services.email_sender.smtplib.SMTP", return_value=mock_server
    ) as smtp_cls:
        result = send_smtp_email(settings, "lead@example.com", "Hello", "Body")
        assert result.rfc_message_id
        smtp_cls.assert_called_once_with("smtp.example.com", 587, timeout=30)
        mock_server.starttls.assert_called_once()
        mock_server.login.assert_called_once_with("mailer@example.com", "secret-pass")
        mock_server.quit.assert_called_once()

"""Email sending service for SMTP and SendGrid.

Threading support: pass in_reply_to and references to attach follow-up emails
to the correct conversation thread in Gmail / Outlook.  When both are None
the email is sent as a fresh message (existing behaviour, fully backward-compat).
"""
import smtplib
import logging
from email import utils as email_utils
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dataclasses import dataclass
from enum import Enum
from typing import Dict, Optional

from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail, Header

from app.models.email_provider import EmailProviderSettings, ProviderType
from app.services.crypto_service import decrypt_value


logger = logging.getLogger(__name__)


class ProviderOutcome(str, Enum):
    ACCEPTED = "accepted"
    DEFINITE_REJECTION = "definite_rejection"
    PRE_REQUEST_FAILURE = "pre_request_failure"
    AMBIGUOUS = "ambiguous"


class ProviderSendError(Exception):
    def __init__(
        self,
        outcome: ProviderOutcome,
        message: str,
        *,
        retryable: bool = False,
    ):
        super().__init__(message)
        self.outcome = outcome
        self.retryable = retryable


@dataclass(frozen=True)
class EmailSendResult:
    rfc_message_id: str
    provider_request_id: Optional[str] = None
    outcome: ProviderOutcome = ProviderOutcome.ACCEPTED


def _make_message_id(from_email: str) -> str:
    """Generate an RFC-compliant Message-ID using the sender's domain."""
    domain = from_email.split("@")[-1] if "@" in from_email else "mail.local"
    return email_utils.make_msgid(domain=domain)


def _thread_subject(subject: str, is_reply: bool) -> str:
    """Prefix subject with 'Re: ' when this is a threaded follow-up."""
    if not is_reply:
        return subject
    if subject.lower().startswith("re:"):
        return subject  # already prefixed
    return f"Re: {subject}"


def send_smtp_email(
    settings: EmailProviderSettings,
    to_email: str,
    subject: str,
    body: str,
    in_reply_to: Optional[str] = None,
    references: Optional[str] = None,
) -> EmailSendResult:
    """
    Send email via SMTP and return its RFC Message-ID.

    Args:
        settings:     Email provider settings
        to_email:     Recipient email
        subject:      Email subject
        body:         Email body (plain text)
        in_reply_to:  Message-ID of the original email (threading)
        references:   References header value — same as in_reply_to for single-anchor threading

    Returns:
        The RFC Message-ID string of the email that was sent.

    Raises:
        Exception: If email sending fails
    """
    try:
        password = decrypt_value(settings.smtp_password_encrypted)
    except Exception as exc:
        raise ProviderSendError(
            ProviderOutcome.PRE_REQUEST_FAILURE,
            "Could not decrypt SMTP credentials",
        ) from exc

    is_reply = bool(in_reply_to)

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = _thread_subject(subject, is_reply)
        msg["From"] = f"{settings.from_name} <{settings.from_email}>"
        msg["To"] = to_email
        outgoing_message_id = _make_message_id(settings.from_email)
        msg["Message-ID"] = outgoing_message_id
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
        if references:
            msg["References"] = references
        elif in_reply_to:
            msg["References"] = in_reply_to
        msg.attach(MIMEText(body, "plain"))
        message_data = msg.as_string()
    except Exception as exc:
        raise ProviderSendError(
            ProviderOutcome.PRE_REQUEST_FAILURE,
            "Could not construct SMTP message",
        ) from exc

    server = None
    request_submitted = False
    try:
        if settings.use_ssl:
            server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=30)
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30)
            if settings.use_tls:
                server.starttls()

        server.login(settings.smtp_username, password)
        request_submitted = True
        refused = server.sendmail(settings.from_email, [to_email], message_data)
        if refused:
            retryable = all(
                isinstance(response, tuple)
                and len(response) > 0
                and 400 <= response[0] < 500
                for response in refused.values()
            )
            raise ProviderSendError(
                ProviderOutcome.DEFINITE_REJECTION,
                f"SMTP explicitly refused recipient: {refused}",
                retryable=retryable,
            )
    except ProviderSendError:
        raise
    except smtplib.SMTPRecipientsRefused as exc:
        retryable = all(
            isinstance(response, tuple)
            and len(response) > 0
            and 400 <= response[0] < 500
            for response in exc.recipients.values()
        )
        raise ProviderSendError(
            ProviderOutcome.DEFINITE_REJECTION,
            f"SMTP explicitly refused recipient: {exc.recipients}",
            retryable=retryable,
        ) from exc
    except smtplib.SMTPResponseException as exc:
        status_code = exc.smtp_code
        retryable = 400 <= status_code < 500
        outcome = (
            ProviderOutcome.DEFINITE_REJECTION
            if request_submitted
            else ProviderOutcome.PRE_REQUEST_FAILURE
        )
        raise ProviderSendError(
            outcome,
            f"SMTP rejected the operation with status {status_code}",
            retryable=retryable,
        ) from exc
    except (TimeoutError, ConnectionError, OSError, smtplib.SMTPServerDisconnected) as exc:
        outcome = (
            ProviderOutcome.AMBIGUOUS
            if request_submitted
            else ProviderOutcome.PRE_REQUEST_FAILURE
        )
        raise ProviderSendError(
            outcome,
            f"SMTP transport failed: {exc}",
            retryable=outcome == ProviderOutcome.PRE_REQUEST_FAILURE,
        ) from exc
    except smtplib.SMTPException as exc:
        outcome = (
            ProviderOutcome.AMBIGUOUS
            if request_submitted
            else ProviderOutcome.PRE_REQUEST_FAILURE
        )
        raise ProviderSendError(
            outcome,
            f"SMTP operation failed: {exc}",
        ) from exc
    except Exception as exc:
        outcome = (
            ProviderOutcome.AMBIGUOUS
            if request_submitted
            else ProviderOutcome.PRE_REQUEST_FAILURE
        )
        raise ProviderSendError(
            outcome,
            f"SMTP operation failed: {exc}",
        ) from exc
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                logger.warning("SMTP connection cleanup failed", exc_info=True)

    return EmailSendResult(rfc_message_id=outgoing_message_id)


def send_sendgrid_email(
    settings: EmailProviderSettings,
    to_email: str,
    subject: str,
    body: str,
    in_reply_to: Optional[str] = None,
    references: Optional[str] = None,
    custom_args: Optional[Dict[str, str]] = None,
) -> EmailSendResult:
    """
    Send email via SendGrid and return separate RFC and SendGrid identifiers.

    Threading is applied via SendGrid custom headers (In-Reply-To / References).
    The RFC Message-ID is injected for threading. SendGrid's X-Message-Id
    response header is retained separately as a provider request identifier.

    Args:
        settings:     Email provider settings
        to_email:     Recipient email
        subject:      Email subject
        body:         Email body (plain text)
        in_reply_to:  Message-ID of the original email (threading)
        references:   References header value

    Returns:
        Separate RFC and SendGrid request identifiers.

    Raises:
        Exception: If email sending fails
    """
    try:
        api_key = decrypt_value(settings.sendgrid_api_key_encrypted)
    except Exception as exc:
        raise ProviderSendError(
            ProviderOutcome.PRE_REQUEST_FAILURE,
            "Could not decrypt SendGrid credentials",
        ) from exc

    is_reply = bool(in_reply_to)

    try:
        message = Mail(
            from_email=(settings.from_email, settings.from_name),
            to_emails=to_email,
            subject=_thread_subject(subject, is_reply),
            plain_text_content=body,
        )
        outgoing_message_id = _make_message_id(settings.from_email)
        message.header = Header("Message-ID", outgoing_message_id)
        for key, value in (custom_args or {}).items():
            message.add_custom_arg({key: value})
        if in_reply_to:
            message.add_header(Header("In-Reply-To", in_reply_to))
        refs = references or in_reply_to
        if refs:
            message.add_header(Header("References", refs))
    except Exception as exc:
        raise ProviderSendError(
            ProviderOutcome.PRE_REQUEST_FAILURE,
            "Could not construct SendGrid message",
        ) from exc

    try:
        sg = SendGridAPIClient(api_key)
    except Exception as exc:
        raise ProviderSendError(
            ProviderOutcome.PRE_REQUEST_FAILURE,
            f"Could not initialize SendGrid client: {exc}",
        ) from exc

    try:
        response = sg.send(message)
    except Exception as exc:
        if isinstance(exc, ProviderSendError):
            raise
        response = getattr(exc, "response", None)
        status_code = (
            getattr(response, "status_code", None)
            or getattr(exc, "status_code", None)
            or getattr(exc, "code", None)
        )
        if isinstance(status_code, int) and 400 <= status_code < 500 and status_code != 408:
            raise ProviderSendError(
                ProviderOutcome.DEFINITE_REJECTION,
                f"SendGrid rejected the request with status {status_code}",
                retryable=status_code == 429,
            ) from exc
        if isinstance(status_code, int) and 300 <= status_code < 400:
            raise ProviderSendError(
                ProviderOutcome.DEFINITE_REJECTION,
                f"SendGrid did not accept the request (status {status_code})",
            ) from exc
        raise ProviderSendError(
            ProviderOutcome.AMBIGUOUS,
            f"SendGrid transport outcome is unknown: {exc}",
        ) from exc

    status_code = response.status_code
    if 200 <= status_code < 300:
        provider_request_id = response.headers.get("X-Message-Id")
    elif 400 <= status_code < 500 and status_code != 408:
        raise ProviderSendError(
            ProviderOutcome.DEFINITE_REJECTION,
            f"SendGrid rejected the request with status {status_code}",
            retryable=status_code == 429,
        )
    elif 300 <= status_code < 400:
        raise ProviderSendError(
            ProviderOutcome.DEFINITE_REJECTION,
            f"SendGrid did not accept the request (status {status_code})",
        )
    else:
        raise ProviderSendError(
            ProviderOutcome.AMBIGUOUS,
            f"SendGrid returned status {status_code}; acceptance is unknown",
        )

    return EmailSendResult(
        rfc_message_id=outgoing_message_id,
        provider_request_id=provider_request_id,
    )


def send_email(
    provider_settings: EmailProviderSettings,
    to_email: str,
    subject: str,
    body: str,
    in_reply_to: Optional[str] = None,
    references: Optional[str] = None,
    custom_args: Optional[Dict[str, str]] = None,
) -> EmailSendResult:
    """
    Send email using the configured provider and return the outgoing Message-ID.

    Args:
        provider_settings: Email provider configuration
        to_email:          Recipient email
        subject:           Email subject
        body:              Email body
        in_reply_to:       Original Message-ID for threading (optional)
        references:        References header for threading (optional)

    Returns:
        Separate RFC and provider request identifiers

    Raises:
        Exception: If sending fails
    """
    if provider_settings.provider_type == ProviderType.SMTP:
        return send_smtp_email(
            provider_settings, to_email, subject, body,
            in_reply_to=in_reply_to, references=references,
        )
    elif provider_settings.provider_type == ProviderType.SENDGRID:
        return send_sendgrid_email(
            provider_settings, to_email, subject, body,
            in_reply_to=in_reply_to, references=references,
            custom_args=custom_args,
        )
    else:
        raise ProviderSendError(
            ProviderOutcome.PRE_REQUEST_FAILURE,
            f"Unsupported provider type: {provider_settings.provider_type}",
        )
